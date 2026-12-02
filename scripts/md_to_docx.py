"""Convert docs/DOCUMENTATION.md to a formatted Word document.

Run: python -m scripts.md_to_docx [input.md] [output.docx]
Handles headings, paragraphs, bullet / numbered lists, tables, code blocks, **bold**, *italic* and `code`.
"""
import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.shared import Pt, RGBColor

INLINE = re.compile(r"\*\*(.+?)\*\*|(?<![\w*])\*(.+?)\*(?!\w)|`(.+?)`")


def runs(par, text: str):
    pos = 0
    for m in INLINE.finditer(text):
        if m.start() > pos:
            par.add_run(text[pos:m.start()])
        if m.group(1):
            par.add_run(m.group(1)).bold = True
        elif m.group(2):
            par.add_run(m.group(2)).italic = True
        else:
            r = par.add_run(m.group(3))
            r.font.name, r.font.size = "Consolas", Pt(9)
        pos = m.end()
    if pos < len(text):
        par.add_run(text[pos:])


def convert(md_path: Path, out_path: Path):
    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(10.5)
    lines = md_path.read_text(encoding="utf-8").splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if s.startswith("```"):                                   # code block
            code = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            p = doc.add_paragraph()
            r = p.add_run("\n".join(code))
            r.font.name, r.font.size = "Consolas", Pt(7.5)
            r.font.color.rgb = RGBColor(0x1F, 0x2D, 0x3D)
        elif s.startswith("|"):                                   # table
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            i -= 1
            t = doc.add_table(rows=len(rows), cols=len(rows[0]))
            t.style = "Light Grid Accent 1"
            t.alignment = WD_TABLE_ALIGNMENT.LEFT
            for r_i, row in enumerate(rows):
                for c_i, cell in enumerate(row[:len(rows[0])]):
                    par = t.cell(r_i, c_i).paragraphs[0]
                    runs(par, cell)
                    for run in par.runs:
                        run.font.size = Pt(9)
                        if r_i == 0:
                            run.bold = True
            doc.add_paragraph()
        elif s.startswith("#"):
            level = len(s) - len(s.lstrip("#"))
            doc.add_heading(s.lstrip("# ").strip(), level=0 if level == 1 else min(level - 1, 3))
        elif s == "---":
            pass
        elif re.match(r"^[-*] ", s):
            indent = len(line) - len(line.lstrip())
            runs(doc.add_paragraph(style="List Bullet 2" if indent >= 2 else "List Bullet"), s[2:])
        elif re.match(r"^\d+\. ", s):
            runs(doc.add_paragraph(style="List Number"), re.sub(r"^\d+\.\s*", "", s))
        elif s:
            runs(doc.add_paragraph(), s)
        i += 1
    doc.save(out_path)
    print(f"Written {out_path}")


if __name__ == "__main__":
    src = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/DOCUMENTATION.md")
    convert(src, Path(sys.argv[2] if len(sys.argv) > 2 else src.with_suffix(".docx")))
