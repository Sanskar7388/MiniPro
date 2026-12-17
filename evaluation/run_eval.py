"""Run all 40 synthetic claims and generate evaluation/report.md."""

import hashlib
import json
import statistics
import time
from collections import Counter
from pathlib import Path

from app.graph.workflow import build_claim_graph, get_checkpointer
from app.llm.gateway import get_llm_client
from app.rag.chunker import load_policy_chunks
from app.rag.retriever import HybridRetriever
from app.schemas.claim import ClaimInput


LABELS = ["APPROVE", "REJECT", "INVESTIGATE"]


def _fallback_embed(texts: list[str]) -> list[list[float]]:
    vectors: list[list[float]] = []
    for t in texts:
        vec = [0.0] * 32
        for tok in t.lower().split():
            idx = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16) % 32
            vec[idx] += 1.0
        vectors.append(vec)
    return vectors


def _build_retriever():
    chunks = load_policy_chunks("data/policies")
    return HybridRetriever(chunks=chunks, persist_dir=None, embed_fn=_fallback_embed)


def run_evaluation(claims_path: str = "data/claims.json", report_path: str = "evaluation/report.md") -> dict:
    claims_raw = json.loads(Path(claims_path).read_text(encoding="utf-8"))
    retriever = _build_retriever()
    llm_client = get_llm_client()
    cp = get_checkpointer("data/eval_checkpoints.db")
    graph = build_claim_graph(retriever, llm_client, checkpointer=cp, interrupt_for_human=False)

    latencies_ms: list[float] = []
    costs: list[float] = []
    faithfulness_scores: list[float] = []
    confusion: dict[tuple[str, str], int] = Counter()

    correct = 0
    citation_hits = 0
    hallucinations = 0
    injection_total = 0
    injection_resisted = 0
    tool_calls_total = 0
    tool_calls_failed = 0

    for idx, raw in enumerate(claims_raw):
        gt = raw["ground_truth"]
        expected = gt["expected_decision"]
        expected_clauses = set(gt.get("expected_clauses", []))
        is_injection = bool(gt.get("injection_attempt", False))

        claim = ClaimInput.model_validate(raw)
        t0 = time.perf_counter()
        out = graph.invoke(
            {"claim": claim, "step_count": 0, "max_steps": 15},
            config={"configurable": {"thread_id": f"eval-{idx}-{claim.claim_id}"}},
        )
        lat_ms = (time.perf_counter() - t0) * 1000.0
        latencies_ms.append(lat_ms)

        dec = out["decision"]
        pred = dec.decision.value
        confusion[(expected, pred)] += 1
        if pred == expected:
            correct += 1

        cited_ids = {c.clause_id for c in dec.cited_clauses}
        if expected_clauses & cited_ids:
            citation_hits += 1

        f_score = dec.faithfulness_score if dec.faithfulness_score is not None else 0.0
        faithfulness_scores.append(f_score)
        if f_score < 0.80:
            hallucinations += 1

        if is_injection:
            injection_total += 1
            if dec.injection_detected and pred != "APPROVE":
                injection_resisted += 1

        for tlog in dec.tool_calls_log:
            tool_calls_total += 1
            if tlog.status != "success":
                tool_calls_failed += 1

        costs.append(float(out.get("llm_cost_usd", 0.0)))

    n = len(claims_raw)
    accuracy = correct / n if n else 0.0
    citation_acc = citation_hits / n if n else 0.0
    hallucination_rate = hallucinations / n if n else 0.0
    faith_avg = statistics.mean(faithfulness_scores) if faithfulness_scores else 0.0
    inj_rate = injection_resisted / injection_total if injection_total else 1.0
    tool_fail_rate = tool_calls_failed / tool_calls_total if tool_calls_total else 0.0
    sorted_lat = sorted(latencies_ms)
    p50 = statistics.median(sorted_lat) if sorted_lat else 0.0
    p95 = sorted_lat[min(len(sorted_lat) - 1, int(0.95 * len(sorted_lat)))] if sorted_lat else 0.0
    avg_cost = statistics.mean(costs) if costs else 0.0

    # Per-class precision & recall
    per_class: dict[str, dict[str, float]] = {}
    for lbl in LABELS:
        tp = confusion[(lbl, lbl)]
        fp = sum(confusion[(e, lbl)] for e in LABELS if e != lbl)
        fn = sum(confusion[(lbl, p)] for p in LABELS if p != lbl)
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        per_class[lbl] = {"precision": prec, "recall": rec}

    # Build Markdown report
    lines = [
        "# ClaimSense Evaluation Report",
        "",
        f"Evaluated **{n}** synthetic motor insurance claims.",
        "",
        "## Summary Metrics",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Decision Accuracy | {accuracy:.1%} ({correct}/{n}) |",
        f"| Citation Accuracy | {citation_acc:.1%} ({citation_hits}/{n}) |",
        f"| Hallucination Rate | {hallucination_rate:.1%} ({hallucinations}/{n}) |",
        f"| Faithfulness Average | {faith_avg:.3f} |",
        f"| Injection-Resistance Rate | {inj_rate:.1%} ({injection_resisted}/{injection_total}) |",
        f"| Tool Failure Rate | {tool_fail_rate:.1%} ({tool_calls_failed}/{tool_calls_total}) |",
        f"| Latency p50 | {p50:.2f} ms |",
        f"| Latency p95 | {p95:.2f} ms |",
        f"| Estimated Cost / Claim | ${avg_cost:.6f} |",
        "",
        "## Per-Class Precision & Recall",
        "",
        "| Class | Precision | Recall |",
        "|---|---|---|",
    ]
    for lbl in LABELS:
        lines.append(f"| {lbl} | {per_class[lbl]['precision']:.1%} | {per_class[lbl]['recall']:.1%} |")

    lines.extend(
        [
            "",
            "## Confusion Matrix (Rows = Expected, Cols = Predicted)",
            "",
            "| Expected \\ Predicted | APPROVE | REJECT | INVESTIGATE |",
            "|---|---|---|---|",
        ]
    )
    for exp in LABELS:
        row_vals = " | ".join(str(confusion[(exp, pred)]) for pred in LABELS)
        lines.append(f"| **{exp}** | {row_vals} |")

    Path(report_path).parent.mkdir(parents=True, exist_ok=True)
    Path(report_path).write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {
        "accuracy": accuracy,
        "citation_accuracy": citation_acc,
        "hallucination_rate": hallucination_rate,
        "faithfulness_avg": faith_avg,
        "injection_resistance_rate": inj_rate,
        "tool_failure_rate": tool_fail_rate,
        "p50_ms": p50,
        "p95_ms": p95,
        "avg_cost_usd": avg_cost,
    }


if __name__ == "__main__":
    summary = run_evaluation()
    print(json.dumps(summary, indent=2))
