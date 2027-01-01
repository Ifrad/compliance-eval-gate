"""One-time test of the frozen setup E (keyword) on 7 rules that no setting was chosen with.

Setup E: search sentences and list items with the exact APL quote, return the parent chunk.
It stops if the results file already exists, so the test cannot be quietly repeated.
"""
import json

import psycopg

from experiments import SETUPS, load_pieces, run
from extract import ROOT
from search import DB, load

OUT = ROOT / "data/fair_test_results.json"
COMPARE = [("baseline", "keyword"), ("baseline", "meaning"), ("baseline", "combined"), ("E", "keyword")]


def accepted(rule):
    return rule.get("accepted_policy_chunk_ids") or [rule["expected_policy_chunk_id"]]


def evaluate(rules):
    """A rule's rank is the rank of its best accepted chunk. Found means rank 5 or better."""
    results = {}
    with psycopg.connect(DB) as db:
        chunks, _ = load(db)
        load_pieces(db, chunks)
        for setup, kind in COMPARE:
            where, fields = SETUPS[setup]
            rows = {}
            for r in rules:
                ranking = run(db, where, [r[f] for f in fields])[kind]
                each = {i: ranking.index(i) + 1 if i in ranking else None for i in accepted(r)}
                best = min((v for v in each.values() if v), default=None)
                rows[r["id"]] = {"rank": best, "found": best is not None and best <= 5,
                                 "accepted_ranks": each, "first_five": ranking[:5]}
            ranks = [x["rank"] or 999 for x in rows.values()]
            results[f"{setup} {kind}"] = {
                **{f"top{n}": sum(v <= n for v in ranks) for n in (1, 3, 5)}, "rules": rows}
    return results


def show(results):
    ids = list(next(iter(results.values()))["rules"])
    print(f"{'':19}top1 top3 top5   " + " ".join(f"{i:>4}" for i in ids))
    for name, r in results.items():
        print(f"{name:<19}" + " ".join(f"{r[f'top{n}']:>4}" for n in (1, 3, 5)) + "   "
              + " ".join(f"{x['rank'] or 'none':>4}" for x in r["rules"].values()))


if __name__ == "__main__":
    if OUT.exists():
        raise SystemExit(f"Already run. The results are in {OUT.relative_to(ROOT)}")
    results = evaluate(json.loads((ROOT / "data/rules_proposed.json").read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    show(results)
