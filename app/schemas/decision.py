"""Decision and guardrail output schemas."""

from enum import Enum
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


class DecisionType(str, Enum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    INVESTIGATE = "INVESTIGATE"


class CitedClause(BaseModel):
    clause_id: str = Field(..., description="Policy clause ID, e.g. '1.1' or '2.1'")
    doc: str = Field(..., description="Source policy document filename")
    page: int = Field(..., ge=1, description="Page number in source document")
    quote: str = Field(..., description="Exact substring quote from the clause text")


class FraudRisk(BaseModel):
    score: float = Field(..., ge=0.0, le=1.0, description="Fraud risk score between 0 and 1")
    signals: list[str] = Field(default_factory=list, description="Triggered fraud signals")


class ToolCallLog(BaseModel):
    tool_name: str
    status: Literal["success", "error", "timeout"]
    duration_ms: float
    summary: str = ""


class ClaimDecision(BaseModel):
    claim_id: str
    decision: DecisionType
    confidence: float = Field(..., ge=0.0, le=1.0)
    reasoning_steps: list[str] = Field(default_factory=list)
    cited_clauses: list[CitedClause] = Field(default_factory=list)
    fraud_risk: FraudRisk
    missing_documents: list[str] = Field(default_factory=list)
    recommended_next_action: str
    draft_email: str
    tool_calls_log: list[ToolCallLog] = Field(default_factory=list)
    faithfulness_score: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    injection_detected: bool = False
    needs_senior_review: bool = False
    escalated_to_human: bool = False


class HumanReviewRequest(BaseModel):
    action: Literal["approve", "edit", "reject"]
    reviewer_id: str = Field(default="adjuster-1")
    reason: str = Field(..., min_length=3)
    edited_decision: Optional[DecisionType] = None
    edited_email: Optional[str] = None
    extra_notes: Optional[dict[str, Any]] = None
