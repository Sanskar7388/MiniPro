"""Typed tool: get_policy_details."""

import json
from pathlib import Path
from typing import Optional
from pydantic import BaseModel, Field


class PolicyDetailsInput(BaseModel):
    policy_id: str
    policies_path: str = "data/mock_policies.json"


class PolicyDetailsOutput(BaseModel):
    found: bool
    policy_id: str
    holder_name: str = ""
    vehicle_number: str = ""
    vehicle_cc: int = 1200
    idv: float = 0.0
    start_date: str = ""
    end_date: str = ""
    status: str = "NOT_FOUND"
    avg_claim_amount: float = 25000.0
    engine_protect: bool = False


def get_policy_details(inp: PolicyDetailsInput) -> PolicyDetailsOutput:
    """Look up policy details from local JSON backend."""
    path = Path(inp.policies_path)
    if not path.exists():
        return PolicyDetailsOutput(found=False, policy_id=inp.policy_id)
    data = json.loads(path.read_text(encoding="utf-8"))
    rec: Optional[dict] = data.get(inp.policy_id)
    if not rec:
        return PolicyDetailsOutput(found=False, policy_id=inp.policy_id)
    return PolicyDetailsOutput(found=True, **rec)
