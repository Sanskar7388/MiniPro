"""LangGraph state definition for ClaimSense."""

from typing import Any, Optional, TypedDict

from app.schemas.claim import ClaimInput, PolicyChunk
from app.schemas.decision import ClaimDecision, ToolCallLog


class ClaimState(TypedDict, total=False):
    claim: ClaimInput
    redacted_description: str
    redacted_document_text: str
    injection_detected: bool
    injection_matches: list[str]
    missing_documents: list[str]
    doc_issues: list[str]
    policy_details: dict[str, Any]
    claim_history: dict[str, Any]
    retrieved_chunks: list[PolicyChunk]
    coverage_notes: list[str]
    excluded_clause_id: Optional[str]
    policy_expired: bool
    fraud_score: float
    fraud_signals: list[str]
    decision: Optional[ClaimDecision]
    human_review: Optional[dict[str, Any]]
    tool_calls_log: list[ToolCallLog]
    step_count: int
    max_steps: int
    llm_cost_usd: float
    escalated_to_human: bool
    error_message: Optional[str]
