# ClaimSense — Motor Insurance Claim Triage Agent

ClaimSense is an end-to-end AI insurance claim triage MVP built with **FastAPI**, **LangGraph**, **ChromaDB + BM25 hybrid RAG**, **Pydantic v2**, **Gemini (`google-genai`)**, and **Streamlit**. Every AI decision (`APPROVE` / `REJECT` / `INVESTIGATE`) is grounded in cited policy clauses, checked for hallucinations and prompt injections, and paused for **human adjuster approval** via LangGraph SQLite checkpointing.

## Architecture

```mermaid
flowchart LR
    UI["Streamlit Adjuster UI"] -->|REST + X-API-Key| API["FastAPI Service"]
    API -->|Enqueue| Q["TaskQueue (InProcess / Celery)"]
    Q -->|Run| LG["LangGraph State Machine"]
    LG --> N1["intake_parser (PII + Injection)"]
    N1 --> N2["document_check"]
    N2 --> N3["policy_retriever (BM25 + Vector RRF)"]
    N3 --> N4["coverage_checker"]
    N4 --> N5["fraud_analyzer"]
    N5 --> N6["decision_drafter (Gemini / Mock)"]
    N6 --> N7["hallucination_verifier"]
    N7 -->|Interrupt & Persist| CP[("SqliteSaver Checkpointer")]
    CP -->|POST /claims/id/review| N8["human_approval -> finalizer"]
    N8 --> DB[("SQLite claims + audit_log")]
```

## Quickstart (Local)

1. **Create virtual environment & install dependencies**
   ```bash
   python -m venv .venv
   .venv\Scripts\activate   # Windows (or source .venv/bin/activate on Linux/macOS)
   pip install -r requirements.txt
   ```

2. **Configure environment**
   ```bash
   cp .env.example .env
   # Keep LLM_MODE=MOCK for offline deterministic runs, or set LLM_MODE=LIVE and GEMINI_API_KEY=...
   ```

3. **Generate synthetic policy PDF & 40 labeled claims**
   ```bash
   python data/generate_data.py
   ```

4. **Run tests & evaluation**
   ```bash
   pytest tests/ -v
   python -m evaluation.run_eval
   ```

5. **Run API & Adjuster Dashboard**
   ```bash
   .venv\Scripts\python.exe -m uvicorn app.api.main:app --reload --port 8000
   .venv\Scripts\python.exe -m streamlit run ui/streamlit_app.py
   ```
   Open `http://localhost:8501` to submit new claims (**Submit New Claim** tab) and review/approve pending claims (**Adjuster Queue** tab).

## Docker Compose

```bash
docker compose up --build
```
- API: `http://localhost:8000/docs`
- Adjuster UI: `http://localhost:8501`
- Optional Redis profile: `docker compose --profile scale up --build`

## How This Scales

- **Stateless API**: FastAPI handles auth (`X-API-Key`), tenant isolation (`tenant_id`), and job submission only, enabling horizontal scaling behind a load balancer.
- **Queue Workers**: `TaskQueue` (`app/queue/task_queue.py`) decouples request handling from graph execution; swap `InProcessTaskQueue` for Celery + Redis/RabbitMQ workers without changing API routes.
- **Postgres Checkpointer**: Replace `SqliteSaver` with `langgraph-checkpoint-postgres` (`PostgresSaver`) so interrupted HITL workflows survive pod restarts and can be resumed by any worker.
- **Qdrant Vector Store**: Replace local ChromaDB with a managed Qdrant cluster for multi-tenant, filtered hybrid search across thousands of policy versions.
- **LLM Gateway & Model Routing**: `LLMClient` (`app/llm/gateway.py`) isolates provider calls; route simple extraction/classification to fast/cheap models (e.g. Gemini Flash) and complex disputes to larger reasoning models, with circuit breakers and fallback.
- **Kubernetes HPA on Queue Depth**: Scale worker pods automatically using KEDA / HorizontalPodAutoscaler driven by Redis/Celery queue depth and p95 latency SLOs.

## Limitations and Future Work

- **Mock Backends**: Policy, claim history, and garage invoice verification use local JSON/SQLite; production requires integration with core policy admin and DMS/OCR APIs.
- **Single-Policy Corpus**: Currently indexes `motor_policy_v1.md`; production needs multi-product, multi-version effective-date filtering.
- **Rule-Based Fraud**: Uses deterministic rules (duplicate invoice, 30-day inception, >2x average); future work adds ML anomaly scoring and network graph analysis across garages/claimants.
- **Auth & RBAC**: Uses static `X-API-Key`; production should use OIDC/JWT with role-based permissions for junior vs. senior adjusters.
