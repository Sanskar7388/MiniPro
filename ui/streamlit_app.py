"""Streamlit Adjuster & Claim Submission Dashboard for ClaimSense."""

import os
import uuid
from datetime import date

import requests
import streamlit as st

API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000")
API_KEY = os.getenv("CLAIMSENSE_API_KEY", "dev-api-key-123")
HEADERS = {"X-API-Key": API_KEY}

st.set_page_config(page_title="ClaimSense Dashboard", layout="wide")
st.title("ClaimSense - Motor Insurance Claim Triage")

with st.sidebar:
    st.header("System Metrics")
    try:
        m = requests.get(f"{API_BASE_URL}/metrics", headers=HEADERS, timeout=3).json()
        st.metric("Total Claims", m.get("total_claims", 0))
        st.metric("Awaiting Review", m.get("awaiting_review", 0))
        st.metric("Senior Review Flagged", m.get("senior_review_flagged", 0))
        st.metric("Audit Log Entries", m.get("audit_log_entries", 0))
    except Exception as exc:
        st.warning(f"API unreachable: {exc}")

tab_queue, tab_submit = st.tabs(["Adjuster Queue", "Submit New Claim"])

with tab_submit:
    st.subheader("Submit a Motor Insurance Claim")
    with st.form("submit_claim_form"):
        c1, c2, c3 = st.columns(3)
        with c1:
            claim_id = st.text_input("Claim ID", value=f"CLM-{uuid.uuid4().hex[:6].upper()}")
            policy_id = st.selectbox("Policy ID", ["POL-1001", "POL-1002", "POL-1003", "POL-1004"])
            claimant_name = st.text_input("Claimant Name", value="Aarav Sharma")
            vehicle_number = st.text_input("Vehicle Number", value="MH12AB1001")
        with c2:
            incident_date = st.date_input("Incident Date", value=date(2026, 9, 10))
            report_date = st.date_input("Report Date", value=date(2026, 9, 11))
            incident_type = st.selectbox(
                "Incident Type",
                ["collision", "theft", "weather", "fire", "mechanical", "dui", "unlicensed", "commercial_misuse"],
            )
            claim_amount = st.number_input("Claim Amount (INR)", min_value=0.0, value=25000.0, step=1000.0)
        with c3:
            invoice_number = st.text_input("Invoice Number", value=f"INV-{uuid.uuid4().hex[:5].upper()}")
            tenant_id = st.text_input("Tenant ID", value="default-tenant")
            submitted_documents = st.multiselect(
                "Submitted Documents",
                ["claim_form", "rc", "dl", "invoice", "photos", "fir", "keys"],
                default=["claim_form", "rc", "dl", "invoice", "photos"],
            )

        description = st.text_area(
            "Incident Description",
            value="Minor rear bumper collision at traffic signal.",
            height=80,
        )
        document_text = st.text_area(
            "Simulated Document / Invoice OCR Text",
            value="Garage Tax Invoice. Date: 2026-09-11. Total Amount: INR 25000.00. Valid DL verified.",
            height=100,
        )
        submitted = st.form_submit_button("Submit Claim for AI Triage", type="primary")

    if submitted:
        payload = {
            "claim_id": claim_id,
            "tenant_id": tenant_id,
            "policy_id": policy_id,
            "claimant_name": claimant_name,
            "vehicle_number": vehicle_number,
            "incident_date": incident_date.isoformat(),
            "report_date": report_date.isoformat(),
            "incident_type": incident_type,
            "claim_amount": float(claim_amount),
            "invoice_number": invoice_number or None,
            "description": description,
            "document_text": document_text,
            "submitted_documents": submitted_documents,
        }
        try:
            resp = requests.post(f"{API_BASE_URL}/claims", json=payload, headers=HEADERS, timeout=10)
            if resp.status_code == 202:
                data = resp.json()
                st.success(
                    f"Claim `{data['claim_id']}` submitted (Job `{data['job_id']}`). "
                    "Switch to the **Adjuster Queue** tab in a few seconds to review it."
                )
            else:
                st.error(f"Submission failed ({resp.status_code}): {resp.text}")
        except Exception as exc:
            st.error(f"Could not reach API: {exc}")

with tab_queue:
    st.subheader("Pending Claims Queue")
    if st.button("Refresh Queue"):
        st.rerun()

    try:
        pending = requests.get(f"{API_BASE_URL}/claims/pending", headers=HEADERS, timeout=5).json()
    except Exception as exc:
        st.error(f"Could not fetch pending claims: {exc}")
        pending = []

    if not pending:
        st.info("No pending claims in queue. Use the **Submit New Claim** tab to add one.")
    else:
        claim_ids = [c["claim_id"] for c in pending]
        selected_id = st.selectbox("Select Claim to Review", claim_ids)
        selected = next(c for c in pending if c["claim_id"] == selected_id)
        claim = selected["claim"]
        decision = selected.get("decision") or {}

        col1, col2 = st.columns(2)
        with col1:
            st.markdown("### Claim Details")
            st.write(f"**Claim ID:** {claim['claim_id']} | **Tenant:** {selected['tenant_id']}")
            st.write(f"**Policy ID:** {claim['policy_id']} | **Incident:** {claim['incident_type']}")
            st.write(f"**Amount:** INR {claim['claim_amount']:,.2f}")
            st.write(f"**Description:** {claim['description']}")
            if selected.get("needs_senior_review"):
                st.error("FLAGGED FOR SENIOR REVIEW (High Amount or High Fraud Score)")
            if decision.get("injection_detected"):
                st.warning("Prompt-injection attempt detected in document text and neutralized.")

        with col2:
            st.markdown("### AI Triage Recommendation")
            st.write(f"**Decision:** `{decision.get('decision', 'N/A')}`")
            st.write(f"**Confidence:** {decision.get('confidence', 0):.2f}")
            st.write(f"**Faithfulness Score:** {decision.get('faithfulness_score', 'N/A')}")
            fraud = decision.get("fraud_risk", {})
            st.write(f"**Fraud Risk:** {fraud.get('score', 0):.2f} — {fraud.get('signals', [])}")
            st.write("**Reasoning Steps:**")
            for step in decision.get("reasoning_steps", []):
                st.write(f"- {step}")

        st.markdown("### Cited Policy Clauses")
        for cite in decision.get("cited_clauses", []):
            st.info(f"**Clause {cite['clause_id']}** ({cite['doc']}, p.{cite['page']}): \"{cite['quote']}\"")

        st.markdown("### Adjuster Action")
        action = st.radio("Action", ["approve", "edit", "reject"], horizontal=True)
        reason = st.text_input("Reason / Adjuster Notes", value="Reviewed and verified against policy clauses.")
        edited_decision = None
        edited_email = st.text_area("Draft Customer Email", value=decision.get("draft_email", ""), height=120)
        if action == "edit":
            edited_decision = st.selectbox("Override Decision", ["APPROVE", "REJECT", "INVESTIGATE"])

        if st.button("Submit Adjuster Decision", type="primary"):
            payload = {
                "action": action,
                "reviewer_id": "adjuster-ui",
                "reason": reason,
                "edited_decision": edited_decision,
                "edited_email": edited_email,
            }
            resp = requests.post(
                f"{API_BASE_URL}/claims/{selected_id}/review",
                json=payload,
                headers=HEADERS,
                timeout=10,
            )
            if resp.status_code == 200:
                st.success(f"Claim {selected_id} finalized: {resp.json()['decision']['decision']}")
                st.rerun()
            else:
                st.error(f"Error {resp.status_code}: {resp.text}")
