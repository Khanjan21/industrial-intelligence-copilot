"""Medicines Inquiry chatbot - a separate assistant over its own database (data/medicines.db).

Ready-made tools answer the common questions (catalogue, production vs target, batches). Anything
else is answered by a read-only SQL query that the local LLM writes; the database enforces read-only
access, and the SQL is always shown to the user. The LLM never states numbers itself.
"""
from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import date, timedelta

import pandas as pd

from . import config as cfg
from . import llm
from .services import production as P

MED_DB = cfg.DATA_DIR / "medicines.db"
_CON: sqlite3.Connection | None = None


def con() -> sqlite3.Connection:
    global _CON
    if _CON is None:
        _CON = sqlite3.connect(f"file:{MED_DB}?mode=ro", uri=True, check_same_thread=False)
        _CON.row_factory = sqlite3.Row
    return _CON


def rows(sql: str, params=()) -> list[dict]:
    return [dict(r) for r in con().execute(sql, params).fetchall()]


def today() -> date:
    return date.fromisoformat(con().execute("SELECT value FROM meta WHERE key='reference_date'").fetchone()[0])


@dataclass
class MedResult:
    text: str
    tables: list[tuple[str, pd.DataFrame]] = field(default_factory=list)
    plot: dict | None = None
    sql: str | None = None
    note: str | None = None
    tool: str = ""
    route: str = ""
    seconds: float = 0.0


# ----------------------------------------------------------------------------- understanding the question
ALIASES = {"ors": ["PRD-ORS-21", "PRD-ORS-4"], "oral rehydration": ["PRD-ORS-21", "PRD-ORS-4"],
           "hydra": ["PRD-ORS-21", "PRD-ORS-4"], "kids": ["PRD-ORS-4"], "paediatric": ["PRD-ORS-4"],
           "pediatric": ["PRD-ORS-4"], "paracetamol": ["PRD-PAR-SP", "PRD-PAR-500"], "paracool": ["PRD-PAR-SP", "PRD-PAR-500"],
           "granules": ["PRD-PAR-SP"], "energize": ["PRD-ELC-SP"], "electrolyte": ["PRD-ELC-SP"],
           "vitamin c": ["PRD-VTC-SP"], "c-fizz": ["PRD-VTC-SP"], "ascorbic": ["PRD-VTC-SP"],
           "cetirizine": ["PRD-CET-10"], "cetrizen": ["PRD-CET-10"], "amlodipine": ["PRD-AML-5"],
           "amlopress": ["PRD-AML-5"], "amoxicillin": ["PRD-AMX-250"], "amoxyl": ["PRD-AMX-250"],
           "omeprazole": ["PRD-OMP-20"], "omegard": ["PRD-OMP-20"]}


def find_medicines(text: str) -> list[str]:
    t = text.lower()
    found: list[str] = []
    for key, ids in ALIASES.items():
        if re.search(rf"\b{re.escape(key)}\b", t):
            found += ids
    if re.search(r"\b500\b|tablet", t) and "PRD-PAR-500" in found and "PRD-PAR-SP" in found and "granule" not in t:
        found.remove("PRD-PAR-SP")
    if "kids" in t or "paediatric" in t or "pediatric" in t:
        found = [x for x in found if x != "PRD-ORS-21"]
    elif re.search(r"\b21\s*g\b", t):
        found = [x for x in found if x != "PRD-ORS-4"]
    return list(dict.fromkeys(found))


def names() -> dict[str, str]:
    return {r["medicine_id"]: f"{r['brand_name']} ({r['generic_name']} {r['strength']})"
            for r in rows("SELECT * FROM medicines")}


def _period(q: str):
    start, end, label = P.parse_period(q, today())
    return start, end, label


def data_from() -> date:
    """First day held in the Medicines Inquiry database (it keeps a rolling window, default 30 days)."""
    return date.fromisoformat(con().execute("SELECT value FROM meta WHERE key='data_from'").fetchone()[0])


def window_message(label: str) -> str:
    return (f"The Medicines Inquiry keeps only the **last 30 days** of data ({data_from():%d %b %Y} to "
            f"{today() - timedelta(days=1):%d %b %Y}), so there is nothing for {label}. "
            f"For older production, ask the 🏭 Plant Copilot, which keeps the full history.")


# ----------------------------------------------------------------------------- tools
def catalogue(q: str) -> MedResult:
    sql = "SELECT * FROM medicines WHERE 1=1"
    t = q.lower()
    if re.search(r"\b(rx|prescription)\b", t):
        sql += " AND prescription_type='Rx'"
    elif re.search(r"\b(otc|over the counter)\b", t):
        sql += " AND prescription_type='OTC'"
    if "tablet" in t:
        sql += " AND dosage_form LIKE '%Tablet%'"
    elif "capsule" in t:
        sql += " AND dosage_form LIKE '%capsule%'"
    elif "sachet" in t:
        sql += " AND pack_type='Sachet'"
    r = rows(sql + " ORDER BY therapeutic_category, brand_name")
    df = pd.DataFrame(r).rename(columns={"brand_name": "Brand", "generic_name": "Generic name", "strength": "Strength",
                                         "dosage_form": "Form", "pack_description": "Pack", "therapeutic_category": "Used for",
                                         "prescription_type": "Rx/OTC", "shelf_life_months": "Shelf life (months)",
                                         "packing_line": "Packing line"})
    cats = sorted({x["therapeutic_category"] for x in r})
    total = rows("SELECT COUNT(*) n FROM medicines")[0]["n"]
    if len(r) < total:
        kind = "need a prescription (Rx)" if "Rx'" in sql else "are sold over the counter (OTC)" if "OTC'" in sql \
            else "match your question"
        head = f"**{len(r)} of our {total} medicines** {kind}: " + ", ".join(x["brand_name"] for x in r) + "."
    else:
        head = f"{cfg.COMPANY_NAME} produces **{len(r)} medicines** in {len(cats)} categories: " + ", ".join(cats) + "."
    return MedResult(head,
                     [("Medicine catalogue", df[["Brand", "Generic name", "Strength", "Form", "Pack", "Used for", "Rx/OTC",
                                                 "Shelf life (months)", "Packing line"]])])


def medicine_details(q: str) -> MedResult:
    ids = find_medicines(q)
    if not ids:
        return catalogue(q)
    out = []
    for mid in ids:
        m = rows("SELECT * FROM medicines WHERE medicine_id=?", (mid,))[0]
        last = rows("SELECT MAX(prod_date) d FROM daily_production WHERE medicine_id=?", (mid,))[0]["d"]
        b = rows("SELECT COUNT(*) n, SUM(packs_released) rel FROM batches WHERE medicine_id=?", (mid,))[0]
        out.append(f"**{m['brand_name']}** - {m['generic_name']} {m['strength']}, {m['dosage_form'].lower()}, "
                   f"{m['pack_description']}. Used as: {m['therapeutic_category']} ({m['prescription_type']}). "
                   f"Storage: {m['storage']}. Shelf life {m['shelf_life_months']} months. Packed on {m['packing_line']}. "
                   f"Last produced on {last}; {b['n']:,} batches made, {int(b['rel'] or 0):,} packs released in total.")
    return MedResult("\n\n".join(out))


def production_vs_target(q: str) -> MedResult:
    start, end, label = _period(q)
    if start > today() - timedelta(days=1):
        return MedResult(f"Production for {label} is not complete yet. The latest complete day is yesterday "
                         f"({today() - timedelta(days=1):%a %d %b %Y}).")
    ids = find_medicines(q)
    t = q.lower()
    group = "day" if (re.search(r"\b(daily|each day|per day|by day|trend|day by day)\b", t) and start != end) else \
        "month" if re.search(r"\b(monthly|by month|per month|each month|month by month|month wise)\b", t) else \
        "category" if re.search(r"categor|therapeutic|type of medicine", t) else \
        "machine" if re.search(r"\b(machine|line)s?\b", t) and not ids else "medicine"
    where, params = ["prod_date BETWEEN ? AND ?"], [start.isoformat(), end.isoformat()]
    if ids:
        where.append(f"d.medicine_id IN ({','.join('?' * len(ids))})")
        params += ids
    gcol = {"day": "prod_date", "month": "substr(prod_date,1,7)", "machine": "packing_machine",
            "medicine": "d.medicine_id", "category": "m.therapeutic_category"}[group]
    r = rows(f"""SELECT {gcol} AS grp, SUM(target_packs) target, SUM(good_packs) good, SUM(rejected_packs) rejected,
                        SUM(produced_packs) produced, COUNT(DISTINCT prod_date) days
                 FROM daily_production d JOIN medicines m USING(medicine_id)
                 WHERE {' AND '.join(where)} GROUP BY grp ORDER BY grp""", params)
    nm = names()
    who = " of " + ", ".join(nm[i] for i in ids) if ids else ""
    if not r and start < data_from():
        return MedResult(window_message(label))
    if not r:
        return MedResult(f"No medicines were produced{who} for {label}" +
                         (" (the plant does not run on Sundays)." if start == end and start.weekday() == 6 else "."))
    df = pd.DataFrame(r)
    df["achievement_pct"] = (100 * df["good"] / df["target"]).round(1)
    df["shortfall"] = (df["target"] - df["good"]).clip(lower=0)
    df["reject_pct"] = (100 * df["rejected"] / df["produced"]).round(2)
    tot_t, tot_g = int(df["target"].sum()), int(df["good"].sum())
    partial = start < data_from()
    lines = [f"For **{label}**{who}: **{tot_g:,} good packs** against a target of **{tot_t:,}** "
             f"({100 * tot_g / tot_t:.1f}% of target)."]
    if group == "medicine":
        brands = [nm[g].split(" (")[0] for g in df["grp"]]
        lines.insert(0, f"**{len(df)} medicine{'s were' if len(df) != 1 else ' was'} produced:** " + ", ".join(brands) + ".")
        for _, x in df.sort_values("achievement_pct").iterrows():
            ok = x["good"] >= x["target"]
            lines.append(f"- {'✅' if ok else '❌'} **{nm[x['grp']]}**: {int(x['good']):,} of {int(x['target']):,} packs "
                         f"({x['achievement_pct']}%)" + ("" if ok else f" - short by {int(x['shortfall']):,}"))
        if re.search(r"\b(most|least|lowest|highest|worst|best|miss\w*|top)\b", t) and len(df) > 1:
            low = re.search(r"\b(miss|least|lowest|worst|below|short)", t)
            top = df.sort_values("achievement_pct", ascending=bool(low)).iloc[0]
            lines.append(f"➡️ **{nm[top['grp']]}** had the {'lowest' if low else 'highest'} target achievement "
                         f"({top['achievement_pct']}%).")
    elif group in ("machine", "category", "month"):
        for _, x in df.sort_values("good", ascending=False).iterrows() if group != "month" else df.iterrows():
            lines.append(f"- {x['grp']}: {int(x['good']):,} of {int(x['target']):,} packs ({x['achievement_pct']}%)")
    met = df[df["good"] >= df["target"]]
    if re.search(r"\b(meet|met|reach|achiev|hit)\w*", t) and group != "day":
        lines.append(f"Target met by {len(met)} of {len(df)} {'medicines' if group == 'medicine' else group + 's'}.")
    gname = {"day": "Date", "month": "Month", "machine": "Packing machine", "medicine": "Medicine",
             "category": "Category"}[group]
    if group == "category" and re.search(r"\b(which|most|highest|top)\b", t):
        top = df.sort_values("good", ascending=False).iloc[0]
        lines.append(f"➡️ **{top['grp']}** had the highest production ({int(top['good']):,} good packs).")
    table = df.assign(grp=df["grp"].map(lambda g: nm.get(g, g))).rename(columns={
        "grp": gname, "target": "Target packs", "good": "Good packs", "achievement_pct": "Achievement %",
        "shortfall": "Shortfall", "rejected": "Rejected packs", "reject_pct": "Reject %", "days": "Days"})
    plot = None
    if group in ("day", "month"):
        plot = dict(df=table, x=gname, y="Achievement %", kind="line", title="Target achievement %",
                    x_type="T" if group == "day" else "O")
    elif len(table) > 1:
        plot = dict(df=table, x=gname, y="Achievement %", kind="bar", title="Target achievement %", x_type="N")
    if partial:
        lines.append(f"\nℹ️ The Medicines Inquiry holds data from **{data_from():%d %b %Y}** only, so days before that "
                     f"are not included in these numbers.")
    return MedResult("\n".join(lines), [(f"Production vs target - {label}", table[[
        gname, "Target packs", "Good packs", "Achievement %", "Shortfall", "Rejected packs", "Reject %", "Days"]])],
        plot=plot, note="Packs = sachets or blister strips. Targets come from the daily production plan.")


def batch_lookup(q: str) -> MedResult:
    t = q.lower()
    ids = find_medicines(q)
    where, params, desc = [], [], []
    if ids:
        where.append(f"b.medicine_id IN ({','.join('?' * len(ids))})")
        params += ids
    if "reject" in t:
        where.append("qc_status='Rejected'")
        desc.append("rejected")
    elif re.search(r"review|pending|under qc|not released|on hold", t):
        where.append("qc_status='Under QC review'")
        desc.append("under QC review")
    elif "released" in t:
        where.append("qc_status='Released'")
        desc.append("released")
    m = re.search(r"expir\w*\s+(?:in|within|before|by)\s+(?:the\s+)?(?:next\s+)?(\d+)\s+(day|week|month|year)s?", t)
    expiry_q = bool(re.search(r"expir", t))
    until = None
    if m or re.search(r"expir\w*\s+soon|expiring soon", t):
        n, unit = (int(m[1]), m[2]) if m else (6, "month")
        until = today() + timedelta(days=n * {"day": 1, "week": 7, "month": 30, "year": 365}[unit])
        where.append("expiry_date BETWEEN ? AND ?")
        params += [today().isoformat(), until.isoformat()]
        desc.append(f"expiring by {until:%d %b %Y}")
    if expiry_q:
        order = "expiry_date, batch_no"
    else:
        if re.search(r"yesterday|today|last|this|between|from|\bin\b|on \d|\d{4}-\d{2}-\d{2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{4}|"
                     r"jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec", t):
            start, end, label = _period(q)
            if end < data_from():
                return MedResult(window_message(label))
            where.append("manufacturing_date BETWEEN ? AND ?")
            params += [start.isoformat(), end.isoformat()]
            desc.append(f"made {label}" + (f", data held from {data_from():%d %b}" if start < data_from() else ""))
        order = "manufacturing_date DESC, batch_no"
    sql = "SELECT b.*, m.brand_name FROM batches b JOIN medicines m USING(medicine_id)" + \
          (" WHERE " + " AND ".join(where) if where else "") + f" ORDER BY {order}"
    r = rows(sql, params)
    nm = names()
    scope = (", ".join(nm[i] for i in ids) + " - ") if ids else ""
    if not r:
        if until:
            span = rows("SELECT MIN(expiry_date) a, MAX(expiry_date) b, MIN(manufacturing_date) f FROM batches")[0]
            return MedResult(f"**No batches expire before {until:%d %b %Y}.** The batches in the Medicines Inquiry "
                             f"(made since {span['f']}) expire between **{span['a']}** and **{span['b']}**, because our "
                             f"medicines have a shelf life of 18 to 36 months. Ask *\"Which batches expire first?\"* "
                             f"to see the earliest ones.")
        return MedResult(f"No batches found ({scope}{', '.join(desc) or 'all'}).")
    df = pd.DataFrame(r)
    status = df["qc_status"].value_counts()
    text = [f"I found **{len(r):,} batch(es)** ({scope}{', '.join(desc) or 'all batches in the last 30 days'}). "
            f"Together they hold **{int(df['batch_size_packs'].sum()):,} packs**; "
            f"{int(df['packs_released'].sum()):,} packs are released and the average yield is {df['yield_pct'].mean():.2f}%.",
            "QC status: " + ", ".join(f"{n} {s.lower()}" for s, n in status.items()) + "."]
    if expiry_q:
        first, last = df.iloc[0], df.iloc[-1]
        text.append(f"The first to expire is batch **{first['batch_no']}** ({first['brand_name']}) on "
                    f"**{first['expiry_date']}**; the last expires on {last['expiry_date']}.")
    rej = df[df["qc_status"] == "Rejected"]
    if len(rej) and "reject" in t:
        text.append("Rejected: " + ", ".join(f"{x['batch_no']} ({x['brand_name']}, made {x['manufacturing_date']}, "
                                            f"yield {x['yield_pct']}%)" for _, x in rej.head(5).iterrows()) + ".")
    per = df.groupby("brand_name").agg(batches=("batch_no", "count"), packs_made=("batch_size_packs", "sum"),
                                       packs_released=("packs_released", "sum"), avg_yield=("yield_pct", "mean"))
    per = per.sort_values("batches", ascending=False).reset_index()
    per["avg_yield"] = per["avg_yield"].round(2)
    if len(per) > 1:
        text.append("By medicine:\n" + "\n".join(f"- **{x['brand_name']}**: {x['batches']} batch(es), "
                                                 f"{x['packs_made']:,} packs" for _, x in per.iterrows()))
    text = "\n\n".join(text)
    tables = [("Batches per medicine", per.rename(columns={
        "brand_name": "Medicine", "batches": "Batches", "packs_made": "Packs made", "packs_released": "Packs released",
        "avg_yield": "Avg yield %"}))] if len(per) > 1 else []
    shown = df.head(200).rename(columns={"batch_no": "Batch", "brand_name": "Medicine", "packing_machine": "Machine",
                                         "manufacturing_date": "Mfg date", "expiry_date": "Expiry", "batch_size_packs": "Packs made",
                                         "packs_rejected": "Packs rejected", "packs_released": "Packs released",
                                         "yield_pct": "Yield %", "qc_status": "QC status", "release_date": "Released on"})
    return MedResult(text, tables + [(f"Batches{' (first 200)' if len(df) > 200 else ''}", shown[[
        "Batch", "Medicine", "Mfg date", "Expiry", "Packs made", "Packs rejected", "Packs released", "Yield %",
        "QC status", "Released on", "Machine"]])])


# ----------------------------------------------------------------------------- free-form questions -> read-only SQL
SCHEMA_TEXT = """Tables (SQLite):
medicines(medicine_id, brand_name, generic_name, strength, dosage_form, pack_type, pack_description, therapeutic_category,
          prescription_type ['Rx'|'OTC'], storage, shelf_life_months, packing_line)
daily_production(prod_date 'YYYY-MM-DD', medicine_id, packing_machine, target_packs, produced_packs, rejected_packs,
                 good_packs, achievement_pct, downtime_hours)   -- one row per medicine per machine per day
monthly_plan(month 'YYYY-MM', medicine_id, target_packs, actual_good_packs, achievement_pct)
batches(batch_no, medicine_id, packing_machine, manufacturing_date, expiry_date, batch_size_packs, packs_rejected,
        packs_released, yield_pct, qc_status ['Released'|'Rejected'|'Under QC review'], release_date)
Join to medicines on medicine_id to show brand_name. Packs = sachets or blister strips."""

SQL_SYSTEM = """You write ONE read-only SQLite SELECT query that answers the user's question about medicine production.
{schema}
Rules: SELECT only (WITH allowed). Use explicit dates: today is {today}, yesterday is {yest}. Never use date('now').
Always use these table aliases and refer to every column through them: medicines m, daily_production d,
monthly_plan p, batches b (e.g. d.good_packs, m.brand_name). Never write full table names before columns.
Use SUM for totals and "how many"; good output is d.good_packs, total output d.produced_packs.
If the question says "per X", "by X", "each X" or "which X", GROUP BY X (e.g. per medicine -> GROUP BY brand_name).
For "highest/most/top" use ORDER BY ... DESC; for "lowest/least" ORDER BY ... ASC. Round averages and percentages
with ROUND(x, 2). Return readable column names with AS. LIMIT 200.
Example: "average yield per medicine in 2026" ->
SELECT m.brand_name AS medicine, ROUND(AVG(b.yield_pct), 2) AS avg_yield_pct FROM batches b JOIN medicines m
USING(medicine_id) WHERE b.manufacturing_date BETWEEN '2026-01-01' AND '2026-12-31' GROUP BY m.brand_name
ORDER BY avg_yield_pct DESC
Return JSON: {{"sql": "<query>"}}"""

_FORBIDDEN = re.compile(r"\b(insert|update|delete|drop|alter|attach|detach|pragma|create|replace|vacuum|reindex)\b", re.I)


def _authorizer(action, *args):
    allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION}
    return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY


def run_readonly(sql: str) -> pd.DataFrame:
    s = sql.strip().rstrip(";")
    if ";" in s or not re.match(r"^\s*(select|with)\b", s, re.I) or _FORBIDDEN.search(s):
        raise ValueError("Only a single read-only SELECT query is allowed.")
    c = sqlite3.connect(f"file:{MED_DB}?mode=ro", uri=True)
    c.set_authorizer(_authorizer)
    start = time.time()
    c.set_progress_handler(lambda: 1 if time.time() - start > 5 else 0, 10000)   # 5 s time limit
    try:
        cur = c.execute(f"SELECT * FROM ({s}) LIMIT 200")
        return pd.DataFrame(cur.fetchall(), columns=[d[0] for d in cur.description])
    finally:
        c.close()


def custom_query(q: str) -> MedResult:
    yest = today() - timedelta(days=1)
    msgs = [{"role": "system", "content": SQL_SYSTEM.format(schema=SCHEMA_TEXT, today=today(), yest=yest)},
            {"role": "user", "content": q}]
    sql, err = None, None
    for _attempt in range(2):
        try:
            sql = llm.chat_json(msgs, schema={"type": "object", "properties": {"sql": {"type": "string"}},
                                              "required": ["sql"]}, temperature=0.0, max_tokens=400)["sql"]
            df = run_readonly(sql)
            break
        except (sqlite3.Error, ValueError, llm.OllamaError, KeyError) as e:
            err = str(e)
            msgs += [{"role": "assistant", "content": f'{{"sql": "{sql}"}}'},
                     {"role": "user", "content": f"That query failed: {err}. Write a corrected query."}]
            df = None
    if df is None:
        return MedResult(f"Sorry, I could not build a working query for that question ({err}). Try rephrasing, or ask "
                         "about production vs target, batches or the medicine catalogue.", sql=sql)
    if df.empty:
        return MedResult("The query ran but returned **no rows** - there is no matching data.", sql=sql)
    for c in df.select_dtypes("float").columns:
        df[c] = df[c].round(2)
    label = lambda c: str(c).replace("_", " ")                                       # noqa: E731
    if df.shape == (1, 1):
        v = df.iat[0, 0]
        text = f"**{label(df.columns[0])}: {v:,}**" if isinstance(v, (int, float)) else f"**{label(df.columns[0])}: {v}**"
    else:
        def fmt(v):
            return f"{v:,}" if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v)
        text = f"I ran the query and found **{len(df)} result{'s' if len(df) != 1 else ''}**" + \
               (" (showing the first 200)" if len(df) == 200 else "") + ":\n\n"
        shown = df.head(12)
        if len(df.columns) == 2:            # label + value -> "- label: value"
            text += "\n".join(f"- **{fmt(r.iloc[0])}**: {fmt(r.iloc[1])} {label(df.columns[1])}" for _, r in shown.iterrows())
        else:
            text += "\n".join("- " + ", ".join(f"{label(c)} {fmt(r[c])}" for c in df.columns) for _, r in shown.iterrows())
        if len(df) > 12:
            text += f"\n- ... and {len(df) - 12} more (see the table)"
        if re.search(r"\b(which|highest|most|top|best|lowest|least|worst)\b", q, re.I):
            text += f"\n\n➡️ Answer: **{fmt(df.iat[0, 0])}**" + \
                    (f" ({label(df.columns[1])}: {fmt(df.iat[0, 1])})" if len(df.columns) > 1 else "")
    return MedResult(text, [("Query result", df)], sql=sql,
                     note="Custom question: the local AI wrote the SQL query shown below; the numbers come from the "
                          "database (read-only). Please check that the query matches what you meant.")


# ----------------------------------------------------------------------------- routing
TOOLS = {
    "catalogue": (catalogue, "List of medicines we produce (types, forms, categories, Rx/OTC, shelf life)."),
    "medicine_details": (medicine_details, "Details about one specific medicine."),
    "production_vs_target": (production_vs_target, "Production totals and targets: how many packs were produced for "
                             "any period (yesterday, last week, a month, a year, dates), per medicine / category / day / "
                             "month / machine, compared with the target; which medicine or category met, missed or led."),
    "batch_lookup": (batch_lookup, "Only questions that mention batches, expiry or QC: batch lists, rejected, under QC "
                     "review, released, expiring soon or first. (Which medicines were produced -> production_vs_target.)"),
    "custom_query": (custom_query, "Only for unusual questions the other tools cannot answer, e.g. batch yields, "
                     "averages of batch sizes, shelf life statistics, comparisons between years."),
}
OUT_OF_SCOPE = (f"This section answers questions about the medicines {cfg.COMPANY_NAME} produces: the catalogue, "
                "production against target, and batches. For machines, maintenance and procedures, use the Plant Copilot.")
SMALL_TALK = re.compile(r"^\s*(hi|hello|hey|hii+|good (morning|afternoon|evening)|namaste|thanks?|thank you|ok(ay)?|"
                        r"bye|who are you|what can you do|help)\b", re.I)
CONVERSE_SYSTEM = f"""You are the friendly Medicines Inquiry assistant of {cfg.COMPANY_NAME}.
Reply in 1 to 3 short, warm sentences in plain English.
You can help with: which medicines we produce, how many packs were made and whether the target was met, batches,
expiry dates and QC status (data for the last 30 days).
- If the user greets you, thanks you or asks what you can do: answer naturally and suggest one or two questions.
- If the message is unrelated to our medicines and production: politely say you can only help with that.
- NEVER state facts, numbers, dates or medicine data yourself - those only come from the database."""


def converse(q: str) -> MedResult:
    """Natural, fact-free reply; replaced by a standard reply if it contains any digit."""
    fallback = (f"Hello! I can tell you which medicines {cfg.COMPANY_NAME} produces, how many packs were made against "
                "the target, and about batches, expiry and QC status. What would you like to know?")
    try:   # JSON mode keeps the reply clean (no "thinking out loud")
        reply = llm.chat_json([{"role": "system", "content": CONVERSE_SYSTEM}, {"role": "user", "content": q}],
                              schema={"type": "object", "properties": {"reply": {"type": "string"}}, "required": ["reply"]},
                              temperature=0.4, max_tokens=150).get("reply", "").strip()
    except (llm.OllamaError, ValueError):
        reply = ""
    echo = reply.lower().strip(" .!?") == q.lower().strip(" .!?")
    meta = re.search(r"\b(the user|the instructions|guidelines|I need to|I should)\b", reply, re.I)
    if not reply or echo or meta or len(reply) < 25 or re.search(r"\d", reply) or len(reply) > 600:
        reply = fallback if SMALL_TALK.search(q) else (
            f"Sorry, I can only help with the medicines {cfg.COMPANY_NAME} produces: the catalogue, packs produced "
            "against target, and batches. Try: \"Did we meet yesterday's target?\"")
    return MedResult(reply)


KEYWORDS = [(r"\b(yield|average|avg|mean|shelf life)\b", "custom_query"),
            (r"\bexpir|batch|rejected batch|qc status|released", "batch_lookup"),
            (r"\btarget|produc|how many|how much|packs|output|made|manufactur|achiev", "production_vs_target"),
            (r"\b(what|which|list|all|types?|kinds?)\b.*\bmedicines?\b|\bcatalog|portfolio|range", "catalogue")]


def answer(q: str, use_llm: bool = True) -> MedResult:
    t0 = time.time()
    tool, route = None, ""
    if use_llm:
        try:
            desc = "\n".join(f"- {n}: {d}" for n, (_f, d) in TOOLS.items())
            out = llm.chat_json([{"role": "system", "content":
                                  f"You route questions about medicine production at {cfg.COMPANY_NAME}. Pick ONE tool.\n"
                                  f"TOOLS:\n{desc}\n- none: unrelated to medicines, production or batches.\nReturn JSON."},
                                 {"role": "user", "content": q}],
                                schema={"type": "object", "properties": {"tool": {"type": "string",
                                                                                 "enum": list(TOOLS) + ["none"]}},
                                        "required": ["tool"]}, temperature=0.0, max_tokens=40)
            tool, route = out.get("tool"), "LLM tool selection"
        except llm.OllamaError:
            tool = None
    domain = re.search(r"\b(medicin\w*|packs?|produc\w*|target|batch\w*|yield|expir\w*|categor\w*|tablets?|capsules?|"
                       r"sachets?|output|made|manufactur\w*|qc)\b", q, re.I) or find_medicines(q)
    if tool not in TOOLS and not (tool == "none" and not domain):      # "none" is accepted only for off-topic text
        tool = next((name for pat, name in KEYWORDS if re.search(pat, q, re.I)), None)
        route = "keyword fallback"
        if tool is None and find_medicines(q):
            tool = "medicine_details"
    production_words = re.search(r"\b(produc\w*|packs?|target|output|made)\b", q, re.I)
    sql_only_words = re.search(r"\b(yield|batch\w*|shelf|expir\w*|average|avg|mean|year over year)\b", q, re.I)
    if tool == "custom_query" and production_words and not sql_only_words:
        tool, route = "production_vs_target", route + " → production guard"      # totals are never left to AI SQL
    if tool == "batch_lookup" and not re.search(r"\b(batch\w*|expir\w*|qc|reject\w*|releas\w*|yield)\b", q, re.I):
        tool, route = "production_vs_target", route + " → production guard"      # "which medicines did we produce on ..."
    if tool == "custom_query" and not use_llm:
        tool = None
    if tool in (None, "none"):
        if tool == "none" or SMALL_TALK.search(q):          # greeting / thanks / off-topic -> natural, fact-free reply
            res = converse(q) if use_llm else MedResult(OUT_OF_SCOPE)
            res.tool, res.route, res.seconds = "none", route or "conversation", round(time.time() - t0, 1)
            return res
        return MedResult(OUT_OF_SCOPE, tool="none", route=route or "out of scope", seconds=round(time.time() - t0, 1))
    res = TOOLS[tool][0](q)
    res.tool, res.route, res.seconds = tool, route, round(time.time() - t0, 1)
    return res
