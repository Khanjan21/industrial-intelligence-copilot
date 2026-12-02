"""Turn any document (PDF, Word .docx, text / Markdown) into searchable sections.

- PDF: layout-aware text + tables as rows; numbered headings become sections. PDFs without numbered
  headings (most real-world PDFs) are split per page so nothing is lost.
- DOCX: Word heading styles (or numbered headings) become sections; tables become "Column: value" rows.
- TXT / MD: Markdown '#' headings or numbered headings become sections, otherwise paragraphs.
Long sections are split into ~1100-character chunks on line boundaries.
"""
from __future__ import annotations

import re
from pathlib import Path

from .pdf_parser import H1, H2, Chunk, chunk_document, parse_pdf

MAX_CHARS = 1100
BOILERPLATE = ("Document Control", "1. Purpose", "2. Scope", "3. Responsibilities", "7. Records", "8. References",
               "4. Records", "1. Introduction and Scope", "4. Main Assemblies")


def _split(doc_id, title, doc_type, sections: list[tuple[str, int, list[str]]]) -> list[Chunk]:
    """sections: (heading, page or 0, lines) -> size-limited chunks."""
    out: list[Chunk] = []
    for heading, page, lines in sections:
        buf: list[str] = []
        for line in lines:
            if buf and sum(len(x) for x in buf) + len(line) > MAX_CHARS:
                out.append(Chunk(doc_id, title, doc_type, heading, page, page, "\n".join(buf)))
                buf = []
            buf.append(line)
        if buf:
            out.append(Chunk(doc_id, title, doc_type, heading, page, page, "\n".join(buf)))
    for i, c in enumerate(out, 1):
        c.chunk_id = f"{doc_id}#c{i:03d}"
    return out


def _pdf(path: Path, doc_id, title, doc_type) -> list[Chunk]:
    chunks = chunk_document(path, doc_id, title, doc_type)
    if not any(c.text.strip() for c in chunks):
        raise ValueError("No text could be read from this PDF. It is probably a scanned image and needs OCR first.")
    if all(c.section.startswith("Document Control") for c in chunks):     # no numbered headings -> split per page
        blocks, _ = parse_pdf(path)
        pages: dict[int, list[str]] = {}
        for b in blocks:
            pages.setdefault(b.page, []).extend(b.text.splitlines())
        chunks = _split(doc_id, title, doc_type, [(f"Page {p}", p, ls) for p, ls in sorted(pages.items()) if ls])
    return chunks


def _docx(path: Path, doc_id, title, doc_type) -> list[Chunk]:
    from docx import Document
    d = Document(str(path))
    sections: list[tuple[str, int, list[str]]] = []
    cur, lines = "Introduction", []
    for block in d.element.body.iterchildren():
        tag = block.tag.split("}")[-1]
        if tag == "p":
            from docx.text.paragraph import Paragraph
            p = Paragraph(block, d)
            text = p.text.strip()
            if not text:
                continue
            if (p.style is not None and p.style.name.lower().startswith(("heading", "title"))) or H1.match(text) or H2.match(text):
                if lines:
                    sections.append((cur, 0, lines))
                cur, lines = text, []
            else:
                lines.append(text)
        elif tag == "tbl":
            from docx.table import Table
            t = Table(block, d)
            rows = [[c.text.strip() for c in r.cells] for r in t.rows]
            if rows:
                head = rows[0]
                lines += ["- " + "; ".join(f"{h}: {v}" if h else v for h, v in zip(head, r) if v) for r in rows[1:]]
    if lines:
        sections.append((cur, 0, lines))
    return _split(doc_id, title, doc_type, sections)


def _text(path: Path, doc_id, title, doc_type) -> list[Chunk]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    sections, cur, lines = [], "Introduction", []
    for line in raw.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("#") or H1.match(s) or H2.match(s):
            if lines:
                sections.append((cur, 0, lines))
            cur, lines = s.lstrip("# ").strip(), []
        else:
            lines.append(s)
    if lines:
        sections.append((cur, 0, lines))
    return _split(doc_id, title, doc_type, sections)


def chunk_file(path: Path, doc_id: str, title: str, doc_type: str) -> list[Chunk]:
    ext = path.suffix.lower()
    if ext == ".pdf":
        chunks = _pdf(path, doc_id, title, doc_type)
    elif ext == ".docx":
        chunks = _docx(path, doc_id, title, doc_type)
    elif ext in (".txt", ".md"):
        chunks = _text(path, doc_id, title, doc_type)
    else:
        raise ValueError(f"Unsupported file type {ext}. Use PDF, Word (.docx), .txt or .md.")
    if not chunks:
        raise ValueError("The document contains no readable text.")
    return chunks


def doc_entries(doc_id, title, doc_type, path, version, types) -> tuple[list[dict], list[str]]:
    """Index records + embedding texts for one document (shared by the full build and live uploads)."""
    records, texts = [], []
    for c in chunk_file(Path(path) if Path(path).is_absolute() else _root() / path, doc_id, title, doc_type):
        pages = "" if not c.page_start else (f"p.{c.page_start}" if c.page_start == c.page_end
                                             else f"pp.{c.page_start}-{c.page_end}")
        records.append(dict(id=c.chunk_id, text=c.text, search_text=f"{doc_id} {title} {c.section} {c.text}",
                            meta=dict(doc_id=doc_id, title=title, doc_type=doc_type, section=c.section, pages=pages,
                                      version=version, machine_types=types.split(","), file_path=str(path),
                                      boilerplate=c.section.startswith(BOILERPLATE))))
        texts.append(f"{c.section}\n{c.text}\n(from {doc_id})")
    return records, texts


def _root() -> Path:
    from .. import config as cfg
    return cfg.ROOT
