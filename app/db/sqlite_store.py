"""SQLite store for claim triage records and adjuster audit logs."""

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


class SQLiteStore:
    """Thread-safe SQLite store for claims and audit_log."""

    def __init__(self, db_path: str = "data/claimsense.db") -> None:
        self.db_path = db_path
        self._lock = threading.RLock()
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False, timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS claims (
                    claim_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    job_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    needs_senior_review INTEGER NOT NULL DEFAULT 0,
                    claim_json TEXT NOT NULL,
                    decision_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    claim_id TEXT NOT NULL,
                    tenant_id TEXT NOT NULL,
                    reviewer_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    previous_decision TEXT,
                    final_decision TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def create_claim(self, claim_id: str, tenant_id: str, job_id: str, claim_data: dict[str, Any]) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO claims
                (claim_id, tenant_id, job_id, status, needs_senior_review, claim_json, decision_json, created_at, updated_at)
                VALUES (?, ?, ?, 'QUEUED', 0, ?, NULL, ?, ?)
                """,
                (claim_id, tenant_id, job_id, json.dumps(claim_data), now, now),
            )
            conn.commit()

    def update_claim_result(
        self,
        claim_id: str,
        status: str,
        decision_data: Optional[dict[str, Any]] = None,
        needs_senior_review: bool = False,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE claims
                SET status = ?, decision_json = ?, needs_senior_review = ?, updated_at = ?
                WHERE claim_id = ?
                """,
                (
                    status,
                    json.dumps(decision_data) if decision_data is not None else None,
                    1 if needs_senior_review else 0,
                    now,
                    claim_id,
                ),
            )
            conn.commit()

    def get_claim(self, claim_id: str) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM claims WHERE claim_id = ?", (claim_id,)).fetchone()
        if not row:
            return None
        return self._row_to_dict(row)

    def list_pending(self, tenant_id: Optional[str] = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if tenant_id:
                rows = conn.execute(
                    "SELECT * FROM claims WHERE status IN ('QUEUED', 'PROCESSING', 'AWAITING_REVIEW') AND tenant_id = ? ORDER BY created_at DESC",
                    (tenant_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM claims WHERE status IN ('QUEUED', 'PROCESSING', 'AWAITING_REVIEW') ORDER BY created_at DESC"
                ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def add_audit_log(
        self,
        claim_id: str,
        tenant_id: str,
        reviewer_id: str,
        action: str,
        reason: str,
        previous_decision: Optional[str],
        final_decision: Optional[str],
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO audit_log
                (claim_id, tenant_id, reviewer_id, action, reason, previous_decision, final_decision, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (claim_id, tenant_id, reviewer_id, action, reason, previous_decision, final_decision, now),
            )
            conn.commit()

    def get_audit_logs(self, claim_id: Optional[str] = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if claim_id:
                rows = conn.execute(
                    "SELECT * FROM audit_log WHERE claim_id = ? ORDER BY id DESC", (claim_id,)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]

    def get_metrics(self) -> dict[str, Any]:
        with self._connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM claims").fetchone()[0]
            pending = conn.execute(
                "SELECT COUNT(*) FROM claims WHERE status = 'AWAITING_REVIEW'"
            ).fetchone()[0]
            completed = conn.execute(
                "SELECT COUNT(*) FROM claims WHERE status = 'COMPLETED'"
            ).fetchone()[0]
            senior = conn.execute(
                "SELECT COUNT(*) FROM claims WHERE needs_senior_review = 1"
            ).fetchone()[0]
            audits = conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
        return {
            "total_claims": total,
            "awaiting_review": pending,
            "completed_claims": completed,
            "senior_review_flagged": senior,
            "audit_log_entries": audits,
        }

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "claim_id": row["claim_id"],
            "tenant_id": row["tenant_id"],
            "job_id": row["job_id"],
            "status": row["status"],
            "needs_senior_review": bool(row["needs_senior_review"]),
            "claim": json.loads(row["claim_json"]),
            "decision": json.loads(row["decision_json"]) if row["decision_json"] else None,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
