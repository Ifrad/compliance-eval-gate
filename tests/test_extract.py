"""Run: .venv/bin/python tests/test_extract.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import pymupdf
from extract import extract_pages, find_headings


def test_pages_and_headings():
    pdf = pymupdf.open()
    p = pdf.new_page()
    p.insert_text((58, 100), "I.", fontname="hebo")
    p.insert_text((94, 100), "PURPOSE:", fontname="hebo")
    p.insert_text((94, 120), "A. Just a list item")
    pdf.new_page()  # empty
    p = pdf.new_page()
    p.insert_text((58, 100), "II. POLICY", fontname="hebo")
    p.insert_text((94, 120), "A. Real Subheading")
    p.insert_text((94, 130), "P. O. Box 123")
    p.insert_text((58, 140), "III. NOT BOLD")
    p.insert_text((94, 160), "1. Bold numbered", fontname="hebo")

    pages = extract_pages(pdf)
    assert [x["page"] for x in pages] == [1, 2, 3]
    assert pages[1]["text"].strip() == ""
    assert find_headings(pdf, {"II"}) == [
        (1, 1, "I. PURPOSE"), (3, 1, "II. POLICY"), (3, 2, "A. Real Subheading"),
        (3, 3, "1. Bold numbered")]


if __name__ == "__main__":
    test_pages_and_headings()
    print("ok")
