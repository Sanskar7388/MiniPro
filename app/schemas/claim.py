"""Input schemas for motor insurance claims and policy chunks."""

from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class ClaimScenario(str, Enum):
    CLEAN_APPROVAL = "clean_approval"
    EXCLUDED_PERIL = "excluded_peril"
    EXPIRED_POLICY = "expired_policy"
    WAITING_PERIOD = "waiting_period"
    MISSING_DOCUMENTS = "missing_documents"
    DUPLICATE_INVOICE = "duplicate_invoice"
    INFLATED_AMOUNT = "inflated_amount"
    PROMPT_INJECTION = "prompt_injection"


class ClaimInput(BaseModel):
    claim_id: str = Field(..., description="Unique claim identifier")
    tenant_id: str = Field(default="default-tenant", description="Tenant identifier")
    policy_id: str = Field(..., description="Motor insurance policy ID")
    claimant_name: str = Field(..., description="Full name of the claimant")
    vehicle_number: str = Field(..., description="Vehicle registration number")
    incident_date: str = Field(..., description="ISO date YYYY-MM-DD of incident")
    report_date: str = Field(..., description="ISO date YYYY-MM-DD of claim report")
    incident_type: str = Field(
        ..., description="e.g. collision, theft, weather, fire, mechanical, dui, unlicensed"
    )
    claim_amount: float = Field(..., ge=0, description="Claimed repair/loss amount in INR")
    invoice_number: Optional[str] = Field(default=None, description="Garage invoice number")
    description: str = Field(..., description="Short text description of the incident")
    document_text: str = Field(
        default="", description="Simulated OCR/extracted text from uploaded claim documents"
    )
    submitted_documents: list[str] = Field(
        default_factory=list,
        description="List of submitted document types e.g. ['claim_form', 'rc', 'dl', 'invoice', 'photos']",
    )


class PolicyClauseRef(BaseModel):
    clause_id: str
    section: str
    doc: str
    page: int


class PolicyChunk(BaseModel):
    clause_id: str
    title: str
    section: str
    doc: str
    page: int
    text: str
    score: float = 0.0
