"""Run: .venv/bin/python tests/test_search.py   (needs the database and Ollama running)"""
import sys
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import psycopg
from search import DB, combine, embed, load, search_all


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
        found = search_all(db, "coverage for terminally ill members")
        for kind, ranking in found.items():
            assert ranking[0] == "CGA024_053_VI.N", kind
        assert len(found["meaning"]) == 90


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
