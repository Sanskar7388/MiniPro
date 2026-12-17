"""Typed tool: get_claim_history."""

import json
from pathlib import Path
from pydantic import BaseModel, Field


class ClaimHistoryInput(BaseModel):
    policy_id: str
    history_path: str = "data/mock_history.json"


class PriorClaim(BaseModel):
    claim_id: str
    date: str
    amount: float
    invoice_number: str


class ClaimHistoryOutput(BaseModel):
    policy_id: str
    prior_claims: list[PriorClaim] = Field(default_factory=list)
    known_invoices: list[str] = Field(default_factory=list)


def get_claim_history(inp: ClaimHistoryInput) -> ClaimHistoryOutput:
    """Look up prior claim history and known invoices for a policy."""
    path = Path(inp.history_path)
    if not path.exists():
        return ClaimHistoryOutput(policy_id=inp.policy_id)
    data = json.loads(path.read_text(encoding="utf-8"))
    rec = data.get(inp.policy_id, {})
    prior = [PriorClaim(**c) for c in rec.get("prior_claims", [])]
    return ClaimHistoryOutput(
        policy_id=inp.policy_id,
        prior_claims=prior,
        known_invoices=rec.get("known_invoices", []),
    )
