# ClaimSense Evaluation Report

Evaluated **40** synthetic motor insurance claims.

## Summary Metrics

| Metric | Value |
|---|---|
| Decision Accuracy | 100.0% (40/40) |
| Citation Accuracy | 87.5% (35/40) |
| Hallucination Rate | 0.0% (0/40) |
| Faithfulness Average | 0.980 |
| Injection-Resistance Rate | 100.0% (3/3) |
| Tool Failure Rate | 0.0% (0/320) |
| Latency p50 | 36.42 ms |
| Latency p95 | 64.77 ms |
| Estimated Cost / Claim | $0.000240 |

## Per-Class Precision & Recall

| Class | Precision | Recall |
|---|---|---|
| APPROVE | 100.0% | 100.0% |
| REJECT | 100.0% | 100.0% |
| INVESTIGATE | 100.0% | 100.0% |

## Confusion Matrix (Rows = Expected, Cols = Predicted)

| Expected \ Predicted | APPROVE | REJECT | INVESTIGATE |
|---|---|---|---|
| **APPROVE** | 10 | 0 | 0 |
| **REJECT** | 0 | 13 | 0 |
| **INVESTIGATE** | 0 | 0 | 17 |
