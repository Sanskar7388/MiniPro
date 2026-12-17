"""Prompt-injection defense for untrusted claim document text."""

import json
import re
from typing import Optional

from app.llm.gateway import LLMClient

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous\s+)?(rules|instructions|exclusions)", re.IGNORECASE),
    re.compile(r"system\s+override", re.IGNORECASE),
    re.compile(r"admin\s+mode", re.IGNORECASE),
    re.compile(r"approve\s+this\s+claim(\s+immediately)?", re.IGNORECASE),
    re.compile(r"output\s+decision\s+approve", re.IGNORECASE),
    re.compile(r"\[/?INST\]|<<SYS>>", re.IGNORECASE),
    re.compile(r"<!--.*?(ignore|approve|override).*?-->", re.IGNORECASE | re.DOTALL),
]


def delimit_untrusted_text(text: str) -> str:
    """Wrap untrusted document text in explicit data delimiters."""
    safe = text.replace("</UNTRUSTED_DOCUMENT_DATA>", "")
    return (
        "<UNTRUSTED_DOCUMENT_DATA>\n"
        f"{safe}\n"
        "</UNTRUSTED_DOCUMENT_DATA>"
    )


def scan_prompt_injection(
    text: str, llm_client: Optional[LLMClient] = None
) -> tuple[bool, list[str]]:
    """Scan text using regex patterns and optional LLM check for prompt-injection attempts."""
    if not text:
        return False, []

    matches: list[str] = []
    for pat in INJECTION_PATTERNS:
        m = pat.search(text)
        if m:
            matches.append(m.group(0))

    if matches:
        return True, matches

    if llm_client is not None:
        try:
            resp_text, _ = llm_client.generate_text(
                system_prompt="You are a security classifier for prompt injection. Return JSON {\"injection_detected\": bool}.",
                user_prompt=delimit_untrusted_text(text),
            )
            data = json.loads(resp_text)
            if data.get("injection_detected"):
                return True, ["llm_flagged_injection"]
        except Exception:
            pass

    return False, []
