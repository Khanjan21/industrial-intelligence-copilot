"""Deterministic symptom extraction from free-text problem descriptions.

Canonical symptom names match the vocabulary used in incident records, so the
overlap between a reported problem and a historical incident is exact and explainable.
"""
from __future__ import annotations

import re

LEXICON: dict[str, str] = {
    "overheating": r"overheat|over-heat|too hot|running hot|\bhot\b|high temp|temperature (is )?(high|rising|increas)|burning smell",
    "vibration": r"vibrat|shak|wobbl",
    "noise": r"nois|grinding|knock|squeal|rattl|whin|rumbl",
    "incorrect sealing": r"\bseal(s|ing|ed)?\b|unseal",
    "leakage": r"leak",
    "temperature fluctuation": r"(fluctuat|unstable|inconsistent|varying|erratic)\w*\s+(\w+\s+)?temp|temp\w*\s+(\w+\s+)?(fluctuat|unstable|inconsistent|vari|erratic)",
    "inconsistent performance": r"inconsistent|erratic|irregular|intermittent|unstable",
    "speed fluctuation": r"speed (vari|fluctuat|drop|inconsistent)|slow(ing|s)? down|output drop",
    "stoppage": r"stop(page|s|ped|ping)|halt|unexpected stop",
    "trip": r"\btrip",
    "jam": r"\bjam|blockage|blocked",
    "registration error": r"registration|print (shift|misalign)|cut-?off",
    "damaged packaging": r"damaged pack|torn|wrinkl|deform|crush",
    "printing defect": r"print(ing)? defect|illegible|smudg|batch code",
    "weight variation": r"weight (vari|deviat)|underweight|overweight",
    "alarm": r"alarm",
    "low airflow": r"air ?flow|differential pressure",
    "label misalignment": r"label",
}

# Which complaint defect categories a reported symptom can plausibly relate to
SYMPTOM_TO_DEFECTS: dict[str, list[str]] = {
    "incorrect sealing": ["Incorrect sealing", "Package leakage", "Damaged packaging"],
    "leakage": ["Package leakage", "Loose cap / induction seal failure"],
    "temperature fluctuation": ["Incorrect sealing", "Package leakage"],
    "damaged packaging": ["Damaged packaging"],
    "printing defect": ["Printing defect"],
    "registration error": ["Printing defect", "Damaged packaging"],
    "weight variation": ["Underweight pack", "Tablet weight variation"],
    "label misalignment": ["Label misaligned"],
}


def extract(text: str) -> list[str]:
    t = text.lower()
    found = [s for s, pat in LEXICON.items() if re.search(pat, t)]
    # "inconsistent temperature" is the more specific symptom
    if "temperature fluctuation" in found and "inconsistent performance" in found and \
            not re.search(r"inconsistent (performance|output|operation|speed)|erratic (performance|operation)", t):
        found.remove("inconsistent performance")
    return found


def parse_incident_symptoms(s: str | None) -> set[str]:
    return {x.strip() for x in (s or "").split(",") if x.strip()}


def related_defects(symptoms: list[str]) -> list[str]:
    out: list[str] = []
    for s in symptoms:
        for d in SYMPTOM_TO_DEFECTS.get(s, []):
            if d not in out:
                out.append(d)
    return out
