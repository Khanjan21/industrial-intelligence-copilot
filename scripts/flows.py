"""Architecture flow diagrams: one definition, two outputs.

    python -m scripts.flows        -> writes docs/images/flow-*.svg (shown in README / DOCUMENTATION on GitHub)
    scripts/md_to_docx.py          -> draws the same flows as coloured boxes in the Word document

Each flow is a list of (kind, title, detail). kind: "src" / "done" (green) or "step" (blue).
"""
import textwrap
from pathlib import Path
from xml.sax.saxutils import escape

FLOWS = {
    "build": [
        ("src", "Plant sources (synthetic for the demo)",
         "maintenance logs · incidents and CAPA · sensor readings · production shifts · batches · complaints · manuals and SOPs"),
        ("step", "1. Generate plant data",
         "3 years, 8 machines, one consistent fault story → copilot.db (18 tables) + medicines.db"),
        ("step", "2. Generate documents", "25 controlled PDFs: machine manuals, SOPs, work instructions (reportlab)"),
        ("step", "3. Chunk documents",
         "pdfplumber → one chunk per numbered section, tables kept as rows, page references → about 370 sections"),
        ("step", "4. Embed and index",
         "nomic-embed-text vectors → .npy + .json for documents, incidents, complaints · keyword index → BM25"),
        ("done", "Knowledge base ready", "data/copilot.db · data/medicines.db · data/index/ (vectors + metadata)"),
    ],
    "answer": [
        ("src", "Engineer asks in plain English",
         "e.g. “Sachet Packing Machine 4 is overheating and vibrating, please investigate”"),
        ("step", "1. Understand",
         "Qwen3-4B picks ONE of 19 tools (JSON schema, about 2 s) · unknown machine → refused · greetings → friendly reply"),
        ("step", "2. Fetch evidence",
         "SQL on SQLite (maintenance, sensors, production, incidents) · hybrid search: BM25 + vectors (RRF) · MiniLM rerank"),
        ("step", "3. Reason over evidence",
         "rules: recurrence, skipped PM, overdue tasks, sensor trends · a cause is listed only if records support it"),
        ("step", "4. Explain", "Qwen3-4B writes plain language from the evidence only"),
        ("step", "5. Verify",
         "citations must exist · numbers must appear in the source · root-cause claims removed · unknown IDs rejected"),
        ("done", "Answer shown",
         "plain words + tables and charts + numbered sources · optional 14-section Word/PDF report for sign-off"),
    ],
    "import": [
        ("src", "CSV file or document upload",
         "sensors · production · incidents · complaints · medicines · PDF / Word / TXT / MD"),
        ("step", "1. Validate and preview", "every row checked · rejected rows shown with a reason"),
        ("step", "2. Save", "upsert into SQLite (no duplicates) · entry written to the import_log audit table"),
        ("step", "3. Index live", "new incidents, complaints and document sections embedded and added to search"),
        ("done", "Searchable right away", "no rebuild, no restart"),
    ],
}

COLOURS = {"src": ("#E2EFDA", "#70AD47"), "done": ("#E2EFDA", "#70AD47"), "step": ("#DEEAF6", "#5B9BD5")}
W, BOX_W, WRAP = 820, 780, 122          # svg width, box width, characters per detail line
FONT = "Segoe UI, Helvetica, Arial, sans-serif"


def svg(flow: list[tuple[str, str, str]]) -> str:
    x, y, parts = (W - BOX_W) / 2, 4, []
    for n, (kind, title, detail) in enumerate(flow):
        lines = textwrap.wrap(detail, WRAP)
        h = 30 + 17 * len(lines)
        fill, stroke = COLOURS[kind]
        parts.append(f'<rect x="{x}" y="{y}" width="{BOX_W}" height="{h}" rx="4" fill="{fill}" stroke="{stroke}" stroke-width="1.2"/>')
        parts.append(f'<text x="{W / 2}" y="{y + 20}" text-anchor="middle" font-size="14" font-weight="700" fill="#1F3864">{escape(title)}</text>')
        for i, line in enumerate(lines):
            parts.append(f'<text x="{W / 2}" y="{y + 38 + 17 * i}" text-anchor="middle" font-size="12.5" fill="#24292F">{escape(line)}</text>')
        y += h
        if n < len(flow) - 1:
            parts.append(f'<path d="M{W / 2 - 6} {y + 5} L{W / 2 + 6} {y + 5} L{W / 2} {y + 13} Z" fill="#8C959F"/>')
            y += 18
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{y + 4}" viewBox="0 0 {W} {y + 4}" '
            f'font-family="{FONT}">\n' + "\n".join(parts) + "\n</svg>\n")


def main():
    out = Path(__file__).resolve().parent.parent / "docs" / "images"
    out.mkdir(parents=True, exist_ok=True)
    for name, flow in FLOWS.items():
        (out / f"flow-{name}.svg").write_text(svg(flow), encoding="utf-8")
        print(f"Written docs/images/flow-{name}.svg")


if __name__ == "__main__":
    main()
