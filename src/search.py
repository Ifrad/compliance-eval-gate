"""Find the policy chunks that match a rule. This is setup E, the winner of the experiments:
keyword search over single sentences and list items, using the exact APL quote.

Needs: docker compose up -d --wait     (Postgres; no AI model is needed for this search)
Run:   .venv/bin/python src/search.py  (shows the top 5 for each rule in data/rules.json)

The whole-chunk and meaning searches below are kept so experiments.py can repeat the comparison.
"""
import json
import re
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
    chunks = read_chunks()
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


def split_pieces(text):
    """Cut a chunk's text into sentences and list items. '1.' or 'P.O.' does not end a sentence."""
    pieces = []
    for line in text.split("\n"):
        marker = re.match(r"(?:\w{1,2}[.)]\s+)?", line)[0]
        parts = re.split(r"(?<=[.?!])(?<!P\.O\.)\s+(?=[A-Z“\"])", line[len(marker):])
        pieces += [marker + parts[0]] + parts[1:]
    return pieces


def load_pieces(db, chunks, with_meaning=True):
    """One row per sentence or list item. Only the experiments need the meaning vectors."""
    rows = []
    for c in chunks:
        path = " > ".join(c["section_path"])
        rows += [(c["id"], f"{path}\n{p}") for p in split_pieces(c["text"])]
    vectors = [] if with_meaning else [None] * len(rows)
    for i in range(0, len(rows) if with_meaning else 0, 100):
        vectors += embed([body for _, body in rows[i:i + 100]], "document")[0]
    db.execute("CREATE EXTENSION IF NOT EXISTS vector")
    db.execute("DROP TABLE IF EXISTS pieces")
    db.execute("""CREATE TABLE pieces (
        n int PRIMARY KEY, parent text NOT NULL, body text NOT NULL, embedding vector(768),
        words tsvector GENERATED ALWAYS AS (to_tsvector('english', body)) STORED)""")
    with db.cursor() as cur:
        cur.executemany("INSERT INTO pieces (n, parent, body, embedding) VALUES (%s, %s, %s, %s)",
                        [(n, parent, body, v) for n, ((parent, body), v) in enumerate(zip(rows, vectors))])
    return len(rows)


def parents(rows):
    """Each chunk takes the place of its best piece."""
    return list(dict.fromkeys(r[0] for r in rows))


def keyword_pieces(db, question):
    """Chunks ranked by their best sentence. Same scoring as keyword_search."""
    return parents(db.execute("""
        WITH q AS (SELECT replace(plainto_tsquery('english', %s)::text, '&', '|')::tsquery AS q)
        SELECT parent FROM pieces, q WHERE words @@ q ORDER BY ts_rank(words, q, 1) DESC, n""", (question,)))


def read_chunks():
    return json.loads((PROCESSED / "CGA024_chunks.json").read_text(encoding="utf-8"))


def search(db, apl_quote, limit=5):
    """The default search. Returns full chunks, best first. Call load_pieces once before it."""
    by_id = {c["id"]: c for c in read_chunks()}
    return [by_id[i] for i in keyword_pieces(db, apl_quote)[:limit]]


def main():
    rules = json.loads((ROOT / "data/rules.json").read_text(encoding="utf-8"))
    with psycopg.connect(DB) as db:
        load_pieces(db, read_chunks(), with_meaning=False)
        for r in rules:
            print(f"\n{r['id']}: {r['rule']}")
            for n, c in enumerate(search(db, r["apl_quote"]), 1):
                mark = "  <- expected" if c["id"] == r["expected_policy_chunk_id"] else ""
                print(f"  {n}. {c['id']}{mark}")


if __name__ == "__main__":
    main()
