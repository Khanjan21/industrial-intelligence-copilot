"""Before/after evaluation of the reranker on document questions with known correct sections.

Run: python -m scripts.eval_reranker [model ...]
Reports Hit@1 (best section ranked first), Hit@3 and MRR for: hybrid search only vs hybrid + reranker.
"""
import sys
import time

from copilot.retrieval import rerank as R
from copilot.retrieval.hybrid import get_index
from copilot.services import doc_qa

# (question, machine, acceptable (doc_id, section-prefix) pairs)
EVAL = [
    ("What should be checked when excessive vibration occurs?", "PKG-204",
     [("SOP-MNT-005", "6. Procedure > 6.2"), ("MAN-FFS-200", "8."), ("MAN-FFS-200", "10. Component Inspection Procedures > 10.1")]),
    ("What is the approved procedure for bearing inspection?", None,
     [("SOP-MNT-004", "6. Procedure > 6.1"), ("SOP-MNT-004", "6. Procedure > 6.2")]),
    ("What does the manual say about overheating?", "PKG-204", [("MAN-FFS-200", "5B.")]),
    ("What is the tolerance for sealing temperature calibration?", "PKG-204", [("SOP-MNT-007", "6. Procedure > 6.2")]),
    ("How do I start Blister Packing Machine 1?", "BLS-101", [("MAN-BLS-100", "5. Operation > 5.2")]),
    ("What safety precautions apply when working on the sealing jaws?", "PKG-204",
     [("MAN-FFS-200", "10. Component Inspection Procedures > 10.5"), ("WI-FFS-001", ""), ("MAN-FFS-200", "5A.")]),
    ("How often should the main drive bearings be greased?", "PKG-204", [("MAN-FFS-200", "7."), ("SOP-MNT-003", "6. Procedure")]),
    ("What are the vibration zones and limits?", None, [("SOP-MNT-005", "6. Procedure > 6.2"), ("MAN-", "8.")]),
    ("What should be done when the leak test fails?", "PKG-204", [("SOP-PRD-021", "6. Procedure > 6.3")]),
    ("How should a market complaint be investigated?", None, [("SOP-QA-010", "6. Procedure > 6.2")]),
    ("How are punches inspected on the tablet press?", "TPR-601",
     [("WI-TPR-001", ""), ("MAN-TPR-600", "10. Component Inspection Procedures"), ("MAN-TPR-600", "5A.")]),
    ("How is CAPA effectiveness checked?", None, [("SOP-QA-012", "6. Procedure > 6.3")]),
    ("What are the steps for lockout tagout?", None, [("SOP-MNT-006", "6. Procedure")]),
    ("What air pressure does the sachet machine need?", "PKG-204",
     [("MAN-FFS-200", "3."), ("MAN-FFS-200", "5. Operation > 5.1")]),
    ("What sealing temperature should be used for ORS 21 g?", "PKG-204", [("MAN-FFS-200", "5A.")]),
    ("When must the blister machine be stopped immediately?", "BLS-101", [("MAN-BLS-100", "5. Operation > 5.5")]),
    ("What must be recorded during preventive maintenance execution?", None, [("SOP-MNT-001", "6. Procedure > 6.2")]),
    ("How do I replace a bearing?", None, [("SOP-MNT-004", "6. Procedure > 6.4")]),
]


def _rank(hits, wanted):
    for i, h in enumerate(hits, 1):
        if any((h.meta["doc_id"] == d or (d.endswith("-") and h.meta["doc_id"].startswith(d)))
               and h.meta["section"].startswith(s) for d, s in wanted):
            return i
    return None


def candidates(q, machine, k, dedupe=False):
    m = doc_qa.ms.get_machine(machine) if machine else None
    hits = get_index("docs").search(q, k=k, where=doc_qa._doc_filter(m["type_code"] if m else None))
    return doc_qa.dedupe_manual_sections(hits) if dedupe and not m else hits


def evaluate(model: str | None, k_final: int = 6, k_cand: int = 15, dedupe: bool = False, fuse: bool = True):
    ranks, secs = [], []
    for q, machine, wanted in EVAL:
        t = time.time()
        if model:
            hits = R.rerank(q, candidates(q, machine, k_cand, dedupe), k_final, name=model, fuse=fuse)
        else:
            hits = candidates(q, machine, k_cand, dedupe)[:k_final]
        secs.append(time.time() - t)
        ranks.append(_rank(hits, wanted))
    n = len(EVAL)
    return dict(hit1=sum(r == 1 for r in ranks) / n, hit3=sum(bool(r) and r <= 3 for r in ranks) / n,
                hit6=sum(bool(r) for r in ranks) / n, mrr=sum(1 / r for r in ranks if r) / n,
                avg_s=sum(secs) / n, ranks=ranks)


if __name__ == "__main__":
    models = sys.argv[1:] or [R.MODEL]
    print(f"{len(EVAL)} questions\n")
    rows = [("1. hybrid only (before)", evaluate(None)), ("2. hybrid + de-duplicate", evaluate(None, dedupe=True))]
    for m in models:
        R._model(m)  # download / load first so timing excludes the download
        short = m.split("/")[-1]
        rows.append((f"3. + de-dup + reranker {short} (replace)", evaluate(m, dedupe=True, fuse=False)))
        rows.append((f"4. + de-dup + reranker {short} (fused)", evaluate(m, dedupe=True, fuse=True)))
    print(f"{'setup':<52}{'Hit@1':>7}{'Hit@3':>7}{'Hit@6':>7}{'MRR':>7}{'sec/q':>7}")
    for name, r in rows:
        print(f"{name:<52}{r['hit1']:>7.0%}{r['hit3']:>7.0%}{r['hit6']:>7.0%}{r['mrr']:>7.2f}{r['avg_s']:>7.2f}")
    print("\nrank of first correct section per question (None = not in results):")
    for name, r in rows:
        print(f"  {name[:40]:<40} {r['ranks']}")
