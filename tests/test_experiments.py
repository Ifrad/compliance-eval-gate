"""Run: .venv/bin/python tests/test_experiments.py   (no database needed)"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from experiments import parents, split_pieces
from extract import PROCESSED


def test_split_pieces():
    text = "Intro one. Intro two:\n1. First item. More on it.\na. Write to P.O. Box 9 (e.g., by mail)."
    assert split_pieces(text) == ["Intro one.", "Intro two:", "1. First item.", "More on it.",
                                  "a. Write to P.O. Box 9 (e.g., by mail)."]


def test_no_text_lost():
    for c in json.loads((PROCESSED / "CGA024_chunks.json").read_text(encoding="utf-8")):
        assert " ".join(split_pieces(c["text"])).split() == c["text"].split(), c["id"]


def test_parent_takes_place_of_best_piece():
    assert parents([("b",), ("a",), ("b",), ("c",)]) == ["b", "a", "c"]


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
