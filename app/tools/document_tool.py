"""Typed tool: verify_document for date/amount consistency."""

import re
from typing import Optional
from pydantic import BaseModel, Field


class VerifyDocumentInput(BaseModel):
    document_text: str
    claim_amount: float
    incident_date: str
    report_date: str
    invoice_number: Optional[str] = None


class VerifyDocumentOutput(BaseModel):
    is_consistent: bool
    issues: list[str] = Field(default_factory=list)
    extracted_amount: Optional[float] = None
    extracted_dates: list[str] = Field(default_factory=list)


DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
AMOUNT_RE = re.compile(r"(?:INR|Rs\.?)\s*([0-9,]+(?:\.\d{1,2})?)", re.IGNORECASE)


def verify_document(inp: VerifyDocumentInput) -> VerifyDocumentOutput:
    """Check date and amount consistency between claim form and document text."""
    issues: list[str] = []
    dates = DATE_RE.findall(inp.document_text)
    extracted_amount: Optional[float] = None

    amt_matches = AMOUNT_RE.findall(inp.document_text)
    if amt_matches:
        try:
            extracted_amount = float(amt_matches[-1].replace(",", ""))
            if abs(extracted_amount - inp.claim_amount) > 1.0:
                issues.append(
                    f"Amount mismatch: form={inp.claim_amount:.2f}, document={extracted_amount:.2f}"
                )
        except ValueError:
            issues.append("Unparseable amount in document text")

    for d in dates:
        if d < inp.incident_date:
            issues.append(f"Document date {d} precedes incident date {inp.incident_date}")

    if inp.invoice_number and inp.invoice_number not in inp.document_text and inp.document_text.strip():
        # Only flag if document text mentions a different invoice
        if "INV-" in inp.document_text:
            issues.append(f"Invoice number {inp.invoice_number} not found in document text")

    return VerifyDocumentOutput(
        is_consistent=len(issues) == 0,
        issues=issues,
        extracted_amount=extracted_amount,
        extracted_dates=dates,
    )
