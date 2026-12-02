"""Plant Copilot - machines, maintenance, quality, production and procedures."""
import pandas as pd
import streamlit as st

from app import ui
from copilot import config as cfg
from copilot import chat_history as H
from copilot import db, llm
from copilot.chat.agent import answer
from copilot.chat.tools import ChatState
from copilot.services import machine_service as ms

EXAMPLES = {
    "📦 Production": ["How much did each machine produce yesterday?",
                      "Compare the output of all machines last week",
                      "Show the daily output of Sachet Packing Machine 4 for the last 14 days",
                      "Which machine had the most downtime last month?"],
    "🔧 Maintenance": ["Which machine needs attention today?",
                       "When was Sachet Packing Machine 4 last maintained?",
                       "What maintenance is overdue in the plant?",
                       "Show the sensor readings of Sachet Packing Machine 4"],
    "🧭 Investigate": ["Sachet Packing Machine 4 is overheating, vibrating and some packs have incorrect sealing. "
                       "Please investigate.",
                       "What did we do to fix bearing problems on Sachet Packing Machine 4, and did it work?",
                       "Generate the investigation report"],
    "📘 Manuals & SOPs": ["How do I operate Blister Packing Machine 1?",
                          "What does the manual say about overheating?",
                          "How should a bearing be inspected?"],
}
FOLLOW_UPS = {
    "list_machines": ["Which machine needs attention today?", "What maintenance is overdue in the plant?"],
    "plant_overview": ["Which machine has the most breakdowns?", "What is the current vibration of all machines?",
                       "When was {m} last maintained?"],
    "machine_overview": ["When was {m} last maintained?", "Show the sensor readings of {m}", "Show incidents for {m}"],
    "last_maintenance": ["Show the sensor readings of {m}", "Which parts were replaced on {m}?",
                         "What maintenance is overdue on {m}?"],
    "maintenance_history": ["Which parts were replaced on {m}?", "Show incidents for {m}"],
    "maintenance_schedule": ["When was {m} last maintained?", "How is the heater and thermocouple calibration done?"],
    "parts_replaced": ["What did we do to fix bearing problems on {m}, and did it work?", "Show incidents for {m}"],
    "sensor_readings": ["{m} is overheating and vibrating. Please investigate.",
                        "Any patterns between maintenance and failures on {m}?"],
    "incident_list": ["What did we do to fix these problems on {m}, and did it work?", "Show the sensor readings of {m}"],
    "similar_incidents": ["What did we do to fix these problems on {m}, and did it work?",
                          "Any patterns between maintenance and failures on {m}?"],
    "record_details": ["Show incidents for {m}", "What quality complaints are linked to {m}?"],
    "quality_complaints": ["Show the daily output and rejects of {m} for the last 14 days",
                           "Any patterns between maintenance and failures on {m}?"],
    "corrective_actions": ["Any patterns between maintenance and failures on {m}?", "How should a bearing be inspected?"],
    "cross_domain_patterns": ["{m} is overheating and vibrating. Please investigate.", "Show incidents for {m}"],
    "ask_documents": ["When was {m} last maintained?", "What maintenance is overdue on {m}?"],
    "investigate_problem": ["Generate the investigation report", "Have similar machines experienced this issue?",
                            "What did we do to fix bearing problems on {m}, and did it work?",
                            "Show the daily output and rejects of {m} for the last 14 days"],
    "generate_report": ["Which machine needs attention today?", "What maintenance is overdue in the plant?"],
    "production_report": ["Compare the output of all machines last week", "Which machine had the most downtime last month?",
                          "What was the OEE of {m} last month?"],
    "none": ["Which machine needs attention today?", "Which machines do we have?"],
    "conversation": ["Which machine needs attention today?", "When was Sachet Packing Machine 4 last maintained?",
                     "What maintenance is overdue in the plant?"],
}
TOOL_LABEL = {
    "list_machines": "Machine list", "plant_overview": "Plant-wide comparison", "machine_overview": "Machine overview", "last_maintenance": "Maintenance records",
    "maintenance_history": "Maintenance records", "maintenance_schedule": "PM schedule", "parts_replaced": "Parts records",
    "sensor_readings": "Sensor data", "incident_list": "Incident records", "similar_incidents": "Incident search",
    "record_details": "Record lookup", "quality_complaints": "Complaint records", "corrective_actions": "Corrective actions",
    "cross_domain_patterns": "Cross-domain analysis", "ask_documents": "Manuals & SOPs", "investigate_problem": "Investigation",
    "generate_report": "Report builder", "production_report": "Production records", "none": "Out of scope",
}

st.session_state.setdefault("messages", [])
st.session_state.setdefault("chat_state", ChatState())
st.session_state.setdefault("plant_conv_id", H.new_id())
state: ChatState = st.session_state["chat_state"]


def ask(q: str):
    st.session_state["pending"] = q


def new_conversation():
    st.session_state["messages"] = []
    st.session_state["chat_state"] = ChatState()
    st.session_state["plant_conv_id"] = H.new_id()


def load_conversation(conv_id: str):
    messages, saved = H.load(conv_id)
    st.session_state["messages"] = messages
    st.session_state["chat_state"] = ChatState(machine_id=saved.get("machine_id"), last_problem=saved.get("last_problem"))
    st.session_state["plant_conv_id"] = conv_id


def delete_conversation(conv_id: str):
    H.delete(conv_id)
    if conv_id == st.session_state["plant_conv_id"]:
        new_conversation()


# ----------------------------------------------------------------------------- sidebar
with st.sidebar:
    st.markdown(f"## 🏭 {cfg.COMPANY_NAME}")
    st.caption("Industrial Intelligence Copilot · Maintenance, Quality & Production")
    ok, _ = llm.is_available()
    st.caption(("🟢" if ok else "🔴") + f" Local AI: {cfg.LLM_MODEL}" + ("" if ok else " - not running (record lookups still work)"))
    st.caption(f"📅 Data as of **{db.today():%d %b %Y}** · runs fully offline")
    st.markdown("**Machines**")
    st.dataframe(pd.DataFrame(ms.all_machines())[["machine_id", "machine_name"]].rename(
        columns={"machine_id": "ID", "machine_name": "Name"}), hide_index=True, width="stretch")
    if state.machine_id:
        st.caption(f"Talking about: **{ms.get_machine(state.machine_id)['machine_name']}**")
    show_how = st.toggle("Show how each answer was produced", value=False)
    st.button("➕ New conversation", width="stretch", on_click=new_conversation)
    ui.render_import("plant")
    ui.render_document_upload()
    ui.render_history("plant", st.session_state["plant_conv_id"], load_conversation, delete_conversation)
    st.caption("Source labels: 🗂️ Record · 📄 Document · 📈 Computed · 🕘 Historical · 🤖 AI · 💡 Suggestion · ⚠️ Missing")


# ----------------------------------------------------------------------------- rendering
def render_answer(a, key: str, last: bool):
    for i, s in enumerate(a.steps):
        r = s.result
        st.markdown(r.text)
        if r.plot:
            ui.plot_chart(r.plot)
        for name, df in r.tables:
            if df is not None and not df.empty:
                with st.expander(f"📋 Show table: {name} · {len(df)} row(s)",
                                 expanded=len(df) <= 6 and "Exact text" not in name):
                    st.dataframe(df, hide_index=True, width="stretch")
        if r.chart is not None and not r.chart.empty:
            c1, c2 = st.columns(2)
            c1.altair_chart(ui.trend_chart(r.chart, "vibration_mm_s", "Vibration (mm/s)", "mm/s",
                                           [(4.5, "Alert 4.5", ui.WARNING), (7.1, "Danger 7.1", ui.CRITICAL)]),
                            width="stretch")
            c2.altair_chart(ui.trend_chart(r.chart, "max_temp_c", "Max temperature (°C)", "°C"), width="stretch")
        if r.downloads:
            cols = st.columns(len(r.downloads))
            for col, (label, data, fname, mime) in zip(cols, r.downloads):
                col.download_button(f"⬇️ {label}", data, file_name=fname, mime=mime, key=f"{key}-{i}-{fname}",
                                    width="stretch")
        if r.note:
            st.caption(f"ℹ️ {r.note}")
        if show_how:
            with st.expander(f"How this was answered · {TOOL_LABEL.get(s.tool, s.tool)}"):
                st.markdown(f"{ui.badge(r.kind)} &nbsp;Tool **{s.tool}** chosen by *{a.route}* "
                            f"({a.route_seconds} s) · ran in {s.seconds} s", unsafe_allow_html=True)
                if s.args:
                    st.caption("Arguments: " + ", ".join(f"{k}={str(v)[:60]}" for k, v in s.args.items()))
                if r.sources:
                    st.caption("Records / documents used: " + ", ".join(dict.fromkeys(str(x) for x in r.sources[:40])))
                if r.removed:
                    st.markdown("**Statements removed by verification:**")
                    for x in r.removed:
                        st.markdown(f"- ~~{x}~~")
    if last and a.steps:
        m = ms.get_machine(state.machine_id)["machine_name"] if state.machine_id else "Sachet Packing Machine 4"
        sugg = [q.format(m=m) for q in FOLLOW_UPS.get(a.steps[-1].tool, FOLLOW_UPS["none"])]
        sugg = [q for q in sugg if q.lower() != a.question.lower()] or FOLLOW_UPS["none"]
        st.caption("You could also ask:")
        cols = st.columns(len(sugg))
        for n, (col, q) in enumerate(zip(cols, sugg)):
            col.button(q, key=f"{key}-fu{n}", on_click=ask, args=(q,), width="stretch")


# ----------------------------------------------------------------------------- chat
st.title("🏭 Plant Copilot")
st.caption(f"**{cfg.COMPANY_NAME}** · Ask about production, machines, maintenance, sensor data, incidents, quality "
           "complaints, corrective actions, manuals and SOPs. Numbers and tables come straight from the plant records.")

if not st.session_state["messages"]:
    with st.chat_message("assistant", avatar="🏭"):
        st.markdown(f"Hello! I'm the plant copilot for **{cfg.COMPANY_NAME}**. Here are some things you can ask me - "
                    "click one, or type your own question below:")
        cols = st.columns(len(EXAMPLES))
        for col, (topic, qs) in zip(cols, EXAMPLES.items()):
            col.markdown(f"**{topic}**")
            for n, q in enumerate(qs):
                col.button(q, key=f"ex-{topic}-{n}", on_click=ask, args=(q,), width="stretch")

msgs = st.session_state["messages"]
for n, msg in enumerate(msgs):
    with st.chat_message(msg["role"], avatar="🧑‍🔧" if msg["role"] == "user" else "🏭"):
        if msg["role"] == "user":
            st.markdown(msg["content"])
        else:
            render_answer(msg["content"], f"m{n}", last=(n == len(msgs) - 1))

question = st.chat_input("Ask about production, a machine, a problem, a record or a procedure...") \
    or st.session_state.pop("pending", None)
if question:
    msgs.append({"role": "user", "content": question})
    with st.chat_message("user", avatar="🧑‍🔧"):
        st.markdown(question)
    with st.chat_message("assistant", avatar="🏭"):
        with st.spinner("Looking it up..."):
            a = answer(question, state, use_llm=ok)
    msgs.append({"role": "assistant", "content": a})
    H.save(st.session_state["plant_conv_id"], "plant", msgs,
           {"machine_id": state.machine_id, "last_problem": state.last_problem})
    st.rerun()
