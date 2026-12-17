"""Tests for Phase 5: Failure-injection (tool timeout & LLM error) graceful degradation."""

import hashlib
import json
from pathlib import Path

from app.graph import nodes as graph_nodes
from app.graph.workflow import build_claim_graph, get_checkpointer
from app.llm.gateway import MockLLMClient
from app.rag.chunker import load_policy_chunks
from app.rag.retriever import HybridRetriever
from app.schemas.claim import ClaimInput
from app.schemas.decision import DecisionType, ToolCallLog


def _det_embed(texts: list[str]) -> list[list[float]]:
    return [[b / 255.0 for b in hashlib.sha256(t.lower().encode()).digest()[:16]] for t in texts]


def test_llm_error_degrades_gracefully_to_escalated_to_human(tmp_path: Path) -> None:
    chunks = load_policy_chunks("data/policies")
    retriever = HybridRetriever(
        chunks=chunks,
        persist_dir=None,
        collection_name=f"fail_llm_{tmp_path.name}",
        embed_fn=_det_embed,
    )
    cp = get_checkpointer(str(tmp_path / "cp_llm.db"))
    graph = build_claim_graph(
        retriever,
        MockLLMClient(fail_mode="error"),
        checkpointer=cp,
        interrupt_for_human=False,
    )
    claims = json.loads(Path("data/claims.json").read_text(encoding="utf-8"))
    claim = ClaimInput.model_validate(claims[0])

    out = graph.invoke({"claim": claim, "step_count": 0, "max_steps": 15}, config={"configurable": {"thread_id": "fail-llm"}})
    dec = out["decision"]
    assert dec.escalated_to_human is True
    assert dec.decision == DecisionType.INVESTIGATE


def test_tool_timeout_degrades_gracefully_to_escalated_to_human(tmp_path: Path, monkeypatch) -> None:
    chunks = load_policy_chunks("data/policies")
    retriever = HybridRetriever(
        chunks=chunks,
        persist_dir=None,
        collection_name=f"fail_tool_{tmp_path.name}",
        embed_fn=_det_embed,
    )

    def fake_run_tool(tool_name, fn, payload, **_kwargs):
        if tool_name == "get_policy_details":
            return None, ToolCallLog(tool_name=tool_name, status="timeout", duration_ms=2000.0, summary="timeout")
        from app.tools.base import run_tool_with_retry
        return run_tool_with_retry(tool_name, fn, payload)

    monkeypatch.setattr(graph_nodes, "run_tool_with_retry", fake_run_tool)

    cp = get_checkpointer(str(tmp_path / "cp_tool.db"))
    graph = build_claim_graph(retriever, MockLLMClient(), checkpointer=cp, interrupt_for_human=False)
    claims = json.loads(Path("data/claims.json").read_text(encoding="utf-8"))
    claim = ClaimInput.model_validate(claims[0])

    out = graph.invoke({"claim": claim, "step_count": 0, "max_steps": 15}, config={"configurable": {"thread_id": "fail-tool"}})
    dec = out["decision"]
    assert dec.escalated_to_human is True
    assert dec.decision == DecisionType.INVESTIGATE
    assert any(t.status == "timeout" for t in dec.tool_calls_log)
