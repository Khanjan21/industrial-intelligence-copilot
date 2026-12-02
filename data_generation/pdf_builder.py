"""Render structured document content to controlled-copy style PDFs (reportlab).

Document structure:
  meta     = dict(doc_id, title, doc_type, version, effective_date, owner, applicable, prepared, approved)
  sections = [dict(heading="1. Purpose", blocks=[block, ...]), ...]
  block    = ("p", text) | ("h2", text) | ("bullets", [..]) | ("steps", [..]) | ("table", [header, *rows])
           | ("warning", text) | ("note", text)
"""
from __future__ import annotations

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (KeepTogether, ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer,
                                Table, TableStyle)

_ss = getSampleStyleSheet()
ST = {
    "title": ParagraphStyle("t", parent=_ss["Title"], fontSize=16, leading=20, spaceAfter=6),
    "sub": ParagraphStyle("s", parent=_ss["Normal"], fontSize=10, alignment=TA_CENTER, textColor=colors.HexColor("#444444")),
    "h1": ParagraphStyle("h1", parent=_ss["Heading2"], fontSize=12.5, spaceBefore=10, spaceAfter=4,
                         textColor=colors.HexColor("#0B3D6B")),
    "h2": ParagraphStyle("h2", parent=_ss["Heading3"], fontSize=10.5, spaceBefore=6, spaceAfter=3),
    "p": ParagraphStyle("p", parent=_ss["BodyText"], fontSize=9.5, leading=13),
    "cell": ParagraphStyle("c", parent=_ss["BodyText"], fontSize=8.5, leading=10.5),
    "cellb": ParagraphStyle("cb", parent=_ss["BodyText"], fontSize=8.5, leading=10.5, fontName="Helvetica-Bold"),
    "box": ParagraphStyle("b", parent=_ss["BodyText"], fontSize=9, leading=12),
}


def _esc(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _table(data: list[list], widths=None):
    rows = [[Paragraph(_esc(c), ST["cellb"] if i == 0 else ST["cell"]) for c in r] for i, r in enumerate(data)]
    t = Table(rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#8A8A8A")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DCE6F1")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]))
    return t


def _box(text: str, kind: str):
    label, bg, border = {"warning": ("WARNING", "#FDECEA", "#C0392B"),
                         "note": ("NOTE", "#EEF5FB", "#2E86C1")}[kind]
    t = Table([[Paragraph(f"<b>{label}:</b> {_esc(text)}", ST["box"])]], colWidths=[170 * mm])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(bg)),
                           ("BOX", (0, 0), (-1, -1), 1, colors.HexColor(border)),
                           ("LEFTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 4),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return t


def _list(items, numbered: bool):
    return ListFlowable([ListItem(Paragraph(_esc(i), ST["p"]), leftIndent=12) for i in items],
                        bulletType="1" if numbered else "bullet", start=1 if numbered else None,
                        leftIndent=14, bulletFontSize=8.5)


def build_pdf(path: Path, meta: dict, sections: list[dict]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    story = [Paragraph(_esc(meta["title"]), ST["title"]),
             Paragraph(f"{_esc(meta['doc_type'])} &nbsp;|&nbsp; {_esc(meta['doc_id'])} &nbsp;|&nbsp; Version {_esc(meta['version'])}", ST["sub"]),
             Spacer(1, 6)]
    ctrl = [["Company", meta.get("company", "-"), "Document type", meta["doc_type"]],
            ["Document No.", meta["doc_id"], "Version", meta["version"]],
            ["Effective Date", meta["effective_date"], "Next Review", meta.get("review_date", "-")],
            ["Owner Department", meta["owner"], "Status", "Approved - Effective"],
            ["Applicable To", meta["applicable"], "", ""],
            ["Prepared By", meta.get("prepared", "-"), "Approved By", meta.get("approved", "-")]]
    t = _table([["Document Control", "", "", ""]] + ctrl, widths=[32 * mm, 58 * mm, 26 * mm, 54 * mm])
    t.setStyle(TableStyle([("SPAN", (0, 0), (-1, 0)), ("SPAN", (1, 5), (3, 5))]))  # row 5 = "Applicable To"
    story += [t, Spacer(1, 8)]
    for sec in sections:
        story.append(Paragraph(_esc(sec["heading"]), ST["h1"]))
        for kind, content in sec["blocks"]:
            if kind == "p":
                story.append(Paragraph(_esc(content), ST["p"]))
                story.append(Spacer(1, 3))
            elif kind == "h2":
                story.append(Paragraph(_esc(content), ST["h2"]))
            elif kind == "bullets":
                story.append(_list(content, False))
            elif kind == "steps":
                story.append(_list(content, True))
            elif kind == "table":
                ncol = len(content[0])
                widths = [170 * mm / ncol] * ncol
                if ncol == 3:
                    widths = [45 * mm, 55 * mm, 70 * mm]
                elif ncol == 4:
                    widths = [38 * mm, 42 * mm, 45 * mm, 45 * mm]
                story.append(_table(content, widths))
                story.append(Spacer(1, 4))
            elif kind in ("warning", "note"):
                story.append(KeepTogether([Spacer(1, 2), _box(content, kind), Spacer(1, 4)]))

    def on_page(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica-Bold", 7.5)
        canvas.setFillColor(colors.HexColor("#0B3D6B"))
        canvas.drawString(18 * mm, A4[1] - 12 * mm, f"CONTROLLED COPY · {meta.get('company', '')}".rstrip(" ·"))
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.black)
        canvas.drawRightString(A4[0] - 18 * mm, A4[1] - 12 * mm, f"{meta['doc_id']}  |  Version {meta['version']}")
        canvas.line(18 * mm, A4[1] - 13.5 * mm, A4[0] - 18 * mm, A4[1] - 13.5 * mm)
        canvas.drawString(18 * mm, 10 * mm, meta["title"][:95])
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=20 * mm, bottomMargin=18 * mm, title=meta["title"],
                            author=meta["owner"], subject=meta["doc_id"])
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return doc.page
