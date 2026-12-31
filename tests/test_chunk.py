"""Run: .venv/bin/python tests/test_chunk.py   (needs both PDFs in data/raw)"""
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import pymupdf
from chunk import FN, LAYOUT, TABLE_COLUMN_TITLES, chunk_document
from extract import FLAGS, RAW

DOCS = {doc: chunk_document(doc) for doc in LAYOUT}  # {doc: (chunks, notes, dropped)}


def letters(text):
    """Count characters, ignoring spaces and the ':' and '|' that chunking adds or trims."""
    return Counter(re.sub(r"[\s:|]", "", text))


def test_ids_are_unique():
    ids = [c["id"] for chunks, _, _ in DOCS.values() for c in chunks]
    assert len(ids) == len(set(ids))


def test_no_empty_chunks():
    for chunks, _, _ in DOCS.values():
        for c in chunks:
            assert len(c["text"].split()) >= 3, c["id"]
            assert c["section_path"] and 1 <= c["start_page"] <= c["end_page"], c["id"]


def test_no_headers_or_footers():
    # The policy's title block is kept once, from page 1, as "Document information".
    repeated = re.compile(r"ALL PLAN LETTER 21-011 \(REVISED\)|^Page \d+|Page \d+ of 19|powerdms\\"
                          r"|Policy/Procedure (Number|Title)|Lead Department|Next Review Date"
                          r"|1501 Capitol Avenue", re.M)
    for chunks, _, _ in DOCS.values():
        for c in chunks:
            if c["section_path"] != ["Document information"]:
                assert not repeated.search(c["text"]), c["id"]


def test_no_body_text_lost_or_repeated():
    """Compare with the PDF's own plain text, cropped by position, not with our line reader."""
    for doc, (chunks, notes, dropped) in DOCS.items():
        layout, source = LAYOUT[doc], ""
        with pymupdf.open(RAW / f"{doc}.pdf") as pdf:
            for n, page in enumerate(pdf, 1):
                top = layout["header"] if n > 1 else 0
                bottom = layout["footer"] + 3 if doc == "CGA024" or n == 1 else page.rect.height
                source += page.get_text(clip=(0, top, page.rect.width, bottom), flags=FLAGS)
        headings = {tuple(c["section_path"][:i + 1]) for c in chunks for i in range(len(c["section_path"]))}
        ours = "".join(c["text"] for c in chunks)
        ours += "".join(h[-1] for h in headings
                        if not h[-1].endswith("…") and h[-1] != "Document information")
        ours += "".join(f"{n}{t}" for n, t in notes.items())
        ours = FN.sub(r"\1", ours) + "".join(re.search(r"'(.+)'", d)[1] for d in dropped)
        if doc == "APL21-011":
            ours += TABLE_COLUMN_TITLES
        a, b = letters(source), letters(ours)
        assert a == b, f"{doc}: lost {dict(a - b)}, extra {dict(b - a)}"


def test_every_footnote_is_attached_where_it_is_cited():
    chunks, notes, _ = DOCS["APL21-011"]
    assert sorted(notes) == list(range(1, 115)) and all(notes.values())
    cited = []
    for c in chunks:
        numbers = [int(n) for n in FN.findall(c["section_path"][-1] + c["text"])]
        assert numbers == [f["number"] for f in c["footnotes"]], c["id"]
        cited += numbers
    assert cited == list(range(1, 115))  # each exactly once, in reading order


def test_no_chunk_starts_mid_sentence():
    for chunks, _, _ in DOCS.values():
        for c in chunks:
            start = re.sub(r"^(\w{1,2}[.)]|•)\s", "", c["text"])
            assert not start[0].islower(), c["id"]


def test_sections_in_the_right_place():
    apl = {" > ".join(c["section_path"]) for c in DOCS["APL21-011"][0]}
    assert "POLICY > IV. APPEALS > C. Standard Appeals > 2. Resolution" in apl
    assert "POLICY > VI. STATE HEARINGS" in apl
    assert "POLICY > VI. NONDISCRIMINATION NOTICE AND LANGUAGE ASSISTANCE TAGLINES [fn 95]" in apl
    for chunks, _, _ in DOCS.values():
        assert max(len(c["text"].split()) for c in chunks) <= 400


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
