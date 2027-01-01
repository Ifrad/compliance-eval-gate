"""Run: .venv/bin/python tests/test_rules.py"""
import json
import re
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"


def read(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


RULES, PROPOSED = read("rules.json"), read("rules_proposed.json")
APL = {c["id"]: c for c in read("processed/APL21-011_chunks.json")}
POLICY = {c["id"]: c for c in read("processed/CGA024_chunks.json")}
PAGES = {p["page"]: " ".join(p["text"].split()) for p in read("processed/APL21-011.json")["pages"]}


def policy_ids(rule):
    """The first 8 rules have one expected chunk. The 7 test rules have a list of accepted ones."""
    return rule.get("accepted_policy_chunk_ids") or [rule["expected_policy_chunk_id"]]


def test_ids_exist_and_are_unique():
    ids = [r["id"] for r in RULES + PROPOSED]
    assert len(RULES) == 8 and len(PROPOSED) == 7 and len(set(ids)) == 15
    for r in RULES + PROPOSED:
        assert r["apl_chunk_id"] in APL, r["id"]
        assert all(i in POLICY for i in policy_ids(r)), r["id"]


def test_quotes_are_exact():
    for r in RULES + PROPOSED:
        assert r["apl_quote"] in APL[r["apl_chunk_id"]]["text"], r["id"]
        assert r["apl_quote"] in PAGES[r["apl_page"]], f"{r['id']} is not on page {r['apl_page']}"


def test_plain_words_do_not_copy_the_policy():
    """No run of 5 words may also appear in an expected or accepted policy chunk."""
    def runs(text):
        w = re.findall(r"[a-z0-9]+", text.lower())
        return {tuple(w[i:i + 5]) for i in range(len(w) - 4)}
    for r in RULES + PROPOSED:
        for i in policy_ids(r):
            shared = runs(r["rule"]) & runs(POLICY[i]["text"])
            assert not shared, f"{r['id']} {i}: {shared}"


def test_proposed_rules_are_verified():
    assert all(r["status"] == "verified" for r in PROPOSED)


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
