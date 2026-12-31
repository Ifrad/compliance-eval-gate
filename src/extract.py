"""Turn PDFs in data/raw into page-by-page JSON in data/processed, and print a report.

Run: .venv/bin/python src/extract.py
"""
import json
import re
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent.parent
RAW, PROCESSED = ROOT / "data/raw", ROOT / "data/processed"
EXPECTED = ["APL21-011.pdf", "CGA024.pdf"]

# APL21-011 p.20 hides repeated copies of a paragraph as "ActualText". Read what is printed.
FLAGS = pymupdf.TEXTFLAGS_TEXT | pymupdf.TEXT_IGNORE_ACTUALTEXT

# ponytail: chosen by reading CGA024. Elsewhere its lettered lines are list items or
# sentences, not headings. Revisit if the policy is revised or another document is added.
# Bold capitals that are memo fields or table column titles, not sections (APL21-011).
NOT_HEADINGS = {"DATE", "TO", "SUBJECT", "TOPIC REQUIREMENT"}
LETTERED_SECTIONS = {"CGA024": {"VI", "VII", "VIII", "IX"}}


def clean(text):
    """Drop layout padding (runs of spaces, blank lines). Words and line breaks stay."""
    lines = (re.sub(r"\s+", " ", line).strip() for line in text.split("\n"))
    return "\n".join(line for line in lines if line)


def extract_pages(pdf):
    pages = []
    for n, p in enumerate(pdf, 1):
        text = clean(p.get_text(sort=True, flags=FLAGS))
        # Sorting may only reorder characters. If any vanish or appear, stop.
        if sorted("".join(text.split())) != sorted("".join(p.get_text(flags=FLAGS).split())):
            raise ValueError(f"page {n}: sorted text does not match the PDF's text")
        pages.append({"page": n, "text": text})
    return pages


def rows(page):
    """Yield (starts_bold, text) for each visual line, joining pieces at the same height.

    Superscript footnote numbers are dropped. This affects headings only, not the saved text.
    """
    lines = [l for b in page.get_text("dict", flags=FLAGS)["blocks"] for l in b.get("lines", [])]
    for l in lines:
        l["spans"] = [s for s in l["spans"] if not s["flags"] & pymupdf.TEXT_FONT_SUPERSCRIPT]
    lines = [l for l in lines if any(s["text"].strip() for s in l["spans"])]
    lines.sort(key=lambda l: l["bbox"][3])
    grouped = []
    for l in lines:
        if grouped and l["bbox"][3] - grouped[-1][0]["bbox"][3] < 3:
            grouped[-1].append(l)
        else:
            grouped.append([l])
    for row in grouped:
        row.sort(key=lambda l: l["bbox"][0])
        spans = [s for l in row for s in l["spans"] if s["text"].strip()]
        text = " ".join("".join(s["text"] for s in l["spans"]).strip() for l in row)
        yield bool(spans[0]["flags"] & pymupdf.TEXT_FONT_BOLD), re.sub(r"\s+", " ", text)


def find_headings(pdf, lettered=frozenset()):
    """Return (page, level, text), using numbering, capitals and bold type.

    Level 1: bold 'IV. TITLE', 'TITLE:' or (after page 1) 'TITLE'. Level 2: 'A. Title',
    bold or in a `lettered` section. Level 3: bold '1. Title'.
    """
    found, section, next_letter = [], None, "A"
    for n, page in enumerate(pdf, 1):
        for bold, text in rows(page):
            main = re.match(r"(?:([IVX]+)\. ?)?([A-Z][A-Z /&,()\-]+)(:|$)", text)
            if bold and main and (main[1] or main[3] == ":" or n > 1):
                if main[2].strip() in NOT_HEADINGS:
                    continue
                section, next_letter = main[1], "A"
                found.append((n, 1, main[0].rstrip(": ")))
            elif bold and (sub := re.match(r"([A-Z]|\d+)\. ?(.+)", text)):
                found.append((n, 3 if sub[1].isdigit() else 2, f"{sub[1]}. {sub[2]}"))
            elif section in lettered and (sub := re.match(rf"({next_letter})\. ?(.+)", text)):
                # Letters must run A, B, C... so "P. O. Box" is not taken for a heading.
                next_letter = chr(ord(next_letter) + 1)
                found.append((n, 2, f"{sub[1]}. {sub[2]}"))
    return found


def report(name, pages, headings):
    print(f"\n{'=' * 70}\n{name}: {len(pages)} pages\n{'=' * 70}")
    print("Characters per page:")
    for p in pages:
        print(f"  page {p['page']:>3}: {len(p['text']):>6}")
    print("Empty pages:", [p["page"] for p in pages if not p["text"].strip()] or "none")
    for p in pages:
        if p["page"] in (1, 3, 5):
            print(f"\n--- page {p['page']}, first 500 characters ---\n{p['text'][:500]}")
    print("\nSection headings:")
    for n, level, text in headings:
        print(f"  p.{n:<3} {'    ' * (level - 1)}{text}")


def main():
    for filename in EXPECTED:
        path = RAW / filename
        if not path.exists():
            print(f"\nMISSING: {filename}. Download it by hand into data/raw")
            continue
        if b"%PDF-" not in path.read_bytes()[:1024]:
            print(f"\nNOT A PDF: {filename}. Probably a saved web page; download it again")
            continue
        with pymupdf.open(path) as pdf:
            pages = extract_pages(pdf)
            headings = find_headings(pdf, LETTERED_SECTIONS.get(path.stem, frozenset()))
        out = PROCESSED / f"{path.stem}.json"
        out.write_text(
            json.dumps({"source": filename, "page_count": len(pages), "pages": pages},
                       ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        report(filename, pages, headings)


if __name__ == "__main__":
    main()
