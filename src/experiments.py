"""Try five changes to the search, one at a time, against the first results (the baseline).

Run: .venv/bin/python src/experiments.py   (same database and model as search.py)

baseline  search whole chunks with the plain rule
A         search whole chunks with the exact APL quote
B         search whole chunks with both, then combine
C         search single sentences and list items with the plain rule, return the parent chunk
D         B and C together
E         like C, but with the exact APL quote instead of the plain rule
Only data/rules.json is used. data/rules_proposed.json is kept aside as a fair test for later.
"""
import json

import psycopg

from extract import ROOT
from search import (DB, MODEL, combine, embed, keyword_pieces, keyword_search, load, load_pieces,
                    meaning_search, parents)

OUT = ROOT / "data/search_experiments.json"
KINDS = ["keyword", "meaning", "combined"]
SETUPS = {  # name: (where to search, which wordings to search with)
    "baseline": ("chunks", ["rule"]),
    "A": ("chunks", ["apl_quote"]),
    "B": ("chunks", ["rule", "apl_quote"]),
    "C": ("pieces", ["rule"]),
    "D": ("pieces", ["rule", "apl_quote"]),
    "E": ("pieces", ["apl_quote"]),
}


def meaning_pieces(db, question):  # same scoring as meaning_search
    vector = embed([question], "query")[0][0]
    return parents(db.execute("SELECT parent FROM pieces ORDER BY embedding <=> %s::vector, n", (vector,)))


SEARCHES = {"chunks": (keyword_search, meaning_search), "pieces": (keyword_pieces, meaning_pieces)}


def run(db, where, questions):
    by_keyword, by_meaning = SEARCHES[where]
    keyword = [by_keyword(db, q) for q in questions]
    meaning = [by_meaning(db, q) for q in questions]
    return {"keyword": combine(*keyword), "meaning": combine(*meaning),
            "combined": combine(*keyword, *meaning)}


def main():
    rules = json.loads((ROOT / "data/rules.json").read_text(encoding="utf-8"))
    results = {}
    with psycopg.connect(DB) as db:
        chunks, _ = load(db)
        count = load_pieces(db, chunks)
        for name, (where, fields) in SETUPS.items():
            results[name] = {kind: {"ranks": {}, "first_five": {}} for kind in KINDS}
            for r in rules:
                for kind, ranking in run(db, where, [r[f] for f in fields]).items():
                    wanted = r["expected_policy_chunk_id"]
                    results[name][kind]["ranks"][r["id"]] = (
                        ranking.index(wanted) + 1 if wanted in ranking else None)
                    results[name][kind]["first_five"][r["id"]] = ranking[:5]

    ids = [r["id"] for r in rules]
    print(f"{len(chunks)} chunks, {count} sentences and list items, {len(rules)} rules\n")
    print(f"{'':19}top1 top3 top5   " + " ".join(f"{i:>4}" for i in ids) + "   compared with baseline")
    for name, kinds in results.items():
        for kind, r in kinds.items():
            ranks = {i: v or 999 for i, v in r["ranks"].items()}
            before = {i: v or 999 for i, v in results["baseline"][kind]["ranks"].items()}
            for n in (1, 3, 5):
                r[f"top{n}"] = sum(v <= n for v in ranks.values())
            r["better"] = [i for i in ids if ranks[i] < before[i]]
            r["worse"] = [i for i in ids if ranks[i] > before[i]]
            change = "" if name == "baseline" else (
                f"   better: {' '.join(r['better']) or '-'} | worse: {' '.join(r['worse']) or '-'}")
            print(f"{name:<9} {kind:<9}" + "".join(f"{r[f'top{n}']:>4} " for n in (1, 3, 5)) + "  "
                  + " ".join(f"{v or 'none':>4}" for v in r["ranks"].values()) + change)
        print()
    OUT.write_text(json.dumps(
        {"model": MODEL, "rules_file": "data/rules.json", "chunks": len(chunks), "pieces": count,
         "setups": {n: {"search_in": w, "search_with": f} for n, (w, f) in SETUPS.items()},
         "results": results}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("saved to", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
