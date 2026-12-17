"""Tests for Phase 2: Typed tools, timeout/retry, and rule-based fraud scoring."""

import time
from pydantic import BaseModel

from app.tools.base import run_tool_with_retry
from app.tools.document_tool import VerifyDocumentInput, verify_document
from app.tools.fraud_tool import FraudScoreInput, fraud_score
from app.tools.history_tool import ClaimHistoryInput, get_claim_history
from app.tools.policy_tool import PolicyDetailsInput, get_policy_details


class _DummyIn(BaseModel):
    x: int


class _DummyOut(BaseModel):
    y: int


def test_policy_and_history_tools() -> None:
    pol = get_policy_details(PolicyDetailsInput(policy_id="POL-1001"))
    assert pol.found is True
    assert pol.status == "ACTIVE"

    hist = get_claim_history(ClaimHistoryInput(policy_id="POL-1001"))
    assert "INV-DUP-777" in hist.known_invoices


def test_fraud_score_rules() -> None:
    # Duplicate invoice + inflated amount
    out = fraud_score(
        FraudScoreInput(
            claim_amount=90000.0,
            avg_claim_amount=25000.0,
            incident_date="2026-08-10",
            policy_start_date="2026-01-01",
            invoice_number="INV-DUP-777",
            known_invoices=["INV-DUP-777"],
        )
    )
    assert out.score >= 0.70
    assert any("Duplicate invoice" in s for s in out.signals)
    assert any("policy average" in s for s in out.signals)

    # Within 30 days
    out_early = fraud_score(
        FraudScoreInput(
            claim_amount=15000.0,
            avg_claim_amount=25000.0,
            incident_date="2026-12-05",
            policy_start_date="2026-11-25",
            invoice_number="INV-NEW-1",
            known_invoices=[],
        )
    )
    assert out_early.score >= 0.65
    assert any("within 30 days" in s for s in out_early.signals)


def test_verify_document_consistency() -> None:
    ok = verify_document(
        VerifyDocumentInput(
            document_text="Invoice INV-1. Date: 2026-08-12. Amount: INR 20000.00.",
            claim_amount=20000.0,
            incident_date="2026-08-10",
            report_date="2026-08-12",
            invoice_number="INV-1",
        )
    )
    assert ok.is_consistent is True

    bad = verify_document(
        VerifyDocumentInput(
            document_text="Invoice INV-1. Date: 2026-08-01. Amount: INR 45000.00.",
            claim_amount=20000.0,
            incident_date="2026-08-10",
            report_date="2026-08-12",
            invoice_number="INV-1",
        )
    )
    assert bad.is_consistent is False
    assert len(bad.issues) >= 2


def test_tool_timeout_and_retry() -> None:
    def slow_tool(_inp: _DummyIn) -> _DummyOut:
        time.sleep(0.5)
        return _DummyOut(y=1)

    res, log = run_tool_with_retry(
        "slow_tool",
        slow_tool,
        _DummyIn(x=1),
        timeout_seconds=0.05,
        max_retries=1,
        base_backoff=0.01,
    )
    assert res is None
    assert log.status == "timeout"
