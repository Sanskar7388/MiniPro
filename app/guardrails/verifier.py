"""Hallucination verifier for ClaimDecision citations and faithfulness."""

import json
import re
from typing import Optional

from app.llm.gateway import LLMClient
from app.schemas.claim import PolicyChunk
from app.schemas.decision import ClaimDecision, DecisionType


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def verify_hallucinations(
    decision: ClaimDecision,
    retrieved_chunks: list[PolicyChunk],
    llm_client: Optional[LLMClient] = None,
    faithfulness_threshold: float = 0.80,
) -> ClaimDecision:
    """Verify citations exist in retrieved chunks, quotes are substrings, and compute faithfulness."""
    chunk_map = {c.clause_id: c for c in retrieved_chunks}

    if not decision.cited_clauses:
        score = 0.5
    else:
        valid_count = 0
        for cite in decision.cited_clauses:
            chunk = chunk_map.get(cite.clause_id)
            if chunk is None:
                continue
            if _normalize_ws(cite.quote) in _normalize_ws(chunk.text):
                valid_count += 1
        citation_ratio = valid_count / len(decision.cited_clauses)

        llm_support = 1.0
        if llm_client is not None and valid_count > 0:
            try:
                clauses_ctx = "\n".join(f"[{c.clause_id}] {c.text}" for c in retrieved_chunks)
                reasoning_ctx = "\n".join(decision.reasoning_steps)
                resp_text, _ = llm_client.generate_text(
                    system_prompt="Perform faithfulness claim extraction and support check. Return JSON {\"score\": float}.",
                    user_prompt=f"Reasoning:\n{reasoning_ctx}\n\nClauses:\n{clauses_ctx}",
                )
                parsed = json.loads(resp_text)
                llm_support = float(parsed.get("score", 1.0))
            except Exception:
                llm_support = 0.85 if citation_ratio == 1.0 else 0.5

        score = round(0.6 * citation_ratio + 0.4 * llm_support, 3)

    updated = decision.model_copy(update={"faithfulness_score": score})
    if score < faithfulness_threshold and updated.decision != DecisionType.INVESTIGATE:
        updated = updated.model_copy(
            update={
                "decision": DecisionType.INVESTIGATE,
                "recommended_next_action": (
                    f"Faithfulness score {score:.2f} below {faithfulness_threshold:.2f}; "
                    "human adjuster verification required."
                ),
            }
        )
    return updated
