"""Smoke test for hybrid retrieval. Run: python -m scripts.test_retrieval"""
from copilot.retrieval.hybrid import get_index


def ffs(m):  # FFS-applicable, non-boilerplate (machine id resolved to a type filter, as the app will do)
    return not m["boilerplate"] and ("FFS" in m["machine_types"] or "ALL" in m["machine_types"])


def content(m):
    return not m["boilerplate"]


QUERIES = {
    "docs": [
        ("What should be checked when excessive vibration occurs?", content),
        ("approved procedure for bearing inspection", content),
        ("What does the manual say about overheating?", ffs),
        ("sealing temperature calibration tolerance", content),
        ("What safety precautions are specified for maintenance?", ffs),
        ("PLC firmware upgrade procedure", content),  # not covered -> expect weak hits
    ],
    "incidents": [
        ("packaging machine overheating, unusual vibration and incorrect sealing", lambda m: m["type_code"] == "FFS"),
    ],
    "complaints": [
        ("sachets with open seal and powder leakage", lambda m: m["machine_id"] == "PKG-204"),
    ],
}

for name, qs in QUERIES.items():
    idx = get_index(name)
    for q, where in qs:
        print(f"\n[{name}] {q}")
        for h in idx.search(q, k=5, where=where):
            label = f"{h.meta.get('doc_id', '')} {h.meta.get('section', h.meta.get('title', h.meta.get('defect_category', '')))}"
            print(f"  {h.id:<18} sim={h.similarity:.3f} bm25={h.bm25:5.1f}  {label[:80]}")
