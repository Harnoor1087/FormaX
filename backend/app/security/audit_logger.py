import hashlib
import json
import os
import sqlite3
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any, Dict, List, Optional

from ..config import settings

GENESIS_HASH = "GENESIS"


class SecurityAuditLogger:
    """
    Persistent, Tamper-Evident Audit Log & Access-Controlled Storage Layer.
    Maintains forensic traceability with SHA-256 hash chaining without logging credentials or raw secrets.
    """

    def __init__(
        self,
        log_file: Optional[str] = None,
        max_memory_entries: int = 200,
        database_path: Optional[str] = None,
    ):
        self.log_file = log_file or settings.AUDIT_LOG_FILE
        self.max_memory_entries = max_memory_entries
        self._memory_ring = deque(maxlen=max_memory_entries)
        self._lock = Lock()
        self._ensure_log_directory()

        # Keep custom log_file unit tests (e.g. test_audit_logger.py) isolated from production SQLite.
        if database_path is not None:
            self._db_path: Optional[Path] = Path(database_path)
        elif log_file is None or log_file == settings.AUDIT_LOG_FILE:
            self._db_path = Path(settings.DATABASE_PATH)
        else:
            self._db_path = None

        if self._db_path is not None:
            self._initialize_db()

    def _ensure_log_directory(self) -> None:
        try:
            log_dir = os.path.dirname(self.log_file)
            if log_dir and not os.path.exists(log_dir):
                os.makedirs(log_dir, exist_ok=True)
        except Exception:
            pass

    def _connect(self) -> sqlite3.Connection:
        assert self._db_path is not None
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self._db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _initialize_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS security_audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    request_id TEXT NOT NULL,
                    client_ip TEXT NOT NULL,
                    decision TEXT NOT NULL,
                    risk_score REAL NOT NULL,
                    detected_signals_json TEXT NOT NULL,
                    sensitive_flags_json TEXT NOT NULL,
                    reason_code TEXT NOT NULL,
                    output_types_json TEXT NOT NULL,
                    source_length INTEGER NOT NULL,
                    prev_hash TEXT NOT NULL,
                    entry_hash TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_security_audit_timestamp
                    ON security_audit_events(id DESC);
                """
            )

    @staticmethod
    def _compute_entry_hash(prev_hash: str, payload: Dict[str, Any]) -> str:
        canonical = json.dumps(
            {
                "prev_hash": prev_hash,
                "timestamp": payload["timestamp"],
                "request_id": payload["request_id"],
                "client_ip": payload["client_ip"],
                "decision": payload["decision"],
                "risk_score": payload["risk_score"],
                "detected_signals": payload["detected_signals"],
                "sensitive_flags": payload["sensitive_flags"],
                "reason_code": payload["reason_code"],
                "output_types": payload["output_types"],
                "source_length": payload["source_length"],
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @staticmethod
    def _row_to_event(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "timestamp": row["timestamp"],
            "request_id": row["request_id"],
            "client_ip": row["client_ip"],
            "decision": row["decision"],
            "risk_score": float(row["risk_score"]),
            "detected_signals": json.loads(row["detected_signals_json"]),
            "sensitive_flags": json.loads(row["sensitive_flags_json"]),
            "reason_code": row["reason_code"],
            "output_types": json.loads(row["output_types_json"]),
            "source_length": int(row["source_length"]),
            "prev_hash": row["prev_hash"],
            "entry_hash": row["entry_hash"],
        }

    def log_event(
        self,
        request_id: str,
        client_ip: str,
        decision: str,
        risk_score: float,
        detected_signals: List[str],
        reason_code: str,
        output_types: List[str],
        source_length: int,
        sensitive_flags: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Records a structured security event with SHA-256 hash chaining.
        Guarantees that no raw secret tokens or API keys are stored.
        """
        event: Dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "request_id": request_id,
            "client_ip": client_ip,
            "decision": decision,
            "risk_score": round(float(risk_score), 2),
            "detected_signals": list(detected_signals or []),
            "sensitive_flags": list(sensitive_flags or []),
            "reason_code": reason_code,
            "output_types": list(output_types or []),
            "source_length": int(source_length),
        }

        with self._lock:
            prev_hash = GENESIS_HASH
            if self._db_path is not None:
                try:
                    with self._connect() as conn:
                        last_row = conn.execute(
                            "SELECT entry_hash FROM security_audit_events ORDER BY id DESC LIMIT 1"
                        ).fetchone()
                        if last_row is not None:
                            prev_hash = last_row["entry_hash"]
                        entry_hash = self._compute_entry_hash(prev_hash, event)
                        event["prev_hash"] = prev_hash
                        event["entry_hash"] = entry_hash
                        cursor = conn.execute(
                            """
                            INSERT INTO security_audit_events (
                                timestamp, request_id, client_ip, decision, risk_score,
                                detected_signals_json, sensitive_flags_json, reason_code,
                                output_types_json, source_length, prev_hash, entry_hash
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                event["timestamp"],
                                event["request_id"],
                                event["client_ip"],
                                event["decision"],
                                event["risk_score"],
                                json.dumps(event["detected_signals"]),
                                json.dumps(event["sensitive_flags"]),
                                event["reason_code"],
                                json.dumps(event["output_types"]),
                                event["source_length"],
                                prev_hash,
                                entry_hash,
                            ),
                        )
                        event["id"] = cursor.lastrowid
                except Exception:
                    event["prev_hash"] = prev_hash
                    event["entry_hash"] = self._compute_entry_hash(prev_hash, event)
            else:
                if self._memory_ring:
                    prev_hash = self._memory_ring[-1].get("entry_hash", GENESIS_HASH)
                event["prev_hash"] = prev_hash
                event["entry_hash"] = self._compute_entry_hash(prev_hash, event)

            self._memory_ring.append(event)

            try:
                with open(self.log_file, "a", encoding="utf-8") as f:
                    f.write(json.dumps(event) + "\n")
            except Exception:
                pass

        return event

    def get_recent_events(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Retrieves recent audit events chronologically (oldest to newest within window)."""
        safe_limit = max(1, min(1000, int(limit)))
        with self._lock:
            if self._db_path is not None:
                try:
                    with self._connect() as conn:
                        rows = conn.execute(
                            "SELECT * FROM security_audit_events ORDER BY id DESC LIMIT ?",
                            (safe_limit,),
                        ).fetchall()
                    return [self._row_to_event(row) for row in reversed(rows)]
                except Exception:
                    pass
            entries = list(self._memory_ring)
        return entries[-safe_limit:]

    def get_export_events(self, limit: int = 1000) -> List[Dict[str, Any]]:
        """Retrieves audit events for authorized CSV/JSON export."""
        return self.get_recent_events(limit=limit)

    def verify_chain(self) -> Dict[str, Any]:
        """Verifies integrity of the SHA-256 hash chain across stored security audit events."""
        with self._lock:
            if self._db_path is not None:
                try:
                    with self._connect() as conn:
                        rows = conn.execute(
                            "SELECT * FROM security_audit_events ORDER BY id ASC"
                        ).fetchall()
                    events = [self._row_to_event(row) for row in rows]
                except Exception:
                    events = list(self._memory_ring)
            else:
                events = list(self._memory_ring)

        expected_prev = GENESIS_HASH
        verified = 0
        broken_at_id: Optional[int] = None
        head_hash = GENESIS_HASH

        for ev in events:
            recomputed = self._compute_entry_hash(expected_prev, ev)
            if ev.get("prev_hash") != expected_prev or ev.get("entry_hash") != recomputed:
                broken_at_id = ev.get("id")
                return {
                    "valid": False,
                    "total_events": len(events),
                    "verified_events": verified,
                    "head_hash": head_hash,
                    "broken_at_id": broken_at_id,
                }
            verified += 1
            expected_prev = ev["entry_hash"]
            head_hash = ev["entry_hash"]

        return {
            "valid": True,
            "total_events": len(events),
            "verified_events": verified,
            "head_hash": head_hash,
            "broken_at_id": None,
        }

    def clear(self) -> None:
        """Clears audit logs (for test isolation)."""
        with self._lock:
            self._memory_ring.clear()
            if self._db_path is not None:
                try:
                    with self._connect() as conn:
                        conn.execute("DELETE FROM security_audit_events")
                except Exception:
                    pass
            if os.path.exists(self.log_file):
                try:
                    os.remove(self.log_file)
                except Exception:
                    pass


audit_logger = SecurityAuditLogger()
