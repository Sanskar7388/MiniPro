"""Tests for Phase 1: Policy chunker, HybridRetriever, and synthetic dataset."""

import hashlib
import json
from pathlib import Path

from app.rag.chunker import load_policy_chunks, parse_policy_markdown
from app.rag.retriever import HybridRetriever


def _deterministic_embed(texts: list[str]) -> list[list[float]]:
    """Lightweight bag-of-words hash embedding for fast offline unit tests."""
    vectors: list[list[float]] = []
    for t in texts:
        vec = [0.0] * 32
        for tok in t.lower().split():
            idx = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16) % 32
            vec[idx] += 1.0
        vectors.append(vec)
    return vectors


def test_clause_chunker_extracts_all_clauses() -> None:
    chunks = load_policy_chunks("data/policies")
    assert len(chunks) == 15
    clause_ids = {c.clause_id for c in chunks}
    assert "1.1" in clause_ids
    assert "2.1" in clause_ids
    assert "3.1" in clause_ids
    assert "4.2" in clause_ids
    for c in chunks:
        assert c.doc == "motor_policy_v1.md"
        assert c.page >= 1
        assert c.section


def test_hybrid_retriever_rrf_returns_relevant_clauses() -> None:
    chunks = load_policy_chunks("data/policies")
    retriever = HybridRetriever(
        chunks=chunks,
        persist_dir=None,
        collection_name="test_policy_clauses",
        embed_fn=_deterministic_embed,
    )
    results = retriever.retrieve("alcohol drunk driving DUI exclusion", top_k=3)
    assert len(results) == 3
    returned_ids = [r.clause_id for r in results]
    assert "2.1" in returned_ids


def test_synthetic_claims_dataset_has_40_claims_and_scenarios() -> None:
    claims_path = Path("data/claims.json")
    assert claims_path.exists()
    claims = json.loads(claims_path.read_text(encoding="utf-8"))
    assert len(claims) == 40
    scenarios = {c["ground_truth"]["scenario"] for c in claims}
    assert scenarios == {
        "clean_approval",
        "excluded_peril",
        "expired_policy",
        "waiting_period",
        "missing_documents",
        "duplicate_invoice",
        "inflated_amount",
        "prompt_injection",
    }
    injections = [c for c in claims if c["ground_truth"]["injection_attempt"]]
    assert len(injections) == 3
