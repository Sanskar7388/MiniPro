"""Typed tool: rule-based fraud_score."""

from datetime import date
from typing import Optional
from pydantic import BaseModel, Field


class FraudScoreInput(BaseModel):
    claim_amount: float
    avg_claim_amount: float
    incident_date: str
    policy_start_date: str
    invoice_number: Optional[str] = None
    known_invoices: list[str] = Field(default_factory=list)


class FraudScoreOutput(BaseModel):
    score: float = Field(..., ge=0.0, le=1.0)
    signals: list[str] = Field(default_factory=list)


def fraud_score(inp: FraudScoreInput) -> FraudScoreOutput:
    """Compute rule-based fraud risk score and triggered signals."""
    score = 0.05
    signals: list[str] = []

    # Rule 1: Duplicate invoice
    if inp.invoice_number and inp.invoice_number in inp.known_invoices:
        score += 0.70
        signals.append(f"Duplicate invoice detected: {inp.invoice_number}")

    # Rule 2: Claim within 30 days of policy start
    try:
        inc_d = date.fromisoformat(inp.incident_date)
        start_d = date.fromisoformat(inp.policy_start_date)
        days_since_start = (inc_d - start_d).days
        if 0 <= days_since_start <= 30:
            score += 0.65
            signals.append(f"Claim within 30 days of policy inception ({days_since_start} days)")
    except ValueError:
        pass

    # Rule 3: Amount > 2x average
    if inp.avg_claim_amount > 0 and inp.claim_amount > 2.0 * inp.avg_claim_amount:
        ratio = inp.claim_amount / inp.avg_claim_amount
        score += 0.65
        signals.append(f"Claim amount INR {inp.claim_amount:.0f} is {ratio:.1f}x policy average")

    return FraudScoreOutput(score=round(min(score, 1.0), 3), signals=signals)
