"""FastAPI service for ClaimSense motor insurance triage."""

import logging
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse

from app.config import Settings, get_settings
from app.db.sqlite_store import SQLiteStore
from app.graph.workflow import build_claim_graph, get_checkpointer
from app.llm.gateway import get_llm_client
from app.logging_config import configure_logging, request_id_var
from app.queue.task_queue import InProcessTaskQueue, TaskQueue
from app.rag.chunker import load_policy_chunks
from app.rag.retriever import HybridRetriever
from app.schemas.claim import ClaimInput
from app.schemas.decision import HumanReviewRequest

logger = logging.getLogger("claimsense.api")


class AppContainer:
    """Holds initialized singletons for the API process."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        self.store = SQLiteStore(self.settings.sqlite_db_path)
        self.queue: TaskQueue = InProcessTaskQueue(max_workers=4)
        chunks = load_policy_chunks(self.settings.policy_dir)
        self.retriever = HybridRetriever(
            chunks=chunks,
            persist_dir=self.settings.chroma_persist_dir,
        )
        self.llm_client = get_llm_client()
        self.checkpointer = get_checkpointer(self.settings.checkpoint_db_path)
        self.graph = build_claim_graph(
            retriever=self.retriever,
            llm_client=self.llm_client,
            checkpointer=self.checkpointer,
            interrupt_for_human=True,
        )


def create_app(container: Optional[AppContainer] = None) -> FastAPI:
    settings = container.settings if container else get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if not hasattr(app.state, "container") or app.state.container is None:
            app.state.container = container or AppContainer(settings)
        yield

    app = FastAPI(title="ClaimSense API", version="0.1.0", lifespan=lifespan)
    if container is not None:
        app.state.container = container

    class RequestIDMiddleware:
        def __init__(self, asgi_app):
            self.asgi_app = asgi_app

        async def __call__(self, scope, receive, send):
            if scope["type"] != "http":
                await self.asgi_app(scope, receive, send)
                return
            headers = dict(scope.get("headers", []))
            raw_rid = headers.get(b"x-request-id")
            rid = raw_rid.decode("latin-1") if raw_rid else f"req-{uuid.uuid4().hex[:8]}"
            token = request_id_var.set(rid)
            start = time.perf_counter()
            status_code = 500

            async def send_wrapper(message):
                nonlocal status_code
                if message["type"] == "http.response.start":
                    status_code = message["status"]
                    hdrs = list(message.get("headers", []))
                    hdrs.append((b"x-request-id", rid.encode("latin-1")))
                    message = {**message, "headers": hdrs}
                await send(message)

            try:
                await self.asgi_app(scope, receive, send_wrapper)
            finally:
                elapsed = round((time.perf_counter() - start) * 1000, 2)
                logger.info(f"{scope.get('method')} {scope.get('path')} -> {status_code} ({elapsed}ms)")
                request_id_var.reset(token)

    app.add_middleware(RequestIDMiddleware)

    def verify_api_key(x_api_key: str = Header(default="")) -> str:
        if x_api_key != settings.claimsense_api_key:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")
        return x_api_key

    def get_container(request: Request) -> AppContainer:
        return request.app.state.container

    def _run_triage_job(c: AppContainer, claim: ClaimInput) -> None:
        c.store.update_claim_result(claim.claim_id, status="PROCESSING")
        try:
            cfg = {"configurable": {"thread_id": claim.claim_id}}
            out = c.graph.invoke({"claim": claim, "step_count": 0, "max_steps": 15}, config=cfg)
            dec = out.get("decision")
            if dec is not None:
                c.store.update_claim_result(
                    claim.claim_id,
                    status="AWAITING_REVIEW",
                    decision_data=dec.model_dump(),
                    needs_senior_review=dec.needs_senior_review,
                )
            else:
                c.store.update_claim_result(claim.claim_id, status="FAILED")
        except Exception as exc:
            logger.exception(f"Background job failed for {claim.claim_id}: {exc}")
            c.store.update_claim_result(claim.claim_id, status="FAILED")

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "claimsense"}

    @app.get("/metrics", dependencies=[Depends(verify_api_key)])
    async def metrics(c: AppContainer = Depends(get_container)) -> dict[str, Any]:
        return c.store.get_metrics()

    @app.post("/claims", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(verify_api_key)])
    async def submit_claim(claim: ClaimInput, c: AppContainer = Depends(get_container)) -> dict[str, str]:
        job_id = f"job-{uuid.uuid4().hex[:10]}"
        c.store.create_claim(
            claim_id=claim.claim_id,
            tenant_id=claim.tenant_id,
            job_id=job_id,
            claim_data=claim.model_dump(),
        )
        c.queue.enqueue(_run_triage_job, c, claim)
        return {"claim_id": claim.claim_id, "job_id": job_id, "status": "QUEUED"}

    @app.get("/claims/pending", dependencies=[Depends(verify_api_key)])
    async def list_pending_claims(
        tenant_id: Optional[str] = None, c: AppContainer = Depends(get_container)
    ) -> list[dict[str, Any]]:
        return c.store.list_pending(tenant_id=tenant_id)

    @app.get("/claims/{claim_id}", dependencies=[Depends(verify_api_key)])
    async def get_claim(claim_id: str, c: AppContainer = Depends(get_container)) -> dict[str, Any]:
        rec = c.store.get_claim(claim_id)
        if not rec:
            raise HTTPException(status_code=404, detail="Claim not found")
        return rec

    @app.post("/claims/{claim_id}/review", dependencies=[Depends(verify_api_key)])
    async def review_claim(
        claim_id: str, review: HumanReviewRequest, c: AppContainer = Depends(get_container)
    ) -> dict[str, Any]:
        rec = c.store.get_claim(claim_id)
        if not rec:
            raise HTTPException(status_code=404, detail="Claim not found")
        prev_dec = (rec.get("decision") or {}).get("decision")

        cfg = {"configurable": {"thread_id": claim_id}}
        c.graph.update_state(cfg, {"human_review": review.model_dump()})
        resumed = c.graph.invoke(None, config=cfg)
        final_dec = resumed["decision"]

        c.store.update_claim_result(
            claim_id=claim_id,
            status="COMPLETED",
            decision_data=final_dec.model_dump(),
            needs_senior_review=final_dec.needs_senior_review,
        )
        c.store.add_audit_log(
            claim_id=claim_id,
            tenant_id=rec["tenant_id"],
            reviewer_id=review.reviewer_id,
            action=review.action,
            reason=review.reason,
            previous_decision=prev_dec,
            final_decision=final_dec.decision.value,
        )
        return {"claim_id": claim_id, "status": "COMPLETED", "decision": final_dec.model_dump()}

    return app


app = create_app()
