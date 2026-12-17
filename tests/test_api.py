"""Tests for Phase 4: FastAPI endpoints, API-key auth, HITL review, and audit_log."""

import hashlib
import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.main import AppContainer, create_app
from app.config import Settings
from app.db.sqlite_store import SQLiteStore
from app.graph.workflow import build_claim_graph, get_checkpointer
from app.llm.gateway import MockLLMClient
from app.queue.task_queue import InProcessTaskQueue
from app.rag.chunker import load_policy_chunks
from app.rag.retriever import HybridRetriever
from app.schemas.claim import ClaimInput
from app.schemas.decision import HumanReviewRequest


def _det_embed(texts: list[str]) -> list[list[float]]:
    return [[b / 255.0 for b in hashlib.sha256(t.lower().encode()).digest()[:16]] for t in texts]


def _run_coro_sync(coro):
    """Execute a non-blocking coroutine without creating an OS socketpair event loop."""
    try:
        coro.send(None)
    except StopIteration as stop:
        return stop.value
    raise RuntimeError("Coroutine yielded unexpectedly")


def _make_test_app(tmp_path: Path):
    settings = Settings(
        claimsense_api_key="test-key",
        sqlite_db_path=str(tmp_path / "app.db"),
        checkpoint_db_path=str(tmp_path / "cp.db"),
        chroma_persist_dir=str(tmp_path / "chroma"),
    )
    container = AppContainer.__new__(AppContainer)
    container.settings = settings
    container.store = SQLiteStore(settings.sqlite_db_path)
    container.queue = InProcessTaskQueue(max_workers=2)
    chunks = load_policy_chunks("data/policies")
    container.retriever = HybridRetriever(
        chunks=chunks,
        persist_dir=None,
        collection_name=f"api_test_{tmp_path.name}",
        embed_fn=_det_embed,
    )
    container.llm_client = MockLLMClient()
    container.checkpointer = get_checkpointer(settings.checkpoint_db_path)
    container.graph = build_claim_graph(
        retriever=container.retriever,
        llm_client=container.llm_client,
        checkpointer=container.checkpointer,
        interrupt_for_human=True,
    )
    app = create_app(container=container)
    return app, container


def _route_endpoint(app, path: str, method: str):
    for route in app.routes:
        if getattr(route, "path", None) == path and method in getattr(route, "methods", set()):
            return route
    raise KeyError(f"Route {method} {path} not found")


def test_api_auth_health_and_hitl_flow(tmp_path: Path) -> None:
    app, container = _make_test_app(tmp_path)

    # 1. Health endpoint
    health_ep = _route_endpoint(app, "/health", "GET").endpoint
    assert _run_coro_sync(health_ep())["status"] == "ok"

    # 2. API key dependency rejects missing/invalid key
    metrics_route = _route_endpoint(app, "/metrics", "GET")
    auth_dep = metrics_route.dependant.dependencies[0].call
    with pytest.raises(HTTPException) as exc:
        auth_dep(x_api_key="wrong-key")
    assert exc.value.status_code == 401
    assert auth_dep(x_api_key="test-key") == "test-key"

    # 3. POST /claims (CLM-037: amount 125000 > 100000 -> needs_senior_review=True)
    claims = json.loads(Path("data/claims.json").read_text(encoding="utf-8"))
    claim_payload = next(c for c in claims if c["claim_id"] == "CLM-037")
    claim_obj = ClaimInput.model_validate(claim_payload)

    submit_ep = _route_endpoint(app, "/claims", "POST").endpoint
    post_res = _run_coro_sync(submit_ep(claim=claim_obj, c=container))
    assert post_res["status"] == "QUEUED"
    assert "job_id" in post_res

    # 4. Wait briefly for background worker to hit interrupt_before human_approval
    get_ep = _route_endpoint(app, "/claims/{claim_id}", "GET").endpoint
    rec = None
    for _ in range(50):
        rec = _run_coro_sync(get_ep(claim_id=claim_obj.claim_id, c=container))
        if rec["status"] == "AWAITING_REVIEW":
            break
        time.sleep(0.1)

    assert rec is not None
    assert rec["status"] == "AWAITING_REVIEW"
    assert rec["needs_senior_review"] is True

    # 5. GET /claims/pending
    pending_ep = _route_endpoint(app, "/claims/pending", "GET").endpoint
    pending = _run_coro_sync(pending_ep(tenant_id=None, c=container))
    assert len(pending) == 1

    # 6. POST /claims/{claim_id}/review -> resume graph & write audit_log
    review_ep = _route_endpoint(app, "/claims/{claim_id}/review", "POST").endpoint
    rev_res = _run_coro_sync(
        review_ep(
            claim_id=claim_obj.claim_id,
            review=HumanReviewRequest(action="approve", reviewer_id="senior-1", reason="Verified invoice"),
            c=container,
        )
    )
    assert rev_res["status"] == "COMPLETED"

    audits = container.store.get_audit_logs(claim_obj.claim_id)
    assert len(audits) == 1
    assert audits[0]["reviewer_id"] == "senior-1"
