"""Convert DOCUMENTATION.md to a formatted Word document.

Run: python -m scripts.md_to_docx [input.md] [output.docx]
Handles headings, paragraphs, bullet / numbered lists, tables, code blocks, **bold**, *italic* and `code`.
"""
import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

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


NODE = re.compile(r'^\s*\w+\["(.*)"\](?::::(\w+))?\s*$')
COLOURS = {"src": ("E2EFDA", "70AD47"), "done": ("E2EFDA", "70AD47"), "step": ("DEEAF6", "5B9BD5")}


def _cell_style(cell, fill: str, border: str):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear"), shd.set(qn("w:color"), "auto"), shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)
    borders = OxmlElement("w:tcBorders")
    for side in ("top", "left", "bottom", "right"):
        b = OxmlElement(f"w:{side}")
        for k, v in (("val", "single"), ("sz", "6"), ("space", "0"), ("color", border)):
            b.set(qn(f"w:{k}"), v)
        borders.append(b)
    tc_pr.append(borders)


def flow(doc, block: list[str]):
    """Render a linear Mermaid flowchart (nodes in order, ':::src/step/done' classes) as stacked boxes."""
    nodes = [m for m in (NODE.match(l) for l in block) if m]
    for n, m in enumerate(nodes):
        label, kind = m.group(1), m.group(2) or "step"
        parts = re.split(r"<br\s*/?>", label)
        title = re.sub(r"</?b>", "", parts[0])
        fill, border = COLOURS.get(kind, COLOURS["step"])
        t = doc.add_table(rows=1, cols=1)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        cell = t.cell(0, 0)
        cell.width = Cm(15)
        _cell_style(cell, fill, border)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(title)
        r.bold, r.font.size, r.font.color.rgb = True, Pt(10.5), RGBColor(0x1F, 0x38, 0x64)
        for line in parts[1:]:
            q = cell.add_paragraph()
            q.alignment = WD_ALIGN_PARAGRAPH.CENTER
            q.paragraph_format.space_after = Pt(0)
            q.add_run(re.sub(r"</?b>", "", line)).font.size = Pt(9)
        p.paragraph_format.space_before = Pt(3)
        p.paragraph_format.space_after = Pt(1)
        cell.paragraphs[-1].paragraph_format.space_after = Pt(4)
        if n < len(nodes) - 1:
            a = doc.add_paragraph()
            a.alignment = WD_ALIGN_PARAGRAPH.CENTER
            a.paragraph_format.space_before = a.paragraph_format.space_after = Pt(0)
            ar = a.add_run("▼")
            ar.font.size, ar.font.color.rgb = Pt(10), RGBColor(0x80, 0x80, 0x80)
    doc.add_paragraph()


def convert(md_path: Path, out_path: Path):
    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(10.5)
    lines = md_path.read_text(encoding="utf-8").splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if s.startswith("```mermaid"):                            # flow diagram -> boxes
            block = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                block.append(lines[i])
                i += 1
            flow(doc, block)
        elif s.startswith("```"):                                 # code block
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
    src = Path(sys.argv[1] if len(sys.argv) > 1 else "DOCUMENTATION.md")
    convert(src, Path(sys.argv[2] if len(sys.argv) > 2 else src.with_suffix(".docx")))
