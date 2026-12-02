"""Layout-aware PDF parsing: keeps table rows intact and splits documents into
section-based chunks with page references (for citations)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber

H1 = re.compile(r"^(\d{1,2}[A-Z]?)\.\s+([A-Z].{2,90})$")
H2 = re.compile(r"^(\d{1,2}[A-Z]?\.\d{1,2})\s+([A-Z].{2,90})$")
NOISE = (re.compile(r"^CONTROLLED COPY"), re.compile(r".*\sPage \d+$"))
BULLET = "●"  # glyph reportlab uses for bullets


@dataclass
class Block:
    page: int
    text: str
    is_table: bool = False


@dataclass
class Chunk:
    doc_id: str
    title: str
    doc_type: str
    section: str
    page_start: int
    page_end: int
    text: str
    chunk_id: str = ""
    meta: dict = field(default_factory=dict)


def _table_to_text(rows: list[list]) -> str:
    rows = [[(c or "").replace("\n", " ").strip() for c in r] for r in rows if r and any(r)]
    if not rows:
        return ""
    if len(rows) == 1 and sum(bool(c) for c in rows[0]) == 1:  # callout box (WARNING / NOTE)
        return next(c for c in rows[0] if c)
    header, body = rows[0], rows[1:]
    if not body:
        return " | ".join(c for c in header if c)
    lines = []
    for r in body:
        parts = [f"{h}: {c}" if h else c for h, c in zip(header, r) if c]
        lines.append("- " + "; ".join(parts))
    return "\n".join(lines)


def _page_blocks(page, pno: int) -> list[Block]:
    tables = page.find_tables()
    boxes = [t.bbox for t in tables]

    def outside(obj):
        x = (obj["x0"] + obj["x1"]) / 2
        y = (obj["top"] + obj["bottom"]) / 2
        return not any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in boxes)

    items: list[tuple[float, Block]] = []
    for line in page.filter(outside).extract_text_lines():
        txt = line["text"].strip()
        if not txt or any(p.match(txt) for p in NOISE):
            continue
        items.append((line["top"], Block(pno, txt.replace(BULLET, "-").replace("(cid:127)", "-"))))
    for t in tables:
        txt = _table_to_text(t.extract())
        if txt:
            items.append((t.bbox[1], Block(pno, txt, True)))
    items.sort(key=lambda x: x[0])
    return [b for _, b in items]


def parse_pdf(path: Path) -> tuple[list[Block], int]:
    with pdfplumber.open(path) as pdf:
        blocks = []
        for i, page in enumerate(pdf.pages, 1):
            blocks.extend(_page_blocks(page, i))
        return blocks, len(pdf.pages)


def chunk_document(path: Path, doc_id: str, title: str, doc_type: str,
                   max_chars: int = 1100) -> list[Chunk]:
    blocks, _ = parse_pdf(path)
    sections: list[dict] = []
    cur = dict(h1="Document Control", h2=None, page=1, lines=[])
    for b in blocks:
        if not b.is_table:
            m2, m1 = H2.match(b.text), H1.match(b.text)
            if m2 or m1:
                if cur["lines"]:
                    sections.append(cur)
                h1 = cur["h1"] if m2 else b.text
                cur = dict(h1=h1, h2=b.text if m2 else None, page=b.page, lines=[])
                continue
        cur["lines"].append((b.page, b.text))
    if cur["lines"]:
        sections.append(cur)

    chunks: list[Chunk] = []
    for s in sections:
        heading = s["h1"] + (f" > {s['h2']}" if s["h2"] else "")
        buf, pages = [], []
        for page, text in s["lines"]:
            # long table blocks are split on row boundaries
            for piece in text.split("\n") if len(text) > max_chars else [text]:
                if buf and sum(len(x) for x in buf) + len(piece) > max_chars:
                    chunks.append(Chunk(doc_id, title, doc_type, heading, pages[0], pages[-1], "\n".join(buf)))
                    buf, pages = buf[-1:] if len(buf[-1]) < 300 else [], pages[-1:] if len(buf[-1]) < 300 else []
                buf.append(piece)
                pages.append(page)
        if buf:
            chunks.append(Chunk(doc_id, title, doc_type, heading, pages[0], pages[-1], "\n".join(buf)))
    for i, c in enumerate(chunks, 1):
        c.chunk_id = f"{doc_id}#c{i:03d}"
    return chunks
