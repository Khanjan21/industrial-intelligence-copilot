"""Production analytics over shift-level production records.

The question is parsed deterministically into a small query spec (period, metric, grouping,
filters, comparison, target); SQL computes every number. Different units (sachets, blister
strips, tablets...) are never added together.
"""
from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

import pandas as pd

from .. import db
from . import machine_service as ms

MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})
METRIC_LABEL = {"good": "Good units", "rejected": "Rejected units", "reject_rate": "Reject rate %",
                "downtime": "Downtime (h)", "oee": "OEE %", "availability": "Availability %",
                "performance": "Performance %", "quality": "Quality %", "batches": "Batches"}
GROUP_SQL = {"machine": "p.machine_id", "product": "pr.product_name", "day": "p.prod_date",
             "week": "strftime('%Y-W%W', p.prod_date)", "month": "substr(p.prod_date, 1, 7)", "shift": "p.shift",
             "plant": "pl.plant_name", "line": "l.line_name", "none": "'All'"}


@dataclass
class Spec:
    start: date
    end: date
    label: str
    metric: str = "good"
    group_by: str = "none"
    machines: list[str] = field(default_factory=list)
    products: list[str] = field(default_factory=list)
    compare: bool = False
    target: int | None = None


# ----------------------------------------------------------------------------- parsing
def _fmt(d: date) -> str:
    return d.strftime("%a %d %b %Y")


def _parse_day(tok: str, today: date) -> date | None:
    tok = tok.strip().lower()
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", tok)
    if m:
        return date(int(m[1]), int(m[2]), int(m[3]))
    m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", tok)      # 01-12-2026, 1/12/2026 (day first, as in India)
    if m:
        try:
            return date(int(m[3]), int(m[2]), int(m[1]))
        except ValueError:
            return None
    m = re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]+)\.?(?:\s+(\d{4}))?", tok) or \
        re.fullmatch(r"([a-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?", tok)
    if m:
        a, b, y = m[1], m[2], m[3]
        day, mon = (a, b) if a.isdigit() else (b, a)
        if mon[:3] in MONTHS:
            d = date(int(y) if y else today.year, MONTHS[mon[:3]], int(day))
            return d if y or d <= today else date(d.year - 1, d.month, d.day)
    return None


_COMPARE_CLAUSE = re.compile(r"\b(compared (to|with)|vs\.?|versus|than)\s+(the\s+)?(last|previous|prior|day before)"
                             r"(\s+(week|month|year|day|\d+\s+days))?", re.I)


def parse_period(text: str, today: date | None = None) -> tuple[date, date, str]:
    today = today or db.today()
    t = _COMPARE_CLAUSE.sub(" ", text.lower())       # "this week compared to last week" -> period = this week
    single = None
    if not re.search(r"\b(between|from)\b", t):
        num = re.search(r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{4})\b", t)   # numeric dates first
        single = _parse_day(num[1], today) if num else None
        if not single:                                  # first word-date that really is a date ("machine 4" is not)
            for mt in re.finditer(r"\b(\d{1,2}(?:st|nd|rd|th)?\s+[a-z]{3,9}(?:\s+\d{4})?|"
                                  r"[a-z]{3,9}\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?)\b", t):
                single = _parse_day(mt[1], today)
                if single:
                    break
    yest = today - timedelta(days=1)
    rng = re.search(r"(?:between|from)\s+(.+?)\s+(?:and|to|till|until)\s+(.+?)(?:[?.!,]|$| for | on | by )", t)
    if rng:
        a, b = _parse_day(rng[1], today), _parse_day(rng[2], today)
        if a and b:
            return min(a, b), max(a, b), f"{_fmt(min(a, b))} to {_fmt(max(a, b))}"
    if "day before yesterday" in t:
        d = today - timedelta(days=2)
        return d, d, f"the day before yesterday ({_fmt(d)})"
    if "yesterday" in t:
        return yest, yest, f"yesterday ({_fmt(yest)})"
    if re.search(r"\btoday\b", t):
        return today, today, f"today ({_fmt(today)})"
    m = re.search(r"\b(?:last|past|previous)\s+(\d{1,3})\s+(day|week|month)s?\b", t)
    if m:
        n = int(m[1]) * {"day": 1, "week": 7, "month": 30}[m[2]]
        return today - timedelta(days=n), yest, f"the last {m[1]} {m[2]}s"
    if re.search(r"\b(last|previous|past) week\b", t):
        mon = today - timedelta(days=today.weekday() + 7)
        return mon, mon + timedelta(days=6), f"last week ({_fmt(mon)} to {_fmt(mon + timedelta(days=6))})"
    if "this week" in t:
        mon = today - timedelta(days=today.weekday())
        return mon, yest, "this week so far"
    if re.search(r"\b(last|previous) month\b", t):
        first = today.replace(day=1)
        end = first - timedelta(days=1)
        return end.replace(day=1), end, end.strftime("last month (%B %Y)")
    if "this month" in t:
        return today.replace(day=1), yest, today.strftime("this month so far (%B %Y)")
    if re.search(r"\b(last|previous) year\b", t):
        y = today.year - 1
        return date(y, 1, 1), date(y, 12, 31), f"last year ({y})"
    if "this year" in t:
        return date(today.year, 1, 1), yest, f"this year so far ({today.year})"
    if single:                                          # "on 20 nov", "2026-11-20" (before month names)
        return single, single, _fmt(single)
    yr = re.search(r"\b(?:in|for|during|of|year)\s+(20\d\d)\b", t)
    if yr and not re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+20\d\d", t):
        y = int(yr[1])
        return date(y, 1, 1), min(date(y, 12, 31), yest), f"{y}" + (" so far" if y == today.year else "")
    for word in re.findall(r"\b([a-z]{3,9})\b(?:\s+(\d{4}))?", t):
        name, year = word
        if name in MONTHS and name not in ("may",) or (name == "may" and re.search(r"\bin may\b", t)):
            mo = MONTHS[name]
            y = int(year) if year else (today.year if mo <= today.month else today.year - 1)
            start = date(y, mo, 1)
            end = min(date(y, mo, calendar.monthrange(y, mo)[1]), yest)
            return start, end, start.strftime("%B %Y")
    return today - timedelta(days=7), yest, "the last 7 days"


def parse(text: str) -> Spec:
    t = text.lower()
    start, end, label = parse_period(text)
    spec = Spec(start, end, label)
    if re.search(r"\boee\b|overall equipment|efficien", t):
        spec.metric = "oee"
    elif "availability" in t:
        spec.metric = "availability"
    elif re.search(r"reject(ion)? rate|% reject|percent", t):
        spec.metric = "reject_rate"
    elif re.search(r"\breject|scrap|wast", t):
        spec.metric = "rejected"
    elif re.search(r"downtime|down time|stoppage|stopped", t):
        spec.metric = "downtime"
    elif re.search(r"\bbatch(es)?\b", t) and re.search(r"how many|number of|count", t):
        spec.metric = "batches"
    spec.machines = ms.resolve_machine_ids(text)
    for p in db.rows("SELECT product_code, product_name FROM products"):
        key = p["product_name"].split()[0].lower()           # "paracetamol", "oral", "amoxicillin"...
        alias = {"oral": "ors"}.get(key, key)
        if re.search(rf"\b({re.escape(key)}|{re.escape(alias)})\b", t) and key not in ("vitamin",):
            spec.products.append(p["product_code"])
        elif key == "vitamin" and re.search(r"vitamin\s*" + p["product_name"].split()[1].lower(), t):
            spec.products.append(p["product_code"])
    if re.search(r"\b(by|per|each|every|which|compare|all( the)?)\s+machines?\b|\bmachine[- ]wise\b|\bwhich machine", t) or \
            len(spec.machines) > 1:
        spec.group_by = "machine"
    elif re.search(r"\b(by|per|each|which)\s+products?\b|product[- ]wise|\bwhich product", t):
        spec.group_by = "product"
    elif re.search(r"\b(by|per|each|which)\s+shifts?\b|shift[- ]wise|\bwhich shift", t):
        spec.group_by = "shift"
    elif re.search(r"\b(by|per|each)\s+plants?\b", t):
        spec.group_by = "plant"
    elif re.search(r"\bmonthly\b|\b(by|per|each) month\b", t):
        spec.group_by = "month"
    elif re.search(r"\bweekly\b|\b(by|per|each) week\b", t):
        spec.group_by = "week"
    elif re.search(r"\bdaily\b|\b(by|per|each) day\b|\btrend\b|day[- ]wise|day by day", t) and spec.start != spec.end:
        spec.group_by = "day"
    spec.compare = (bool(_COMPARE_CLAUSE.search(t)) or bool(re.search(
        r"\b(compare[ds]?|change|increase|decrease|better|worse)\b", t))) and spec.group_by != "machine"
    nums = [int(n.replace(",", "")) for n in re.findall(r"\b\d{1,3}(?:,\d{3})+\b|\b\d{4,9}\b", text)
            if not re.fullmatch(r"20\d\d", n)]
    nums = [n for n in nums if n >= 100]
    if nums and re.search(r"more than|less than|at least|above|below|over|under|target|reach|than|\bvs\b", t):
        spec.target = nums[0]
    return spec


METRIC_NAME = {"good": "output", "rejected": "rejects", "reject_rate": "reject rate", "downtime": "downtime",
               "oee": "OEE", "availability": "availability", "performance": "performance", "quality": "quality",
               "batches": "number of batches"}


def previous_period(spec: Spec, text: str) -> tuple[date, date, str]:
    """Comparison period: same weekdays last week / same days last month / previous day, else equal length before."""
    t = text.lower()
    if re.search(r"(last|previous|prior) week", t):
        d = timedelta(days=7)
        return spec.start - d, spec.end - d, "the same days last week"
    if re.search(r"(last|previous|prior) month", t):
        s, e = spec.start, spec.end
        ps = (s.replace(day=1) - timedelta(days=1)).replace(day=min(s.day, 28))
        return ps, ps + (e - s), "the same days last month"
    if re.search(r"(last|previous|prior) year", t):
        return spec.start.replace(year=spec.start.year - 1), spec.end.replace(year=spec.end.year - 1), "the same period last year"
    n = (spec.end - spec.start).days + 1
    ps, pe = spec.start - timedelta(days=n), spec.start - timedelta(days=1)
    return ps, pe, "the day before" if n == 1 else f"the previous {n} days"


# ----------------------------------------------------------------------------- query
def query(spec: Spec, start: date | None = None, end: date | None = None) -> pd.DataFrame:
    start, end = start or spec.start, end or spec.end
    g = GROUP_SQL[spec.group_by]
    where, params = ["p.prod_date BETWEEN ? AND ?"], [start.isoformat(), end.isoformat()]
    if spec.machines:
        where.append(f"p.machine_id IN ({','.join('?' * len(spec.machines))})")
        params += spec.machines
    if spec.products:
        where.append(f"p.product_code IN ({','.join('?' * len(spec.products))})")
        params += spec.products
    rows = db.rows(f"""
        SELECT {g} AS grp, p.unit AS unit,
               SUM(p.units_good) AS good, SUM(p.units_rejected) AS rejected, SUM(p.units_produced) AS produced,
               SUM(p.planned_minutes) AS planned, SUM(p.downtime_minutes) AS downtime_min, SUM(p.run_minutes) AS run,
               SUM(p.run_minutes * p.ideal_rate_per_min) AS ideal, COUNT(DISTINCT p.batch_no) AS batches,
               COUNT(DISTINCT p.prod_date) AS days
        FROM production_runs p JOIN machines m USING(machine_id) JOIN production_lines l USING(line_id)
        JOIN plants pl USING(plant_id) LEFT JOIN products pr ON pr.product_code = p.product_code
        WHERE {' AND '.join(where)} GROUP BY grp, unit ORDER BY grp, unit""", params)
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["reject_rate"] = (100 * df["rejected"] / df["produced"]).round(2)
    df["downtime"] = (df["downtime_min"] / 60).round(1)
    df["availability"] = (100 * df["run"] / df["planned"]).round(1)
    df["performance"] = (100 * df["produced"] / df["ideal"]).round(1)
    df["quality"] = (100 * df["good"] / df["produced"]).round(1)
    df["oee"] = (df["availability"] * df["performance"] * df["quality"] / 10000).round(1)
    return df


def context_events(spec: Spec) -> pd.DataFrame:
    """Incidents and maintenance in the period (explains dips) - only for short periods."""
    if (spec.end - spec.start).days > 31:
        return pd.DataFrame()
    params = [spec.start.isoformat(), spec.end.isoformat()]
    filt = ""
    if spec.machines:
        filt = f" AND machine_id IN ({','.join('?' * len(spec.machines))})"
        params += spec.machines
    inc = db.rows(f"""SELECT reported_date AS date, machine_id, 'Incident ' || incident_id AS event, title AS detail,
                             downtime_hours FROM incidents WHERE reported_date BETWEEN ? AND ?{filt}""", params)
    pm = db.rows(f"""SELECT date, machine_id, maintenance_type || ' maintenance ' || mr_id AS event, summary AS detail,
                            duration_hours AS downtime_hours FROM maintenance_records
                     WHERE date BETWEEN ? AND ?{filt} AND maintenance_type IN ('Preventive','Calibration')""", params)
    return pd.DataFrame(sorted(inc + pm, key=lambda r: r["date"]))
