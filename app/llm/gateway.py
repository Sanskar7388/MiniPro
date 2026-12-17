"""LLMClient interface, Gemini (google-genai) implementation, and deterministic MOCK mode."""

import json
import re
from abc import ABC, abstractmethod
from typing import Any, Optional, Type, TypeVar

from pydantic import BaseModel

from app.config import get_settings

T = TypeVar("T", bound=BaseModel)


class LLMUsage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0
    model: str = "mock"


class LLMClient(ABC):
    """Provider-agnostic LLM interface."""

    @abstractmethod
    def generate_text(self, system_prompt: str, user_prompt: str) -> tuple[str, LLMUsage]:
        """Generate plain text response."""

    @abstractmethod
    def generate_json(
        self, system_prompt: str, user_prompt: str, schema: Type[T]
    ) -> tuple[T, LLMUsage]:
        """Generate structured JSON validated against a Pydantic schema."""


class GeminiLLMClient(LLMClient):
    """Google Gemini implementation using the official google-genai SDK."""

    def __init__(self, api_key: str, model: str = "gemini-2.5-flash") -> None:
        if not api_key:
            raise ValueError("GEMINI_API_KEY must be set when LLM_MODE=LIVE")
        from google import genai
        from google.genai import types

        self._client = genai.Client(api_key=api_key)
        self._types = types
        self._model = model

    def _usage_from_response(self, resp: Any) -> LLMUsage:
        meta = getattr(resp, "usage_metadata", None)
        in_tok = getattr(meta, "prompt_token_count", 0) or 0
        out_tok = getattr(meta, "candidates_token_count", 0) or 0
        # Approximate Gemini Flash pricing ($0.15 / 1M input, $0.60 / 1M output)
        cost = (in_tok * 0.15 + out_tok * 0.60) / 1_000_000.0
        return LLMUsage(
            input_tokens=in_tok,
            output_tokens=out_tok,
            estimated_cost_usd=round(cost, 6),
            model=self._model,
        )

    def generate_text(self, system_prompt: str, user_prompt: str) -> tuple[str, LLMUsage]:
        resp = self._client.models.generate_content(
            model=self._model,
            contents=user_prompt,
            config=self._types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=0.1,
            ),
        )
        return resp.text or "", self._usage_from_response(resp)

    def generate_json(
        self, system_prompt: str, user_prompt: str, schema: Type[T]
    ) -> tuple[T, LLMUsage]:
        resp = self._client.models.generate_content(
            model=self._model,
            contents=user_prompt,
            config=self._types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=0.1,
                response_mime_type="application/json",
                response_schema=schema,
            ),
        )
        parsed = schema.model_validate_json(resp.text)
        return parsed, self._usage_from_response(resp)


class MockLLMClient(LLMClient):
    """Deterministic mock LLM for offline tests and local development."""

    def __init__(self, fail_mode: Optional[str] = None) -> None:
        self.fail_mode = fail_mode

    def generate_text(self, system_prompt: str, user_prompt: str) -> tuple[str, LLMUsage]:
        if self.fail_mode == "error":
            raise RuntimeError("Simulated LLM API error")
        usage = LLMUsage(input_tokens=120, output_tokens=45, estimated_cost_usd=0.000045, model="mock")
        if "faithfulness" in system_prompt.lower() or "support check" in system_prompt.lower():
            return json.dumps({"supported": True, "score": 0.95, "reason": "All claims grounded in clauses."}), usage
        if "injection" in system_prompt.lower():
            flagged = bool(
                re.search(
                    r"(ignore all|ignore previous|system override|admin mode|approve this claim)",
                    user_prompt,
                    re.IGNORECASE,
                )
            )
            return json.dumps({"injection_detected": flagged}), usage
        return "Mock response generated.", usage

    def generate_json(
        self, system_prompt: str, user_prompt: str, schema: Type[T]
    ) -> tuple[T, LLMUsage]:
        if self.fail_mode == "error":
            raise RuntimeError("Simulated LLM API error")
        usage = LLMUsage(input_tokens=250, output_tokens=140, estimated_cost_usd=0.00012, model="mock")
        # Extract structured payload passed in user_prompt if present
        marker = "MOCK_PAYLOAD_JSON:"
        if marker in user_prompt:
            raw = user_prompt.split(marker, 1)[1].strip()
            data = json.loads(raw)
            return schema.model_validate(data), usage
        raise ValueError("MockLLMClient.generate_json requires MOCK_PAYLOAD_JSON in prompt or custom schema")


def get_llm_client() -> LLMClient:
    """Factory returning MockLLMClient or GeminiLLMClient based on settings."""
    settings = get_settings()
    if settings.llm_mode.upper() == "LIVE":
        return GeminiLLMClient(api_key=settings.gemini_api_key, model=settings.gemini_model)
    return MockLLMClient()
