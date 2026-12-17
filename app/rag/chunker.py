"""Clause-aware policy document chunker."""

import re
from pathlib import Path
from app.schemas.claim import PolicyChunk

SECTION_RE = re.compile(r"^##\s+(.+)$")
CLAUSE_RE = re.compile(r"^###\s+Clause\s+(\d+\.\d+):\s*(.+)$")


def parse_policy_markdown(text: str, doc_name: str, clauses_per_page: int = 4) -> list[PolicyChunk]:
    """Split a policy markdown document into one chunk per numbered clause."""
    chunks: list[PolicyChunk] = []
    current_section = "General"
    current_clause_id: str | None = None
    current_title = ""
    body_lines: list[str] = []

    def flush() -> None:
        if current_clause_id is None:
            return
        idx = len(chunks)
        page = (idx // clauses_per_page) + 1
        body = "\n".join(line for line in body_lines if line.strip()).strip()
        full_text = f"Clause {current_clause_id}: {current_title}\n{body}".strip()
        chunks.append(
            PolicyChunk(
                clause_id=current_clause_id,
                title=current_title,
                section=current_section,
                doc=doc_name,
                page=page,
                text=full_text,
            )
        )

    for raw_line in text.splitlines():
        line = raw_line.strip()
        sec_match = SECTION_RE.match(line)
        if sec_match:
            flush()
            current_clause_id = None
            body_lines = []
            current_section = sec_match.group(1).strip()
            continue

        clause_match = CLAUSE_RE.match(line)
        if clause_match:
            flush()
            current_clause_id = clause_match.group(1).strip()
            current_title = clause_match.group(2).strip()
            body_lines = []
            continue

        if current_clause_id is not None:
            body_lines.append(line)

    flush()
    return chunks


def load_policy_chunks(policy_dir: str | Path) -> list[PolicyChunk]:
    """Load and chunk all markdown policy files in policy_dir."""
    directory = Path(policy_dir)
    all_chunks: list[PolicyChunk] = []
    for md_file in sorted(directory.glob("*.md")):
        content = md_file.read_text(encoding="utf-8")
        all_chunks.extend(parse_policy_markdown(content, doc_name=md_file.name))
    return all_chunks
