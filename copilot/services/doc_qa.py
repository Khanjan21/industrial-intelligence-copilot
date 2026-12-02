"""Maintenance Manual & SOP Intelligence (module D) - grounded Q&A with verified citations.

Pipeline: retrieve -> relevance gate -> LLM (JSON, cite [S#]) -> citation & number verification
-> answer or an honest "not found". The model never sees anything but the retrieved sections.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .. import db, llm
from ..evidence import Fact, Source
from ..retrieval.hybrid import Hit, get_index
from . import machine_service as ms

MIN_TOP_SIMILARITY = 0.50   # only catches clearly unrelated questions; the LLM "answerable" check does the rest
K_SOURCES = 6
NOT_FOUND = ("The available manuals, SOPs and work instructions do not contain information that answers this "
             "question. No procedure has been generated. Consult the equipment OEM or the responsible engineer.")
SAFETY_NOTE = ("Maintenance must be performed by qualified personnel following the approved, current version of "
               "the referenced procedures (including LOTO per SOP-MNT-006).")
OPERATION_NOTE = ("Operate the machine only if you are trained and authorised for it, following the approved, current "
                  "version of the referenced procedures and the line's batch documentation.")
_OPERATE = re.compile(r"\b(operat\w*|run(ning)?|start(ing|-?up)?|shut ?down|switch (on|off)|use|changeover|set ?up)\b", re.I)
_MAINTAIN = re.compile(r"\b(maint\w*|repair\w*|inspect\w*|replac\w*|lubricat\w*|calibrat\w*|clean\w*|bearing|fix\w*|"
                       r"troubleshoot\w*|loto|lockout)\b", re.I)


def safety_note(question: str) -> str:
    """Pick the closing note that fits the question: operating vs maintenance work."""
    return OPERATION_NOTE if _OPERATE.search(question) and not _MAINTAIN.search(question) else SAFETY_NOTE

SYSTEM = """You are a maintenance documentation assistant in a regulated pharmaceutical plant.
Answer ONLY from the numbered SOURCES. Rules:
- Every sentence or bullet must end with its citation(s) like [S1] or [S2][S4].
- Copy numbers, limits, temperatures, intervals and part numbers exactly as written in the sources.
- Do not add steps, causes, values or advice that are not in the sources. No general knowledge.
- If the sources answer only part of the question, answer that part and set "answerable" to true.
- If the sources describe a related but different procedure (e.g. inspection instead of replacement), say so in the first bullet.
- If a procedure is split across several sources (e.g. start-up and shutdown), include every part, each under a short
  heading line such as "**Start-up:**" (headings need no citation).
- If the sources do not answer the question at all, set "answerable" to false and leave "answer" empty.
- Write in plain, simple English that a new operator understands: short sentences, everyday words, one action
  per bullet. Do not use jargon that is not in the sources.
- Be concise: short bullet points, at most 12 bullets.
Return JSON: {"answerable": true|false, "answer": "<markdown bullets with citations>"}"""

SCHEMA = {"type": "object", "properties": {"answerable": {"type": "boolean"}, "answer": {"type": "string"}},
          "required": ["answerable", "answer"]}

HISTORY_INTENT = re.compile(r"\b(when was|last (time|done|performed|maintained|maintenance|calibrat|lubricat|replac)|"
                            r"(is|are) .*overdue|next due|history)\b", re.I)
_CIT = re.compile(r"\[S(\d+)\]")
_NUM = re.compile(r"(?<![A-Za-z\-\d.])\d+(?:\.\d+)?")
_ID = re.compile(r"\b[A-Z][A-Z0-9]*(?:[-/][A-Z0-9.]+)+\b")  # SOP-MNT-006, BRG-6205-2RS, VFFS-200


@dataclass
class Source_:
    sid: str
    hit: Hit

    @property
    def label(self) -> str:
        m = self.hit.meta
        return f"{m['doc_id']} {m['section'].split(' > ')[-1]} ({m['pages']})"


@dataclass
class QAResult:
    question: str
    answer: str | None
    found: bool
    sources: list[Source_] = field(default_factory=list)          # sources actually cited
    reviewed: list[Source_] = field(default_factory=list)         # everything retrieved
    removed: list[str] = field(default_factory=list)              # unsupported lines dropped by the checker
    record_facts: list[Fact] = field(default_factory=list)        # answers from maintenance records
    machine_id: str | None = None
    note: str | None = None


def _doc_filter(type_code: str | None):
    def where(meta: dict) -> bool:
        if meta["boilerplate"]:
            return False
        if not type_code or meta["doc_type"] == "Standard Operating Procedure":
            return True
        return type_code in meta["machine_types"] or "ALL" in meta["machine_types"]
    return where


def retrieve(question: str, machine_id: str | None, k: int = K_SOURCES) -> list[Hit]:
    m = ms.get_machine(machine_id) if machine_id else None
    q = question
    for mid in ms.resolve_machine_ids(question):          # the machine is a filter, not search words
        mm = ms.get_machine(mid)
        q = re.sub(re.escape(mid).replace(r"\-", "[- ]?"), " ", q, flags=re.I)
        q = re.sub(re.escape(mm["machine_name"]), " ", q, flags=re.I)
    q = re.sub(r"\s+", " ", q).strip() or question
    idx = get_index("docs")
    hits = search_sections(q, m["type_code"] if m else None, k)
    operating = bool(_OPERATE.search(question)) and not _MAINTAIN.search(question)
    return _with_siblings(idx, hits, k, max_siblings=5 if operating else 1)


USE_RERANKER = True
CANDIDATES = 15


def dedupe_manual_sections(hits: list[Hit]) -> list[Hit]:
    """Several machine manuals share identical generic sections ('2. Safety Instructions', '8. Condition
    Monitoring Limits'). Without a machine filter they would fill every top slot, so keep one copy."""
    seen, out = set(), []
    for h in hits:
        if h.meta["doc_type"] == "Equipment Manual":
            if h.meta["section"] in seen:
                continue
            seen.add(h.meta["section"])
        out.append(h)
    return out


def search_sections(q: str, type_code: str | None, k: int) -> list[Hit]:
    """Hybrid search -> de-duplicate -> cross-encoder reranking (if the model is available)."""
    from ..retrieval import rerank
    cands = get_index("docs").search(q, k=CANDIDATES if USE_RERANKER else k, where=_doc_filter(type_code))
    if not type_code:
        cands = dedupe_manual_sections(cands)
    if USE_RERANKER:
        return rerank.rerank(q, cands, k)
    return cands[:k]


def _with_siblings(idx, hits: list[Hit], k: int, max_siblings: int = 1) -> list[Hit]:
    """If the best match is a subsection (e.g. '5. Operation > 5.1 Start-up'), add sibling subsections from the
    same document (5.2, 5.3 ...) so procedures are not cut in half. Operating questions get the whole section."""
    if not hits or " > " not in hits[0].meta["section"]:
        return hits
    top = hits[0].meta
    parent = top["section"].split(" > ")[0]
    have = {h.id for h in hits}
    siblings = [r for r in idx.records if r["meta"]["doc_id"] == top["doc_id"] and r["id"] not in have
                and r["meta"]["section"].startswith(parent + " > ")]
    extra = [Hit(r["id"], r["text"], r["meta"], hits[0].score, hits[0].similarity, 0.0) for r in siblings[:max_siblings]]
    return (hits[:1] + extra + hits[1:])[:max(k, 1 + len(extra))]


def _in_text(num: str, text: str) -> bool:
    """Whole-number match: '5' must not match inside '4.5' or '150'."""
    return re.search(rf"(?<![\d.]){re.escape(num)}(?!\d|\.\d)", text) is not None


def _verify(answer: str, sources: dict[str, Source_]) -> tuple[str, list[str], set[str]]:
    """Keep only lines with valid citations whose numbers appear in the cited source text."""
    kept, removed, used = [], [], set()
    for line in answer.splitlines():
        s = line.strip()
        if not s:
            continue
        cites = {f"S{n}" for n in _CIT.findall(s)}
        valid = {c for c in cites if c in sources}
        body = _CIT.sub("", s)
        if not valid:
            plain = body.strip(" -*#_")
            if len(plain.rstrip(":")) < 70 and plain.endswith(":") and not _NUM.search(plain):  # short heading line
                kept.append(s)
            else:
                removed.append(body.strip() + "  (no valid citation)")
            continue
        src_text = " ".join(sources[c].hit.text + " " + sources[c].hit.meta["section"] + " " + sources[c].hit.meta["doc_id"]
                            for c in valid)
        content = _ID.sub(" ", re.sub(r"^\s*(?:[-*]|\d+[.)])\s*", "", body))  # drop list markers and document/part ids
        bad = [n for n in _NUM.findall(content) if not _in_text(n, src_text)]
        if bad:
            removed.append(body.strip() + f"  (value(s) {', '.join(bad)} not found in cited source)")
            continue
        for c in cites - valid:
            s = s.replace(f"[{c}]", "")
        kept.append(s)
        used |= valid
    return "\n".join(kept), removed, used


def history_facts(question: str, machine_id: str | None) -> list[Fact]:
    if not machine_id or not HISTORY_INTENT.search(question):
        return []
    facts = []
    last = ms.last_maintenance(machine_id)
    if last:
        facts.append(Fact("Last maintenance", f"{last['date']} ({last['days_ago']} days ago) - {last['maintenance_type']}",
                          Source.RECORD, [last["mr_id"]]))
    q = question.lower()
    words = [w for w in re.findall(r"[a-z]{5,}", q) if w not in {"which", "where", "maintenance", "performed", "recommended"}]
    for s in ms.schedule(machine_id):
        if any(w[:6] in s["task"].lower() for w in words) or "overdue" in q:
            if "overdue" in q and s["status"] != "Overdue" and not any(w[:6] in s["task"].lower() for w in words):
                continue
            facts.append(Fact(s["task"], f"every {s['frequency_days']} days · last done {s['last_done_date'] or 'no record'} · "
                                         f"next due {s['next_due_date'] or '-'} · {s['status']}",
                              Source.RECORD, [s["schedule_id"], s["procedure_doc_id"]]))
    if not facts:
        facts.append(Fact("Maintenance records", "No matching maintenance record found for this question.", Source.MISSING))
    return facts


def ask(question: str, machine_id: str | None = None) -> QAResult:
    if not machine_id:
        ids = ms.resolve_machine_ids(question)
        machine_id = ids[0] if ids else None
    res = QAResult(question=question, answer=None, found=False, machine_id=machine_id)
    res.record_facts = history_facts(question, machine_id)
    hits = retrieve(question, machine_id)
    res.reviewed = [Source_(f"S{i}", h) for i, h in enumerate(hits, 1)]
    degraded = getattr(get_index("docs"), "degraded", False)
    if not hits or (not degraded and max(h.similarity for h in hits) < MIN_TOP_SIMILARITY):
        res.note = "Relevance gate: no retrieved section is close enough to the question; the LLM was not called."
        return res
    sources = {s.sid: s for s in res.reviewed}
    ctx = "\n\n".join(f"[{s.sid}] {s.hit.meta['doc_id']} - {s.hit.meta['title']} | Section: {s.hit.meta['section']} "
                      f"| {s.hit.meta['pages']}\n{s.hit.text}" for s in res.reviewed)
    machine_line = ""
    if machine_id:
        m = ms.get_machine(machine_id)
        machine_line = f"The question is about machine {machine_id} ({m['machine_type']}, model {m['model']}).\n"
    if res.record_facts:
        machine_line += ("Dates and maintenance history are answered separately from maintenance records - "
                         "answer only what the documents specify (procedures, limits, frequencies, tolerances).\n")
    try:
        out = llm.chat_json([{"role": "system", "content": SYSTEM},
                             {"role": "user", "content": f"SOURCES:\n{ctx}\n\n{machine_line}QUESTION: {question}"}],
                            schema=SCHEMA, temperature=0.0, max_tokens=1000)
    except llm.OllamaError as e:  # fail safe: no answer rather than an unverified one
        res.note = f"The local LLM did not return a usable answer ({str(e)[:80]}). Please retry."
        return res
    if not out.get("answerable") or not out.get("answer", "").strip():
        res.note = "The model reported that the retrieved sections do not answer the question."
        return res
    text, removed, used = _verify(out["answer"], sources)
    res.removed = removed
    if not used:
        res.note = "No statement in the generated answer could be verified against the sources, so it was discarded."
        return res
    res.answer, res.found = text, True
    res.sources = [s for s in res.reviewed if s.sid in used]
    return res
