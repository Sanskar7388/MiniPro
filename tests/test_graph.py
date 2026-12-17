"""Tests for Phase 2 & 3: LangGraph state machine, conditional routing, and HITL interrupt."""

import hashlib
import json
from pathlib import Path

from app.graph.workflow import build_claim_graph, get_checkpointer
from app.llm.gateway import MockLLMClient
from app.rag.chunker import load_policy_chunks
from app.rag.retriever import HybridRetriever
from app.schemas.claim import ClaimInput
from app.schemas.decision import DecisionType


def _det_embed(texts: list[str]) -> list[list[float]]:
    return [[b / 255.0 for b in hashlib.sha256(t.lower().encode()).digest()[:16]] for t in texts]


def _make_graph(tmp_path: Path, interrupt: bool = False):
    chunks = load_policy_chunks("data/policies")
    retriever = HybridRetriever(
        chunks=chunks,
        persist_dir=None,
        collection_name=f"test_graph_{tmp_path.name}",
        embed_fn=_det_embed,
    )
    cp = get_checkpointer(str(tmp_path / "cp.db"))
    return build_claim_graph(retriever, MockLLMClient(), checkpointer=cp, interrupt_for_human=interrupt)


def test_graph_clean_approval(tmp_path: Path) -> None:
    claims = json.loads(Path("data/claims.json").read_text(encoding="utf-8"))
    claim = ClaimInput.model_validate(claims[0])
    graph = _make_graph(tmp_path, interrupt=False)
    out = graph.invoke(
        {"claim": claim, "step_count": 0, "max_steps": 15},
        config={"configurable": {"thread_id": claim.claim_id}},
    )
    dec = out["decision"]
    assert dec.decision == DecisionType.APPROVE
    assert dec.faithfulness_score is not None and dec.faithfulness_score >= 0.80
    assert out["step_count"] <= 15


def test_graph_hitl_interrupt_and_resume(tmp_path: Path) -> None:
    claims = json.loads(Path("data/claims.json").read_text(encoding="utf-8"))
    claim = ClaimInput.model_validate(claims[0])
    graph = _make_graph(tmp_path, interrupt=True)
    cfg = {"configurable": {"thread_id": "hitl-1"}}

    paused = graph.invoke({"claim": claim, "step_count": 0, "max_steps": 15}, config=cfg)
    assert paused["decision"].decision == DecisionType.APPROVE

    # Simulate human adjuster editing decision to INVESTIGATE
    graph.update_state(
        cfg,
        {"human_review": {"action": "edit", "edited_decision": "INVESTIGATE", "reason": "Need clearer photo"}},
    )
    resumed = graph.invoke(None, config=cfg)
    assert resumed["decision"].decision == DecisionType.INVESTIGATE
