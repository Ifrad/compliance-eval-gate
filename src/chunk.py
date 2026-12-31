"""Split both PDFs into section-based chunks for search. No AI is used.

Run: .venv/bin/python src/chunk.py

Steps: read printed lines -> drop headers/footers -> lift out footnotes -> join wrapped
lines into paragraphs -> build an outline from numbering and indentation -> cut chunks.
"""
import json
import re

import pymupdf

from extract import FLAGS, LETTERED_SECTIONS, PROCESSED, RAW

MAX_WORDS = 400

# ponytail: positions in points, measured from these two PDFs. Measure again for a new document.
# header: text ending above this is the repeated page header (pages 2+).
# footer: small print starting below this is the page footer.
# margin: right edge of the text. gap: line spacing larger than this starts a new paragraph.
LAYOUT = {
    "APL21-011": {"header": 110, "footer": 725, "margin": 540, "gap": 18, "tables": {26, 27, 28}},
    "CGA024": {"header": 145, "footer": 740, "margin": 552, "gap": 16, "tables": set()},
}
ROMAN_X = 70  # one shared position: APL section III is printed 4 points left of the others
TABLE_SPLIT_X = 288  # line between the two columns of the APL summary table
TABLE_COLUMN_TITLES = "TOPIC | REQUIREMENT"  # dropped: labels, not content

ROMAN = re.compile(r"([IVX]+)\.\s+(?=[A-Z])")
MARKER = re.compile(r"([A-Z]\.|[a-z]\.|\d{1,2}\.|\d{1,2}\)|[a-z]\)|•)(?:\s+|$)")
CAPS = re.compile(r"[A-Z][A-Z &/(),\-]+:?$")
FN = re.compile(r"\[fn (\d+)\]")


def squash(text):
    return re.sub(r"\s+", " ", text).strip()


# ---------- 1. Read lines, without headers, footers and footnotes ----------

def is_marker(span):
    """Footnote numbers are printed at 8pt or less; all other text in the body is over 10pt."""
    return span["size"] < 9 and span["text"].strip().isdigit()


def make_line(page_no, pieces):
    """Join pieces that sit side by side into one printed line."""
    pieces = sorted(pieces, key=lambda l: l["bbox"][0])
    text = " ".join(
        "".join(f" [fn {s['text'].strip()}] " if is_marker(s) else s["text"] for s in l["spans"])
        for l in pieces)
    first = next(s for l in pieces for s in l["spans"] if s["text"].strip())
    return {"page": page_no, "text": squash(text), "x": pieces[0]["bbox"][0],
            "right": pieces[-1]["bbox"][2], "y": max(l["bbox"][3] for l in pieces),
            "bold": bool(first["flags"] & pymupdf.TEXT_FONT_BOLD), "table": False}


def group_lines(page_no, pieces):
    groups = []
    for l in sorted(pieces, key=lambda l: l["bbox"][3]):
        if groups and l["bbox"][3] - groups[-1][0]["bbox"][3] < 3:
            groups[-1].append(l)
        else:
            groups.append([l])
    return [make_line(page_no, g) for g in groups]


def table_lines(tables, page_no, pieces):
    """Read a table row by row, so each topic stays with its requirement."""
    lines = []
    for table in tables:
        for row in table.rows:
            if not row.cells[0]:
                continue
            _, y0, _, y1 = row.cells[0]
            inside = [l for l in pieces if y0 <= (l["bbox"][1] + l["bbox"][3]) / 2 < y1
                      and table.bbox[0] <= l["bbox"][0] <= table.bbox[2]]
            cells = [[l for l in inside if l["bbox"][0] < TABLE_SPLIT_X],
                     [l for l in inside if l["bbox"][0] >= TABLE_SPLIT_X]]
            cells = [group_lines(page_no, c) for c in cells if c]
            if not cells:
                continue
            line = dict(cells[0][0], table=True)
            line["text"] = " | ".join(" ".join(x["text"] for x in c) for c in cells)
            if line["text"] != TABLE_COLUMN_TITLES:
                lines.append(line)
    return lines


def read_document(pdf, layout):
    """Return (body lines, {footnote number: text})."""
    body, notes = [], {}
    for page_no, page in enumerate(pdf, 1):
        top = layout["header"] if page_no > 1 else 0
        pieces = [l for b in page.get_text("dict", flags=FLAGS)["blocks"] for l in b.get("lines", [])]
        for l in pieces:
            l["spans"] = [s for s in l["spans"] if s["text"].strip() or s["size"] > 9]
        pieces = [l for l in pieces if any(s["text"].strip() for s in l["spans"])]
        pieces = [l for l in pieces if l["bbox"][3] > top and not (
            l["bbox"][1] > layout["footer"] and max(s["size"] for s in l["spans"]) < 9)]

        # Footnotes sit under a short line drawn at the left margin.
        rules = [g["rect"].y0 for g in page.get_drawings()
                 if g["rect"].height < 1.5 and 140 < g["rect"].width < 150 and g["rect"].x0 < 75]
        rule = max(rules, default=float("inf"))
        number = None
        for l in sorted((l for l in pieces if l["bbox"][1] > rule), key=lambda l: l["bbox"][3]):
            spans = [s for s in l["spans"] if s["text"].strip()]
            if is_marker(spans[0]):
                number, spans = int(spans[0]["text"]), spans[1:]
                notes[number] = ""
            text = squash("".join(s["text"] for s in spans))
            joint = "" if notes[number].endswith("-") or not notes[number] else " "
            notes[number] += joint + text

        pieces = [l for l in pieces if l["bbox"][1] <= rule]
        tables = page.find_tables().tables if page_no in layout["tables"] else []  # slow call
        above = [l for l in pieces if not tables or l["bbox"][3] < tables[0].bbox[1]]
        body += group_lines(page_no, above) + table_lines(tables, page_no, pieces)
    return body, notes


# ---------- 2. Build the outline ----------

class Node:
    """A heading or list item. `content` holds paragraphs (dicts) and child Nodes in order."""

    def __init__(self, x, marker="", title=None, page=None, table=False):
        self.x, self.marker, self.title, self.page, self.table = x, marker, title, page, table
        self.content = []

    def paragraphs(self):
        for c in self.content:
            if isinstance(c, Node):
                yield from c.paragraphs()
            else:
                yield c


def style(marker):
    kind = "1" if marker[0].isdigit() else "A" if marker[0].isupper() else "a"
    return kind + marker[-1]


def previous(marker):
    core = marker[:-1]
    return (str(int(core) - 1) if core.isdigit() else chr(ord(core) - 1)) + marker[-1]


def ends_early(line, following, margin, spare=6):
    """True if the author ended the line on purpose: the next word would have fitted, and the
    next line does not carry on in lower case."""
    if line["text"].endswith("-") or (following["text"][0].islower() and not MARKER.match(following["text"])):
        return False
    word = re.split(r"[\s\-]", following["text"])[0]
    return line["right"] + 6.5 * (len(word) + 1) + spare < margin


def build_outline(lines, doc, layout):
    root = Node(-2)
    stack, front = [root], Node(-1, title="Document information")
    root.content.append(front)
    stack.append(front)
    seen, dropped, roman, prev, para = {}, [], None, None, None

    def add(node):
        while len(stack) > 1 and (stack[-1].x >= node.x - 3 or stack[-1] is front):
            stack.pop()
        stack[-1].content.append(node)
        stack.append(node)

    def new_paragraph(line, text):
        nonlocal para
        para = {"text": text, "pages": {line["page"]}}
        stack[-1].content.append(para)

    for i, line in enumerate(lines):
        text, x = line["text"], line["x"]
        plain = squash(FN.sub("", text))
        if line["bold"]:
            m = ROMAN.match(text)
            if m and x < 75:
                title, colon, rest = text[m.end():].partition(":")
                add(Node(ROMAN_X, m[1] + ".", title.strip(), line["page"]))
                roman, seen, para = m[1], {}, None
                if rest.strip():
                    new_paragraph(line, rest.strip())
                prev = line
                continue
            if CAPS.fullmatch(plain) and (plain.endswith(":") or line["page"] > 1):
                # Unnumbered heading. x=0 puts it above numbered sections; 4 is one level lower.
                add(Node(4 if line["table"] else 0, "", text.rstrip(":"), line["page"], line["table"]))
                roman, seen, para, prev = None, {}, None, line
                continue

        m = None if line["table"] else MARKER.match(text)
        if m and m[1] != "•":
            # Accept a marker only if it starts a list or follows the one before it, so text
            # like "P. O. Box" or a wrapped line starting "2)" is not taken for a list item.
            kind = style(m[1])
            spots = seen.setdefault(kind, [])
            if m[1][:-1] not in ("1", "a", "A") and not any(
                    v == previous(m[1]) and abs(px - x) <= 6 for px, v in spots):
                m = None
            else:
                spots.append((x, m[1]))
        if m:
            rest = text[m.end():]
            if not rest:
                dropped.append(f"p.{line['page']}: empty list item '{m[1]}'")
                para = None
                continue
            node = Node(x, m[1], page=line["page"])
            add(node)
            if m[1] != "•" and (
                    (line["bold"] and kind in ("A.", "1."))
                    or (kind == "A." and roman in LETTERED_SECTIONS.get(doc, ()))):
                node.title, para = rest, None
            else:
                new_paragraph(line, text)
                following = lines[i + 1] if i + 1 < len(lines) else None
                # "1. By Telephone": a short line with its own text below it is a heading too.
                if (kind == "1." and roman in LETTERED_SECTIONS.get(doc, ()) and following
                        and following["x"] > x + 5 and len(rest.split()) <= 14
                        and not re.search(r"[.;,]$", rest) and ends_early(line, following, layout["margin"])):
                    node.title, node.content, para = rest.rstrip(":"), [], None
            prev = line
            continue

        # A plain line: continue the open paragraph or start a new one.
        moved = False
        while len(stack) > 2 and stack[-1].x >= x - 3 and stack[-1].title is None:
            stack.pop()
            moved = True
        while len(stack) > 2 and stack[-1].title is not None and stack[-1].x > 10 and stack[-1].x >= x - 3:
            stack.pop()  # text back at the margin belongs to the section above
            moved = True
        if para and not moved and not line["table"]:
            if line["page"] == prev["page"]:
                fresh = line["y"] - prev["y"] > layout["gap"] or ends_early(prev, line, layout["margin"], spare=60)
            else:
                fresh = bool(re.search(r"[.:;?!]$", squash(FN.sub("", para["text"]))))
            if not fresh:
                para["text"] += ("" if para["text"].endswith("-") else " ") + text
                para["pages"].add(line["page"])
                prev = line
                continue
        new_paragraph(line, text)
        prev = line
    return root, dropped


# ---------- 3. Cut chunks ----------

def words(units):
    return sum(len(p["text"].split()) for u in units for p in as_paragraphs(u))


def as_paragraphs(unit):
    return unit.paragraphs() if isinstance(unit, Node) else [unit]


def label(node):
    """Path entry: number and title. Untitled items use their first words, ending in '…'."""
    if node.title is not None:
        return f"{node.marker} {node.title}".strip()
    first = squash(FN.sub("", next(node.paragraphs())["text"])).split()
    return " ".join(first[:8]) + ("…" if len(first) > 8 else " …")


def split_run(units, path):
    """Yield (path, paragraphs) for text under one heading, cutting only between items."""
    if words(units) <= MAX_WORDS:
        yield path, [p for u in units for p in as_paragraphs(u)]
        return
    batch = []

    def flush():
        nonlocal batch
        if batch:
            yield path, [p for u in batch for p in as_paragraphs(u)]
        batch = []

    for u in units:
        lettered = isinstance(u, Node) and style(u.marker) == "A."
        if lettered or words([u]) > MAX_WORDS:
            yield from flush()
            if isinstance(u, Node):
                yield from split_run(u.content, path + [label(u)])
            else:
                yield path, [u]
            continue
        lead_in = batch and not isinstance(batch[-1], Node) and batch[-1]["text"].endswith(":")
        if batch and words(batch + [u]) > MAX_WORDS:
            carry = [batch.pop()] if lead_in else []  # keep "...the following:" with its list
            yield from flush()
            batch = carry
        batch.append(u)
    yield from flush()


def walk(node, path):
    """Every heading gets its own chunk. Its text and items are cut further only if too long."""
    run = []
    for c in node.content:
        if isinstance(c, Node) and c.title is not None:
            if run:
                yield from split_run(run, path)
                run = []
            yield from walk(c, path + [label(c)])
        else:
            run.append(c)
    if run:
        yield from split_run(run, path)


def chunk_document(doc):
    with pymupdf.open(RAW / f"{doc}.pdf") as pdf:
        lines, notes = read_document(pdf, LAYOUT[doc])
    outline, dropped = build_outline(lines, doc, LAYOUT[doc])
    chunks = []
    for n, (path, paras) in enumerate(walk(outline, []), 1):
        text = "\n".join(p["text"] for p in paras)
        pages = set().union(*(p["pages"] for p in paras))
        # A marker on a heading (e.g. APL II.A.4) counts for the chunk under that heading.
        numbers = [int(x) for x in FN.findall(path[-1] + " " + text)]
        short = ".".join(p.split()[0].rstrip(".)") if re.match(r"(\w{1,4}[.)]) ", p)
                         else p.split()[0].title() for p in path)
        chunks.append({
            "id": f"{doc}_{n:03}_{short}", "document": doc, "section_path": path,
            "start_page": min(pages), "end_page": max(pages), "text": text,
            "footnotes": [{"number": k, "text": notes[k]} for k in dict.fromkeys(numbers)],
        })
    return chunks, notes, dropped


# ---------- 4. Report ----------

PHRASES = [
    "within 60 calendar days following any denial",
    "Grievances may be filed at any time",
    "estimated date of resolution",
    "reasonable efforts to notify the member",
    "it shall be considered a grievance",
]


def main():
    result = {}
    for doc in LAYOUT:
        chunks, notes, dropped = chunk_document(doc)
        result[doc] = chunks
        out = PROCESSED / f"{doc}_chunks.json"
        out.write_text(json.dumps(chunks, ensure_ascii=False, indent=2), encoding="utf-8")
        sizes = [len(c["text"].split()) for c in chunks]
        print(f"{doc}: {len(chunks)} chunks | words: shortest {min(sizes)}, "
              f"average {sum(sizes) / len(sizes):.0f}, longest {max(sizes)} | footnotes {len(notes)}")
        for d in dropped:
            print("  dropped", d)
    for phrase in PHRASES:
        hits = [c for c in result["CGA024"] if phrase in squash(c["text"])]
        print(f"\n{'=' * 70}\n\"{phrase}\": {len(hits)} policy chunk(s)")
        for c in hits:
            print(f"\n[{c['id']}] pages {c['start_page']}-{c['end_page']}\n"
                  f"{' > '.join(c['section_path'])}\n\n{c['text']}")


if __name__ == "__main__":
    main()
