"""Medicines Inquiry - a separate assistant over the medicines database (data/medicines.db)."""
import pandas as pd
import streamlit as st

from app import ui
from copilot import chat_history as H
from copilot import config as cfg
from copilot import llm
from copilot import medicines as M

RECOMMENDED = {
    "💊 Our medicines": ["What all types of medicines do we produce?",
                        "Which of our medicines need a prescription?",
                        "Tell me about XYZ Amoxyl 250"],
    "📦 Production & targets": ["How many packs did we produce yesterday and what was the target?",
                                "Did we meet yesterday's target?",
                                "Which medicine missed its target the most this month?",
                                "Show daily production vs target of ORS Kids for the last 14 days",
                                "Which medicines did we produce on 01-12-2026?",
                                "Which therapeutic category had the highest production in the last 30 days?"],
    "🧾 Batches & quality": ["Which batches were rejected last month?",
                            "How many batches of each medicine did we make last month?",
                            "Which batches expire first?",
                            "What is the average yield per medicine?"],
}
FOLLOW_UPS = {
    "catalogue": ["How many packs did we produce yesterday and what was the target?", "Tell me about XYZ Cetrizen"],
    "medicine_details": ["Show daily production vs target of this medicine for the last 14 days",
                         "Which batches of this medicine were made last month?"],
    "production_vs_target": ["Which medicine missed its target the most this month?",
                             "Which therapeutic category had the highest production in the last 30 days?",
                             "Which batches were rejected last month?"],
    "batch_lookup": ["What is the average yield per medicine?", "Which batches expire first?"],
    "custom_query": ["How many packs did we produce yesterday and what was the target?",
                     "What all types of medicines do we produce?"],
    "none": ["What all types of medicines do we produce?", "Did we meet yesterday's target?"],
}

st.session_state.setdefault("med_messages", [])
st.session_state.setdefault("med_conv_id", H.new_id())


def ask(q: str):
    st.session_state["med_pending"] = q


def new_conversation():
    st.session_state["med_messages"] = []
    st.session_state["med_last"] = None
    st.session_state["med_conv_id"] = H.new_id()


def load_conversation(conv_id: str):
    messages, saved = H.load(conv_id)
    st.session_state["med_messages"] = messages
    st.session_state["med_last"] = saved.get("med_last")
    st.session_state["med_conv_id"] = conv_id


def delete_conversation(conv_id: str):
    H.delete(conv_id)
    if conv_id == st.session_state["med_conv_id"]:
        new_conversation()


with st.sidebar:
    st.markdown(f"## 💊 {cfg.COMPANY_NAME}")
    st.caption("Medicines Inquiry · catalogue, production vs target, batches")
    ok, _ = llm.is_available()
    st.caption(("🟢" if ok else "🔴") + f" Local AI: {cfg.LLM_MODEL}" + ("" if ok else " - not running (basic questions still work)"))
    st.caption(f"📅 Holds the **last 30 days**: {M.data_from():%d %b} to {M.today():%d %b %Y} · separate database: "
               f"`medicines.db`")
    st.markdown("**Medicines**")
    st.dataframe(pd.DataFrame(M.rows("SELECT brand_name, strength, dosage_form FROM medicines ORDER BY brand_name"))
                 .rename(columns={"brand_name": "Brand", "strength": "Strength", "dosage_form": "Form"}),
                 hide_index=True, width="stretch")
    st.button("➕ New conversation", width="stretch", key="med_clear", on_click=new_conversation)
    ui.render_import("medicines")
    ui.render_history("medicines", st.session_state["med_conv_id"], load_conversation, delete_conversation)


def render(r: M.MedResult, key: str, last: bool, question: str):
    st.markdown(r.text)
    if r.plot:
        ui.plot_chart(r.plot)
    for name, df in r.tables:
        if df is not None and not df.empty:
            with st.expander(f"📋 Show table: {name} · {len(df)} row(s)", expanded=False):
                st.dataframe(df, hide_index=True, width="stretch")
    if r.sql:
        with st.expander("🔎 SQL query used (read-only)", expanded=r.tool == "custom_query"):
            st.code(r.sql, language="sql")
    if r.note:
        st.caption(f"ℹ️ {r.note}")
    st.caption(f"Answered by: {r.tool.replace('_', ' ')} · {r.route} · {r.seconds} s")
    if last:
        sugg = [q for q in FOLLOW_UPS.get(r.tool, FOLLOW_UPS["none"]) if q.lower() != question.lower()]
        st.caption("You could also ask:")
        cols = st.columns(len(sugg))
        for n, (col, q) in enumerate(zip(cols, sugg)):
            col.button(q, key=f"{key}-fu{n}", on_click=ask, args=(q,), width="stretch")


st.title("💊 Medicines Inquiry")
st.caption(f"Ask about the medicines **{cfg.COMPANY_NAME}** produces: the catalogue, how many packs were made, targets "
           "and achievement, batches, expiry and QC status. Numbers come straight from the medicines database.")

msgs = st.session_state["med_messages"]
if not msgs:
    with st.chat_message("assistant", avatar="💊"):
        st.markdown("Hello! Here are some things you can ask me - click one, or type your own question below:")
        cols = st.columns(len(RECOMMENDED))
        for col, (topic, qs) in zip(cols, RECOMMENDED.items()):
            col.markdown(f"**{topic}**")
            for n, q in enumerate(qs):
                col.button(q, key=f"mex-{topic}-{n}", on_click=ask, args=(q,), width="stretch")

for n, msg in enumerate(msgs):
    with st.chat_message(msg["role"], avatar="🧑‍💼" if msg["role"] == "user" else "💊"):
        if msg["role"] == "user":
            st.markdown(msg["content"])
        else:
            render(msg["content"], f"med{n}", last=(n == len(msgs) - 1), question=msgs[n - 1]["content"])

question = st.chat_input("Ask about medicines, production vs target, batches...") or st.session_state.pop("med_pending", None)
if question:
    found = M.find_medicines(question)
    if found:                                     # remember the medicine for follow-ups ("this medicine", "it")
        st.session_state["med_last"] = M.rows("SELECT brand_name FROM medicines WHERE medicine_id=?",
                                              (found[0],))[0]["brand_name"]
    elif st.session_state.get("med_last"):
        import re
        question = re.sub(r"\b(this|that) medicine\b", st.session_state["med_last"], question, flags=re.I)
    msgs.append({"role": "user", "content": question})
    with st.chat_message("user", avatar="🧑‍💼"):
        st.markdown(question)
    with st.chat_message("assistant", avatar="💊"):
        with st.spinner("Looking it up..."):
            res = M.answer(question, use_llm=ok)
    msgs.append({"role": "assistant", "content": res})
    H.save(st.session_state["med_conv_id"], "medicines", msgs, {"med_last": st.session_state.get("med_last")})
    st.rerun()
