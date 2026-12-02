"""Shared Streamlit UI helpers: source badges, fact lists, charts."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import altair as alt  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from copilot.evidence import Fact, Source  # noqa: E402

# Badge = icon + text label (never colour alone)
BADGE = {
    Source.RECORD: ("🗂️", "Record", "#2a78d6"),
    Source.DOCUMENT: ("📄", "Document", "#1baf7a"),
    Source.USER: ("👤", "User input", "#52514e"),
    Source.HISTORICAL: ("🕘", "Historical", "#6250d6"),
    Source.COMPUTED: ("📈", "Computed", "#6250d6"),
    Source.AI: ("🤖", "AI summary", "#eb6834"),
    Source.SUGGESTION: ("💡", "Suggestion", "#eda100"),
    Source.MISSING: ("⚠️", "Missing", "#8a8984"),
}

SERIES = "#2a78d6"     # categorical slot 1
WARNING = "#fab219"    # status: warning
CRITICAL = "#d03b3b"   # status: critical


def badge(source: Source) -> str:
    icon, label, color = BADGE[source]
    return (f"<span style='border:1px solid {color};color:inherit;border-radius:10px;padding:1px 8px;"
            f"font-size:0.75rem;white-space:nowrap'>{icon} {label}</span>")


def render_facts(facts: list[Fact]):
    for f in facts:
        refs = f" <span style='opacity:.65;font-size:.8rem'>[{', '.join(f.refs[:6])}]</span>" if f.refs else ""
        note = f"<br><span style='font-size:.85rem'>↳ {f.note}</span>" if f.note else ""
        st.markdown(f"{badge(f.source)} &nbsp;**{f.label}:** {f.value}{refs}{note}", unsafe_allow_html=True)


def trend_chart(df: pd.DataFrame, field: str, title: str, unit: str,
                thresholds: list[tuple[float, str, str]] = (), height: int = 220) -> alt.LayerChart:
    """Single-series line with hover crosshair + tooltip and labelled threshold rules."""
    data = df[["reading_date", field]].dropna().copy()
    data["reading_date"] = pd.to_datetime(data["reading_date"])
    hover = alt.selection_point(nearest=True, on="pointerover", fields=["reading_date"], empty=False)
    base = alt.Chart(data).encode(x=alt.X("reading_date:T", title=None, axis=alt.Axis(grid=False, format="%d %b")))
    line = base.mark_line(color=SERIES, strokeWidth=2).encode(
        y=alt.Y(f"{field}:Q", title=unit, scale=alt.Scale(zero=False), axis=alt.Axis(gridOpacity=0.25)))
    points = base.mark_point(size=60, filled=True, color=SERIES).encode(
        y=f"{field}:Q", opacity=alt.condition(hover, alt.value(1), alt.value(0)))
    rule = base.mark_rule(color="#8a8984", strokeWidth=1).encode(
        opacity=alt.condition(hover, alt.value(0.6), alt.value(0)),
        tooltip=[alt.Tooltip("reading_date:T", title="Date", format="%d %b %Y"),
                 alt.Tooltip(f"{field}:Q", title=title, format=".1f")]).add_params(hover)
    layers = [line, points, rule]
    if thresholds:
        th = pd.DataFrame(thresholds, columns=["value", "label", "color"])
        layers.append(alt.Chart(th).mark_rule(strokeDash=[4, 4], strokeWidth=1).encode(
            y="value:Q", color=alt.Color("color:N", scale=None)))
        layers.append(alt.Chart(th).mark_text(align="left", dx=4, dy=-6, fontSize=11, color="#8a8984").encode(
            y="value:Q", x=alt.value(0), text="label:N"))
    return alt.layer(*layers).properties(title=title, height=height)


def plot_chart(p: dict):
    """Generic single-series chart: line (crosshair + tooltip) for time, horizontal bars for categories."""
    df = p["df"].copy()
    x, y = p["x"], p["y"]
    if p["x_type"] == "T":
        df[x] = pd.to_datetime(df[x])
    base = alt.Chart(df, title=p["title"])
    tip = [alt.Tooltip(f"{x}:{p['x_type']}"), alt.Tooltip(f"{y}:Q", format=",.1f")]
    if p["kind"] == "line":
        hover = alt.selection_point(nearest=True, on="pointerover", fields=[x], empty=False)
        line = base.mark_line(color=SERIES, strokeWidth=2).encode(
            x=alt.X(f"{x}:{p['x_type']}", title=None), y=alt.Y(f"{y}:Q", title=None, axis=alt.Axis(gridOpacity=0.25)))
        pts = base.mark_point(size=60, filled=True, color=SERIES).encode(
            x=f"{x}:{p['x_type']}", y=f"{y}:Q", opacity=alt.condition(hover, alt.value(1), alt.value(0)),
            tooltip=tip).add_params(hover)
        chart = line + pts
    else:
        chart = base.mark_bar(color=SERIES, cornerRadiusEnd=4).encode(
            y=alt.Y(f"{x}:N", sort="-x", title=None), x=alt.X(f"{y}:Q", title=None, axis=alt.Axis(gridOpacity=0.25)),
            tooltip=tip)
    st.altair_chart(chart.properties(height=260), width="stretch")


def render_history(assistant: str, current_id: str | None, on_load, on_delete):
    """Sidebar list of saved conversations (kept 30 days). Click to reopen, 🗑 to delete."""
    from copilot import chat_history as H
    st.markdown(f"**💬 Chat history** · last {H.RETENTION_DAYS} days")
    convs = H.list_conversations(assistant)
    if not convs:
        st.caption("No saved conversations yet - your chats are saved automatically.")
        return
    for c in convs[:25]:
        day = pd.Timestamp(c["updated"]).strftime("%d %b")
        active = c["id"] == current_id
        a, b = st.columns([6, 1])
        a.button(f"{'▶ ' if active else ''}{day} · {c['title']}", key=f"h-{assistant}-{c['id']}",
                 help=f"Last updated {c['updated'].replace('T', ' ')} · {c['questions']} question(s)",
                 on_click=on_load, args=(c["id"],), width="stretch", type="primary" if active else "secondary")
        b.button("🗑", key=f"hd-{assistant}-{c['id']}", help="Delete this conversation",
                 on_click=on_delete, args=(c["id"],))


STYLE = """
<style>
/* compact, ChatGPT-like reading size */
.stApp, .stApp p, .stApp li, .stApp label { font-size: 14px; }
[data-testid="stMarkdownContainer"] p, [data-testid="stMarkdownContainer"] li { font-size: 14px; line-height: 1.55; }
[data-testid="stChatMessage"] { padding: 0.6rem 0.8rem; }
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p { font-size: 12px; }
h1 { font-size: 1.55rem !important; padding-bottom: 0.2rem !important; }
h2 { font-size: 1.2rem !important; }
h3 { font-size: 1.02rem !important; }
[data-testid="stMetricValue"] { font-size: 1.3rem; }
/* suggestion buttons: small text, full question visible (wraps), left aligned */
.stButton button { padding: 0.35rem 0.6rem; min-height: 0; justify-content: flex-start; text-align: left; }
.stButton button p { font-size: 12.5px !important; line-height: 1.3; white-space: normal; text-align: left; }
.stDownloadButton button p { font-size: 12.5px !important; }
/* sidebar */
[data-testid="stSidebar"] p, [data-testid="stSidebar"] li, [data-testid="stSidebar"] label { font-size: 12.5px; }
[data-testid="stSidebar"] h2 { font-size: 1.05rem !important; }
[data-testid="stSidebar"] .stButton button p { font-size: 12px !important; }
/* chat input and expanders */
[data-testid="stChatInput"] textarea { font-size: 14px; }
[data-testid="stExpander"] summary p { font-size: 13px; }
</style>
"""


def apply_style():
    st.markdown(STYLE, unsafe_allow_html=True)


def render_import(assistant: str):
    """Sidebar panel: download template -> upload CSV -> preview (valid / rejected) -> import -> audit log."""
    from copilot import importer as I
    with st.expander("⬆️ Import new data"):
        options = I.datasets_for(assistant)
        d = st.selectbox("What are you importing?", options, format_func=lambda x: x.label, key=f"imp-ds-{assistant}")
        st.caption(d.help + " Dates: DD-MM-YYYY or YYYY-MM-DD.")
        st.download_button("Download CSV template", I.template_csv(d.key), file_name=f"template_{d.key}.csv",
                           mime="text/csv", key=f"imp-tpl-{assistant}-{d.key}", width="stretch")
        up = st.file_uploader("Upload CSV", type=["csv"], key=f"imp-file-{assistant}-{d.key}")
        if up is not None:
            good, bad = I.validate(d.key, up.getvalue())
            st.markdown(f"✅ **{len(good)}** row(s) ready · ❌ **{len(bad)}** rejected")
            if not bad.empty:
                st.dataframe(bad, hide_index=True, width="stretch")
            if not good.empty:
                st.dataframe(good.head(10), hide_index=True, width="stretch")
                if st.button(f"Import {len(good)} row(s)", type="primary", key=f"imp-go-{assistant}-{d.key}",
                             width="stretch"):
                    try:
                        msg = I.save(d.key, good, up.name, rejected=len(bad),
                                     user=st.session_state.get("reviewer") or "app user")
                        st.session_state[f"imp-msg-{assistant}"] = "✅ " + msg
                    except Exception as e:  # noqa: BLE001 - show the reason, keep the app running
                        st.session_state[f"imp-msg-{assistant}"] = f"❌ Import failed: {e}"
                    st.rerun()
        if st.session_state.get(f"imp-msg-{assistant}"):
            st.info(st.session_state[f"imp-msg-{assistant}"])
        log = I.import_log(assistant)
        if not log.empty:
            st.caption("Import log (latest first)")
            st.dataframe(log, hide_index=True, width="stretch")


def render_document_upload():
    """Sidebar panel: upload a PDF / Word / text document -> automatically split into sections and made searchable."""
    from copilot import importer as I
    from copilot.services import machine_service as ms
    with st.expander("📄 Upload a document"):
        st.caption("PDF, Word (.docx), .txt or .md. It is split into sections automatically and the Manuals & SOPs "
                   "answers can cite it straight away.")
        up = st.file_uploader("Document", type=["pdf", "docx", "txt", "md"], key="doc-up")
        title = st.text_input("Title", key="doc-title", placeholder="e.g. Nitrogen purge procedure")
        doc_type = st.selectbox("Type", I.DOC_TYPES, key="doc-type")
        types = {"ALL": "All machines"} | {m["type_code"]: m["machine_type"] for m in ms.all_machines()}
        mtype = st.selectbox("Applies to", list(types), format_func=lambda k: types[k], key="doc-mtype")
        version = st.text_input("Version", "1.0", key="doc-version")
        if up is not None and st.button("Upload and index", type="primary", key="doc-go", width="stretch"):
            with st.spinner("Reading, splitting into sections and indexing..."):
                try:
                    st.session_state["doc-msg"] = "✅ " + I.ingest_document(
                        up.getvalue(), up.name, title or up.name.rsplit(".", 1)[0], doc_type, mtype, version,
                        user=st.session_state.get("reviewer") or "app user")
                except Exception as e:  # noqa: BLE001 - show the reason, keep the app running
                    st.session_state["doc-msg"] = f"❌ {e}"
            st.rerun()
        if st.session_state.get("doc-msg"):
            st.info(st.session_state["doc-msg"])
        docs = I.uploaded_documents()
        if not docs.empty:
            st.caption("Uploaded documents")
            st.dataframe(docs, hide_index=True, width="stretch")
            gone = st.selectbox("Delete an uploaded document", ["-"] + docs["doc_id"].tolist(), key="doc-del")
            if gone != "-" and st.button(f"Delete {gone}", key="doc-del-go", width="stretch"):
                st.session_state["doc-msg"] = "🗑️ " + I.delete_document(gone)
                st.rerun()
