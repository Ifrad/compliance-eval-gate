"""Run: .venv/bin/python tests/test_search.py   (needs the database and Ollama running)"""
import json
import sys
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import psycopg
from extract import ROOT
from search import (DB, combine, embed, keyword_search, load, load_pieces, meaning_search,
                    read_chunks, search)


def test_combine():
    # b is 2nd and 1st, a is 1st and 3rd, so b wins. d is in one list only.
    assert combine(["a", "b", "c"], ["b", "d", "a"]) == ["b", "a", "d", "c"]


def test_long_text_is_refused_not_cut():
    try:
        embed(["grievance " * 5000], "document")
    except urllib.error.HTTPError:
        return
    raise AssertionError("a text that is too long was silently cut")


def test_load_and_search():
    with psycopg.connect(DB) as db:
        chunks, _ = load(db)
        assert db.execute("SELECT count(*) FROM chunks").fetchone()[0] == len(chunks) == 90
        # "Terminally Ill" appears only in this chunk's heading, so headings are searched too.
        for method in (keyword_search, meaning_search):
            assert method(db, "coverage for terminally ill members")[0] == "CGA024_053_VI.N"


def test_default_search_is_setup_e():
    """Same top 5 as the saved setup E, for the first 8 rules, returning whole chunks."""
    saved = json.loads((ROOT / "data/search_experiments.json").read_text(encoding="utf-8"))
    saved = saved["results"]["E"]["keyword"]["first_five"]
    rules = json.loads((ROOT / "data/rules.json").read_text(encoding="utf-8"))
    chunks = read_chunks()
    with psycopg.connect(DB) as db:
        load_pieces(db, chunks, with_meaning=False)
        for r in rules:
            found = search(db, r["apl_quote"])
            assert [c["id"] for c in found] == saved[r["id"]], r["id"]
            assert all(c in chunks for c in found)


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
