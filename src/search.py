"""Search the policy chunks three ways: keyword, meaning, and both combined. All local and free.

Needs: docker compose up -d --wait     (Postgres with pgvector)
       ollama pull nomic-embed-text    (embedding model)
Run:   .venv/bin/python src/search.py  (loads the chunks, then tests every rule)
"""
import json
import urllib.request

import psycopg

from extract import PROCESSED, ROOT

DB = "host=127.0.0.1 port=5433 dbname=compliance user=postgres"
OLLAMA = "http://127.0.0.1:11434/api/embed"
MODEL = "nomic-embed-text"  # 768 numbers per text
CONTEXT = 2048  # tokens the model can read at once


def embed(texts, kind):
    """Turn texts into vectors. The model was trained with these 'search_...' prefixes.

    truncate=False makes Ollama fail loudly instead of silently cutting a long text.
    """
    body = {"model": MODEL, "input": [f"search_{kind}: {t}" for t in texts],
            "truncate": False, "options": {"num_ctx": CONTEXT}}
    request = urllib.request.Request(OLLAMA, json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=120) as response:
        answer = json.load(response)
    return [str(v) for v in answer["embeddings"]], answer["prompt_eval_count"]


def searchable(chunk):
    return " > ".join(chunk["section_path"]) + "\n" + chunk["text"]


def load(db):
    """Rebuild the table from the chunk file, so it can never be out of date."""
    chunks = json.loads((PROCESSED / "CGA024_chunks.json").read_text(encoding="utf-8"))
    texts = [searchable(c) for c in chunks]
    vectors, _ = embed(texts, "document")
    db.execute("CREATE EXTENSION IF NOT EXISTS vector")
    db.execute("DROP TABLE IF EXISTS chunks")
    db.execute("""CREATE TABLE chunks (
        id text PRIMARY KEY, body text NOT NULL, embedding vector(768) NOT NULL,
        words tsvector GENERATED ALWAYS AS (to_tsvector('english', body)) STORED)""")
    with db.cursor() as cur:
        cur.executemany("INSERT INTO chunks (id, body, embedding) VALUES (%s, %s, %s)",
                        [(c["id"], t, v) for c, t, v in zip(chunks, texts, vectors)])
    return chunks, texts


def keyword_search(db, question):
    """Chunks sharing any word with the question, best first. Common words ('the') are ignored
    and endings are trimmed (filed = file). The 1 stops long chunks winning by length alone."""
    return [r[0] for r in db.execute("""
        WITH q AS (SELECT replace(plainto_tsquery('english', %s)::text, '&', '|')::tsquery AS q)
        SELECT id FROM chunks, q WHERE words @@ q ORDER BY ts_rank(words, q, 1) DESC, id""", (question,))]


def meaning_search(db, question):
    """All chunks, closest in meaning first."""
    vector = embed([question], "query")[0][0]
    return [r[0] for r in db.execute(
        "SELECT id FROM chunks ORDER BY embedding <=> %s::vector, id", (vector,))]


def combine(*rankings, k=60):
    """Reciprocal rank fusion: a chunk scores 1/(60 + position) in each list. 60 is the usual value."""
    scores = {}
    for ranking in rankings:
        for position, chunk_id in enumerate(ranking, 1):
            scores[chunk_id] = scores.get(chunk_id, 0) + 1 / (k + position)
    return sorted(scores, key=lambda i: (-scores[i], i))


def search_all(db, question):
    keyword, meaning = keyword_search(db, question), meaning_search(db, question)
    return {"keyword": keyword, "meaning": meaning, "combined": combine(keyword, meaning)}


def main():
    rules = json.loads((ROOT / "data/rules.json").read_text(encoding="utf-8"))
    with psycopg.connect(DB) as db:
        chunks, texts = load(db)
        count = db.execute("SELECT count(*) FROM chunks").fetchone()[0]
        longest = max(embed([t], "document")[1] for t in sorted(texts, key=len)[-5:])
        print(f"{count} policy chunks loaded. Longest is {longest} tokens; {MODEL} reads {CONTEXT}.\n")
        results = {r["id"]: search_all(db, r["rule"]) for r in rules}

    kinds = ["keyword", "meaning", "combined"]
    hits = {(kind, n): 0 for kind in kinds for n in (1, 3, 5)}
    print("Position of the expected chunk (1 = first)\n" + "rule  " + "".join(f"{k:>10}" for k in kinds))
    for r in rules:
        row = ""
        for kind in kinds:
            ranking, wanted = results[r["id"]][kind], r["expected_policy_chunk_id"]
            position = ranking.index(wanted) + 1 if wanted in ranking else None
            for n in (1, 3, 5):
                hits[kind, n] += position is not None and position <= n
            row += f"{position or 'none':>10}"
        print(f"{r['id']:<6}{row}")
    for n in (1, 3, 5):
        print(f"top {n} " + "".join(f"{hits[kind, n]:>8}/{len(rules)}" for kind in kinds))

    paths = {c["id"]: " > ".join(c["section_path"]) for c in chunks}
    print("\nWherever the expected chunk was not first:")
    for r in rules:
        for kind in kinds:
            ranking = results[r["id"]][kind]
            if ranking[:1] != [r["expected_policy_chunk_id"]]:
                print(f"\n{r['id']} {kind}: {r['rule']}\n  wanted {r['expected_policy_chunk_id']}")
                for position, i in enumerate(ranking[:5], 1):
                    print(f"  {position}. {i}  {paths[i][:95]}")


if __name__ == "__main__":
    main()
