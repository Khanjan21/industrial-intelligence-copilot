"""Chat agent: understands a question, picks the right tool(s), runs them.

Routing order (most reliable first):
 1. deterministic shortcuts - record ids (INC-062, QC-021 ...) and "generate report"
 2. the local LLM chooses tool(s) via native tool calling (it never answers itself)
 3. keyword fallback when the LLM is unavailable or picks nothing
 4. a fixed out-of-scope message
Arguments are sanitised: machines are resolved from the user's own words, and the
user's original text is passed as the question/problem (no LLM paraphrase).
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from .. import config as cfg
from .. import llm
from ..evidence import Source
from ..services import machine_service as ms
from ..services import symptoms as sym
from .tools import REQUIRES_MACHINE, TOOLS, ChatState, ToolResult

OUT_OF_SCOPE = (f"I can only answer questions about {cfg.COMPANY_NAME}'s machines, maintenance, sensor readings, "
                "incidents, quality complaints, corrective actions and controlled documents (manuals, SOPs, work "
                "instructions).")
_RECORD = re.compile(r"\b(INC|QC|MR|CA)-\d{2,5}\b", re.I)
_INT_ARGS = {"limit", "months", "days"}
PLANT_WIDE = re.compile(r"\b(plant|all (the )?machines|across|every machine|any machine|site|factory|overall)\b", re.I)
_TEXT_ARGS = {"question", "problem"}


@dataclass
class Step:
    tool: str
    args: dict
    result: ToolResult
    seconds: float


@dataclass
class Answer:
    question: str
    steps: list[Step] = field(default_factory=list)
    route: str = ""              # how the tool was chosen
    route_seconds: float = 0.0


ROUTER_SCHEMA = {
    "type": "object",
    "properties": {
        "tool": {"type": "string", "enum": list(TOOLS) + ["none"]},
        "machine": {"type": "string"},
        "only_overdue": {"type": "boolean"},
        "status": {"type": "string"},
        "defect": {"type": "string"},
        "maintenance_type": {"type": "string"},
        "limit": {"type": "integer"},
        "months": {"type": "integer"},
        "days": {"type": "integer"},
    },
    "required": ["tool"],
}
TOOL_LIST = "\n".join(f"- {n}: {d}" for n, (_f, d, _p) in TOOLS.items())


def _system_prompt(state: ChatState) -> str:
    machines = "; ".join(f"{m['machine_id']} = {m['machine_name']}" for m in ms.all_machines())
    cur = f"The conversation is currently about {state.machine_id}. " if state.machine_id else ""
    return (f"You route questions for the maintenance and quality copilot of {cfg.COMPANY_NAME}. Pick ONE tool that answers the "
            "user's message, and fill only the arguments it needs. Never answer the question yourself.\n"
            f"TOOLS:\n{TOOL_LIST}\n"
            "Greetings (hello, hi, good morning), thanks, 'who are you / what can you do', small talk and anything "
            "unrelated to the plant -> conversation.\n"
            "Rules: a described machine problem that needs investigating -> investigate_problem. Questions about "
            "procedures, manuals, SOPs, inspection, limits, safety -> ask_documents. Complaints -> quality_complaints. "
            "How a problem was fixed before / what actions were taken / did the fix work -> corrective_actions. "
            "Production numbers (how many produced or packed, output, OEE, downtime hours, reject counts or rates, "
            "comparing output) -> production_report. Questions comparing machines or about the whole plant (which "
            "machine..., all machines, needs attention, most breakdowns) -> plant_overview.\n"
            f"Machines: {machines}. {cur}Use machine ids. Return JSON.")


# ----------------------------------------------------------------------------- keyword fallback
COMPARE_ALL = re.compile(r"\b(which machines? (needs?|has|had|is|are|have|shows?)|all (the )?machines|every machine|"
                         r"each machine|plant status|"
                         r"needs? attention|most (breakdowns|incidents|failures|downtime|problems))\b", re.I)

KEYWORD_ROUTES = [
    (r"\b(generate|create|make|download|export)\b.*\breport\b|\breport\b.*\b(pdf|word|docx)\b", "generate_report"),
    (r"\binvestigat|\b(reasons?|why)\b.*\b(overheat|vibrat|seal|noise|leak|hot)|how (do|can|should) we fix",
     "investigate_problem"),
    (r"\bsame (issue|problem)|happened before|previous(ly)?\b.*\b(incident|issue|problem|cause)|"
     r"similar (machines|issues|problems)|causes? (identified|found)", "similar_incidents"),
    (r"\b(which machines? (needs?|has|had|is|are|shows?)|of all (the )?machines|plant status|needs? attention|"
     r"most (breakdowns|incidents|failures))\b", "plant_overview"),
    (r"how (many|much)\b.*\b(produc|pack|made|make|manufactur)|\boutput\b|\boee\b|throughput|\bproduced\b|"
     r"\bproduction\b|\bdowntime\b|reject rate|\byield\b", "production_report"),
    (r"\bsimilar\b", "similar_incidents"),
    (r"\b(overdue|due|schedule|upcoming|planned)\b", "maintenance_schedule"),
    (r"last (maint|service|pm|preventive)|when was .*(maint|serviced|pm)", "last_maintenance"),
    (r"\bparts?\b.*\breplac|\breplac\w*\b.*\bparts?\b", "parts_replaced"),
    (r"\b(sensor|reading|trend|vibration level|temperature trend)", "sensor_readings"),
    (r"\b(pattern|correlat|link|connect|recurr)", "cross_domain_patterns"),
    (r"\b(corrective|capa|preventive action)", "corrective_actions"),
    (r"\b(complaint|defect|quality)", "quality_complaints"),
    (r"\b(maintenance history|work orders?|maintenance records?)\b", "maintenance_history"),
    (r"\b(incident|breakdown|failure)s?\b", "incident_list"),
    (r"\b(list|which|all|show)\b.*\bmachines\b", "list_machines"),
    (r"\b(procedure|manual|sop|how (to|should|do)|what should|safety|inspect|check|limit|tolerance|frequency|lubricant)",
     "ask_documents"),
]


SMALL_TALK = re.compile(r"^\s*(hi|hello|hey|hii+|good (morning|afternoon|evening)|namaste|thanks?|thank you|ok(ay)?|"
                        r"bye|who are you|what can you do|help)\b", re.I)


def keyword_route(q: str, machine: str | None) -> str | None:
    ql = q.lower()
    for pattern, tool in KEYWORD_ROUTES:
        if re.search(pattern, ql):
            return tool
    if machine and len(sym.extract(q)) >= 1:
        return "investigate_problem"
    if machine:
        return "machine_overview"
    return None


# ----------------------------------------------------------------------------- argument sanitising
def _sanitise(tool: str, args: dict, question: str, mentioned: list[str], state: ChatState) -> dict | str:
    params = TOOLS[tool][2]
    clean = {k: v for k, v in (args or {}).items() if k in params and v not in (None, "")}
    if "machine" in params:
        ids = {m["machine_id"] for m in ms.all_machines()}
        m = None
        if mentioned:
            m = mentioned[0]                                   # the user's own words win
        elif str(clean.get("machine", "")).upper() in ids:
            m = str(clean["machine"]).upper()
        elif clean.get("machine"):
            r = ms.resolve_machine_ids(str(clean["machine"]))
            m = r[0] if r else None
        if not m and state.machine_id and tool in REQUIRES_MACHINE | {"investigate_problem"}:
            m = state.machine_id                               # follow-up: "and its sensor readings?"
        if not mentioned and tool not in REQUIRES_MACHINE and PLANT_WIDE.search(question):
            m = None                                           # "anything overdue in the plant?"
        clean.pop("machine", None)
        if m:
            clean["machine"] = m
        elif tool in REQUIRES_MACHINE:
            return "Which machine do you mean? " + ", ".join(f"{x['machine_name']} ({x['machine_id']})"
                                                             for x in ms.all_machines())
    for k in _TEXT_ARGS & set(params):
        clean[k] = question                                    # original wording, not a paraphrase
    if "problem" in params and state.last_problem and not sym.extract(question):
        clean["problem"] = f"{state.last_problem} {question}"  # follow-up: "has this happened before?"
    for k in _INT_ARGS & set(clean):
        try:
            clean[k] = int(clean[k])
        except (TypeError, ValueError):
            clean.pop(k)
    if "only_overdue" in clean:
        clean["only_overdue"] = str(clean["only_overdue"]).lower() in ("true", "1", "yes")
    if tool == "maintenance_schedule" and re.search(r"overdue", question, re.I):
        clean["only_overdue"] = True
    if tool == "incident_list":
        clean.pop("status", None)
        if re.search(r"\b(open|unresolved|ongoing|pending)\b", question, re.I):
            clean["status"] = "open"
    if tool == "record_details":
        found = _RECORD.search(question) or _RECORD.search(str(args.get("record_id", "")))
        if not found:
            return "Which record? Give an id such as INC-062, QC-021 or MR-00123."
        clean["record_id"] = found.group(0).upper()
    return clean


# ----------------------------------------------------------------------------- main entry
def answer(question: str, state: ChatState, use_llm: bool = True) -> Answer:
    ans = Answer(question)
    q = question.strip()
    mentioned = ms.resolve_machine_ids(q)
    missing = unknown_machine(q, mentioned)
    if missing:
        ans.route = "unknown machine"
        ans.steps.append(Step("none", {}, ToolResult(
            f"There is no machine **{missing}** at {cfg.COMPANY_NAME}, so I have no records for it. The machines are: "
            + ", ".join(f"{m['machine_name']} ({m['machine_id']})" for m in ms.all_machines()) + ".",
            kind=Source.MISSING), 0.0))
        return ans
    if mentioned:
        state.machine_id = mentioned[0]

    t0 = time.time()
    calls: list[dict] = []
    if _RECORD.search(q) and not re.search(r"\b(similar|investigat)", q, re.I):
        calls, ans.route = [{"name": "record_details", "arguments": {}}], "record id in question"
    elif re.search(KEYWORD_ROUTES[0][0], q.lower()):
        calls, ans.route = [{"name": "generate_report", "arguments": {}}], "report request"
    elif use_llm:
        try:
            out = llm.chat_json([{"role": "system", "content": _system_prompt(state)}, {"role": "user", "content": q}],
                                schema=ROUTER_SCHEMA, temperature=0.0, max_tokens=80)
            tool = out.get("tool")
            if tool == "none":
                tool = "conversation"
            if tool == "conversation" and (mentioned or keyword_route(q, None)):
                tool = keyword_route(q, mentioned[0] if mentioned else None) or tool   # plant question, not small talk
            if tool in TOOLS:
                calls, ans.route = [{"name": tool, "arguments": {k: v for k, v in out.items() if k != "tool"}}],                     "LLM tool selection"
        except llm.OllamaError:
            calls = []
    if not calls:
        tool = keyword_route(q, mentioned[0] if mentioned else None)
        if not tool and (SMALL_TALK.search(q) or use_llm):   # nothing plant-related matched -> natural reply
            tool = "conversation"
        if tool:
            calls, ans.route = [{"name": tool, "arguments": {}}], "keyword fallback"
    ans.route_seconds = round(time.time() - t0, 1)

    if not calls:
        ans.route = ans.route or "out of scope"
        ans.steps.append(Step("none", {}, ToolResult(OUT_OF_SCOPE, kind=Source.MISSING), 0.0))
        return ans

    # tool corrections for questions the small model often misroutes
    for c in calls:
        if c["name"] == "similar_incidents" and re.search(r"\bcomplaint", q, re.I):
            c["name"] = "quality_complaints"
        if c["name"] in ("incident_list", "sensor_readings", "maintenance_schedule", "machine_overview") and \
                not mentioned and COMPARE_ALL.search(q):
            c["name"], ans.route = "plant_overview", ans.route + " → plant-wide"

    for c in calls:
        args = _sanitise(c["name"], c["arguments"], q, mentioned, state)
        if isinstance(args, str):                              # clarification needed
            ans.steps.append(Step(c["name"], {}, ToolResult(args, kind=Source.MISSING), 0.0))
            continue
        t = time.time()
        try:
            res = TOOLS[c["name"]][0](state, **args)
        except Exception as e:  # noqa: BLE001 - never crash the chat; report honestly
            res = ToolResult(f"Sorry, that lookup failed ({type(e).__name__}: {str(e)[:120]}).", kind=Source.MISSING)
        if args.get("machine"):
            state.machine_id = args["machine"]
        if c["name"] in ("investigate_problem", "similar_incidents") and sym.extract(q):
            state.last_problem = q                             # remembered for follow-up questions
        ans.steps.append(Step(c["name"], args, res, round(time.time() - t, 1)))
    return ans


def unknown_machine(q: str, mentioned: list[str]) -> str | None:
    """A machine id or numbered machine name that does not exist -> say so (never fall back to another machine)."""
    machines = ms.all_machines()
    prefixes = sorted({m["machine_id"].split("-")[0] for m in machines})
    for mt in re.finditer(rf"\b({'|'.join(prefixes)})[- ]?(\d{{1,4}})\b", q, re.I):
        cand = f"{mt[1].upper()}-{mt[2]}"
        if not any(m["machine_id"] == cand for m in machines):
            return cand
    if not mentioned:
        mt = re.search(r"\b((?:sachet|blister|packing|packaging|cartoning|capsule|filling)\s+(?:packing\s+)?"
                       r"(?:machine|filler)|tablet press|compressor)\s+(?:no\.?\s*)?(\d{1,2})\b", q, re.I)
        if mt:
            return f"{mt[1]} {mt[2]}"
    return None
