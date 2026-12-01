import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from ..config import settings
from ..schemas.context import StructuredContext
from ..schemas.response import GenerateOutputItem, OutputValidation


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class GenerationStore:
    def __init__(self, database_path: Optional[str] = None):
        self.database_path = Path(database_path or settings.DATABASE_PATH)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS generations (
                    id TEXT PRIMARY KEY,
                    request_id TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL,
                    source_text TEXT NOT NULL,
                    context_json TEXT NOT NULL,
                    validation_json TEXT NOT NULL,
                    generation_mode TEXT NOT NULL DEFAULT 'template',
                    created_by_user_id TEXT,
                    created_by_username TEXT,
                    created_by_token_id TEXT
                );
                CREATE TABLE IF NOT EXISTS generation_outputs (
                    id TEXT PRIMARY KEY,
                    generation_id TEXT NOT NULL REFERENCES generations(id) ON DELETE CASCADE,
                    output_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    key_points_json TEXT NOT NULL,
                    body TEXT NOT NULL,
                    validation_json TEXT NOT NULL,
                    generation_mode TEXT,
                    review_status TEXT NOT NULL DEFAULT 'draft',
                    review_note TEXT,
                    reviewed_by_user_id TEXT,
                    reviewed_by_username TEXT,
                    previous_version_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    approved_at TEXT,
                    approved_by_user_id TEXT,
                    export_count INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS generation_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    generation_id TEXT NOT NULL REFERENCES generations(id) ON DELETE CASCADE,
                    output_id TEXT REFERENCES generation_outputs(id) ON DELETE SET NULL,
                    action TEXT NOT NULL,
                    detail TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS video_jobs (
                    id TEXT PRIMARY KEY,
                    output_id TEXT NOT NULL REFERENCES generation_outputs(id) ON DELETE CASCADE,
                    output_updated_at TEXT NOT NULL,
                    operation_name TEXT,
                    status TEXT NOT NULL CHECK (
                        status IN ('starting', 'processing', 'downloading', 'completed', 'failed', 'stale')
                    ),
                    file_path TEXT,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_generations_created_at
                    ON generations(created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_generation_outputs_generation
                    ON generation_outputs(generation_id);
                CREATE INDEX IF NOT EXISTS idx_video_jobs_output
                    ON video_jobs(output_id, created_at DESC);
                CREATE UNIQUE INDEX IF NOT EXISTS idx_video_jobs_active_output
                    ON video_jobs(output_id)
                    WHERE status IN ('starting', 'processing', 'downloading', 'completed');
                """
            )
            generation_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(generations)")
            }
            if "generation_mode" not in generation_columns:
                connection.execute(
                    "ALTER TABLE generations ADD COLUMN generation_mode TEXT NOT NULL DEFAULT 'template'"
                )
            if "created_by_user_id" not in generation_columns:
                connection.execute("ALTER TABLE generations ADD COLUMN created_by_user_id TEXT")
            if "created_by_username" not in generation_columns:
                connection.execute("ALTER TABLE generations ADD COLUMN created_by_username TEXT")
            if "created_by_token_id" not in generation_columns:
                connection.execute("ALTER TABLE generations ADD COLUMN created_by_token_id TEXT")

            output_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(generation_outputs)")
            }
            if "generation_mode" not in output_columns:
                connection.execute("ALTER TABLE generation_outputs ADD COLUMN generation_mode TEXT")
            if "approved_by_user_id" not in output_columns:
                connection.execute("ALTER TABLE generation_outputs ADD COLUMN approved_by_user_id TEXT")
            if "review_note" not in output_columns:
                connection.execute("ALTER TABLE generation_outputs ADD COLUMN review_note TEXT")
            if "reviewed_by_user_id" not in output_columns:
                connection.execute("ALTER TABLE generation_outputs ADD COLUMN reviewed_by_user_id TEXT")
            if "reviewed_by_username" not in output_columns:
                connection.execute("ALTER TABLE generation_outputs ADD COLUMN reviewed_by_username TEXT")
            if "previous_version_json" not in output_columns:
                connection.execute("ALTER TABLE generation_outputs ADD COLUMN previous_version_json TEXT")

            event_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(generation_events)")
            }
            if "detail" not in event_columns:
                connection.execute("ALTER TABLE generation_events ADD COLUMN detail TEXT")

            connection.execute(
                """UPDATE video_jobs SET status = 'failed',
                   error = 'The server restarted before video generation was submitted.',
                   updated_at = ? WHERE status = 'starting'""",
                (_utc_now(),),
            )
            connection.execute(
                """UPDATE video_jobs SET status = 'processing', updated_at = ?
                   WHERE status = 'downloading'""",
                (_utc_now(),),
            )

    @staticmethod
    def _decode_output(row: sqlite3.Row) -> Dict[str, Any]:
        keys = set(row.keys())
        raw_prev = row["previous_version_json"] if "previous_version_json" in keys else None
        return {
            "output_id": row["id"],
            "generation_id": row["generation_id"],
            "output_type": row["output_type"],
            "title": row["title"],
            "summary": row["summary"],
            "key_points": json.loads(row["key_points_json"]),
            "body": row["body"],
            "generation_mode": row["generation_mode"],
            "validation": json.loads(row["validation_json"]),
            "review_status": row["review_status"],
            "review_note": row["review_note"] if "review_note" in keys else None,
            "reviewed_by_user_id": row["reviewed_by_user_id"] if "reviewed_by_user_id" in keys else None,
            "reviewed_by_username": row["reviewed_by_username"] if "reviewed_by_username" in keys else None,
            "previous_version": json.loads(raw_prev) if raw_prev else None,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "approved_at": row["approved_at"],
            "approved_by_user_id": row["approved_by_user_id"],
            "export_count": row["export_count"],
        }

    def create_generation(
        self,
        request_id: str,
        context: StructuredContext,
        validation: OutputValidation,
        outputs: Sequence[GenerateOutputItem],
        generation_mode: str = "template",
        created_by_user_id: Optional[str] = None,
        created_by_username: Optional[str] = None,
        created_by_token_id: Optional[str] = None,
    ) -> tuple[str, List[GenerateOutputItem]]:
        generation_id = str(uuid.uuid4())
        created_at = _utc_now()
        saved_outputs: List[GenerateOutputItem] = []

        with self._connect() as connection:
            connection.execute(
                """INSERT INTO generations
                   (id, request_id, created_at, source_text, context_json, validation_json,
                    generation_mode, created_by_user_id, created_by_username, created_by_token_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    generation_id,
                    request_id,
                    created_at,
                    context.source_text,
                    context.model_dump_json(),
                    validation.model_dump_json(),
                    generation_mode,
                    created_by_user_id,
                    created_by_username,
                    created_by_token_id,
                ),
            )
            for output in outputs:
                output_id = str(uuid.uuid4())
                item = output.model_copy(update={"output_id": output_id, "review_status": "draft"})
                connection.execute(
                    """INSERT INTO generation_outputs
                       (id, generation_id, output_type, title, summary, key_points_json, body,
                        validation_json, generation_mode, review_status, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?)""",
                    (
                        output_id,
                        generation_id,
                        item.output_type,
                        item.title,
                        item.summary,
                        json.dumps(item.key_points, ensure_ascii=False),
                        item.body,
                        item.validation.model_dump_json() if item.validation else "{}",
                        item.generation_mode or generation_mode,
                        created_at,
                        created_at,
                    ),
                )
                saved_outputs.append(item)
            connection.execute(
                "INSERT INTO generation_events (generation_id, action, created_at) VALUES (?, ?, ?)",
                (generation_id, "generated", created_at),
            )

        return generation_id, saved_outputs

    def list_generations(
        self,
        limit: int = 50,
        offset: int = 0,
        *,
        owner_user_id: Optional[str] = None,
        owner_token_id: Optional[str] = None,
        restrict_to_owner: bool = False,
        review_status: Optional[str] = None,
        search: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        query = """SELECT g.id, g.request_id, g.created_at, g.context_json, g.validation_json, g.generation_mode,
                          g.created_by_user_id, g.created_by_username, g.created_by_token_id,
                          COUNT(o.id) AS output_count,
                          SUM(CASE WHEN o.review_status = 'draft' THEN 1 ELSE 0 END) AS draft_count,
                          SUM(CASE WHEN o.review_status = 'changes_requested' THEN 1 ELSE 0 END) AS changes_requested_count,
                          SUM(CASE WHEN o.review_status = 'approved' THEN 1 ELSE 0 END) AS approved_count,
                          SUM(CASE WHEN o.review_status = 'rejected' THEN 1 ELSE 0 END) AS rejected_count
                   FROM generations g
                   LEFT JOIN generation_outputs o ON o.generation_id = g.id"""
        where_clauses: List[str] = []
        params: List[Any] = []

        if restrict_to_owner:
            if owner_user_id:
                where_clauses.append("g.created_by_user_id = ?")
                params.append(owner_user_id)
            elif owner_token_id:
                where_clauses.append("g.created_by_token_id = ?")
                params.append(owner_token_id)
            else:
                where_clauses.append("g.created_by_user_id IS NULL AND g.created_by_token_id IS NULL")

        if search and search.strip():
            like = f"%{search.strip()}%"
            where_clauses.append("(g.request_id LIKE ? OR g.context_json LIKE ? OR COALESCE(g.created_by_username, '') LIKE ?)")
            params.extend([like, like, like])

        if where_clauses:
            query += " WHERE " + " AND ".join(where_clauses)

        query += " GROUP BY g.id"

        normalized_status = (review_status or "").strip().lower()
        if normalized_status in {"pending", "draft"}:
            query += " HAVING SUM(CASE WHEN o.review_status = 'draft' THEN 1 ELSE 0 END) > 0"
        elif normalized_status == "changes_requested":
            query += " HAVING SUM(CASE WHEN o.review_status = 'changes_requested' THEN 1 ELSE 0 END) > 0"
        elif normalized_status == "approved":
            query += " HAVING SUM(CASE WHEN o.review_status = 'approved' THEN 1 ELSE 0 END) > 0"
        elif normalized_status == "rejected":
            query += " HAVING SUM(CASE WHEN o.review_status = 'rejected' THEN 1 ELSE 0 END) > 0"

        query += " ORDER BY g.created_at DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        with self._connect() as connection:
            rows = connection.execute(query, params).fetchall()

        items: List[Dict[str, Any]] = []
        for row in rows:
            topic = ""
            try:
                ctx = json.loads(row["context_json"])
                topic = ctx.get("topic") or ""
            except Exception:
                topic = ""
            items.append(
                {
                    "generation_id": row["id"],
                    "request_id": row["request_id"],
                    "created_at": row["created_at"],
                    "topic": topic,
                    "validation": json.loads(row["validation_json"]),
                    "generation_mode": row["generation_mode"],
                    "created_by_user_id": row["created_by_user_id"],
                    "created_by_username": row["created_by_username"],
                    "output_count": row["output_count"],
                    "draft_count": row["draft_count"] or 0,
                    "changes_requested_count": row["changes_requested_count"] or 0,
                    "approved_count": row["approved_count"] or 0,
                    "rejected_count": row["rejected_count"] or 0,
                }
            )
        return items

    def get_queue_summary(
        self,
        *,
        owner_user_id: Optional[str] = None,
        owner_token_id: Optional[str] = None,
        restrict_to_owner: bool = False,
    ) -> Dict[str, int]:
        query = """SELECT
                       COUNT(DISTINCT g.id) AS total_generations,
                       SUM(CASE WHEN o.review_status = 'draft' THEN 1 ELSE 0 END) AS pending_review_outputs,
                       SUM(CASE WHEN o.review_status = 'changes_requested' THEN 1 ELSE 0 END) AS changes_requested_outputs,
                       SUM(CASE WHEN o.review_status = 'approved' THEN 1 ELSE 0 END) AS approved_outputs,
                       SUM(CASE WHEN o.review_status = 'rejected' THEN 1 ELSE 0 END) AS rejected_outputs
                   FROM generations g
                   LEFT JOIN generation_outputs o ON o.generation_id = g.id"""
        params: List[Any] = []
        if restrict_to_owner:
            if owner_user_id:
                query += " WHERE g.created_by_user_id = ?"
                params.append(owner_user_id)
            elif owner_token_id:
                query += " WHERE g.created_by_token_id = ?"
                params.append(owner_token_id)
            else:
                query += " WHERE g.created_by_user_id IS NULL AND g.created_by_token_id IS NULL"

        with self._connect() as connection:
            row = connection.execute(query, params).fetchone()
        return {
            "total_generations": int(row["total_generations"] or 0) if row else 0,
            "pending_review_outputs": int(row["pending_review_outputs"] or 0) if row else 0,
            "changes_requested_outputs": int(row["changes_requested_outputs"] or 0) if row else 0,
            "approved_outputs": int(row["approved_outputs"] or 0) if row else 0,
            "rejected_outputs": int(row["rejected_outputs"] or 0) if row else 0,
        }

    def get_generation(self, generation_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as connection:
            generation = connection.execute(
                "SELECT * FROM generations WHERE id = ?", (generation_id,)
            ).fetchone()
            if generation is None:
                return None
            output_rows = connection.execute(
                "SELECT * FROM generation_outputs WHERE generation_id = ? ORDER BY created_at, id",
                (generation_id,),
            ).fetchall()
            event_rows = connection.execute(
                """SELECT output_id, action, detail, created_at FROM generation_events
                   WHERE generation_id = ? ORDER BY id""",
                (generation_id,),
            ).fetchall()
        return {
            "generation_id": generation["id"],
            "request_id": generation["request_id"],
            "created_at": generation["created_at"],
            "source_text": generation["source_text"],
            "context": json.loads(generation["context_json"]),
            "validation": json.loads(generation["validation_json"]),
            "generation_mode": generation["generation_mode"],
            "created_by_user_id": generation["created_by_user_id"],
            "created_by_username": generation["created_by_username"],
            "created_by_token_id": generation["created_by_token_id"],
            "outputs": [self._decode_output(row) for row in output_rows],
            "events": [
                {
                    "output_id": row["output_id"],
                    "action": row["action"],
                    "detail": row["detail"],
                    "created_at": row["created_at"],
                }
                for row in event_rows
            ],
        }

    def get_output(self, output_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM generation_outputs WHERE id = ?", (output_id,)
            ).fetchone()
        return self._decode_output(row) if row else None

    def update_output(
        self,
        output_id: str,
        output: GenerateOutputItem,
        validation: OutputValidation,
        *,
        editor_username: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        now = _utc_now()
        with self._connect() as connection:
            row = connection.execute(
                """SELECT generation_id, title, summary, key_points_json, body, review_status, updated_at
                   FROM generation_outputs WHERE id = ?""",
                (output_id,),
            ).fetchone()
            if row is None:
                return None
            previous_snapshot = json.dumps(
                {
                    "title": row["title"],
                    "summary": row["summary"],
                    "key_points": json.loads(row["key_points_json"]),
                    "body": row["body"],
                    "review_status": row["review_status"],
                    "updated_at": row["updated_at"],
                },
                ensure_ascii=False,
            )
            connection.execute(
                """UPDATE generation_outputs
                   SET title = ?, summary = ?, key_points_json = ?, body = ?,
                       validation_json = ?, review_status = 'draft', review_note = NULL,
                       approved_at = NULL, approved_by_user_id = NULL,
                       previous_version_json = ?, updated_at = ?
                   WHERE id = ?""",
                (
                    output.title,
                    output.summary,
                    json.dumps(output.key_points, ensure_ascii=False),
                    output.body,
                    validation.model_dump_json(),
                    previous_snapshot,
                    now,
                    output_id,
                ),
            )
            connection.execute(
                """UPDATE video_jobs SET status = 'stale',
                   error = 'The approved video brief changed; approve it again before rendering.',
                   updated_at = ?
                   WHERE output_id = ? AND status IN ('starting', 'processing', 'downloading', 'completed')""",
                (now, output_id),
            )
            detail = f"Edited by @{editor_username}" if editor_username else None
            connection.execute(
                """INSERT INTO generation_events
                   (generation_id, output_id, action, detail, created_at) VALUES (?, ?, 'edited', ?, ?)""",
                (row["generation_id"], output_id, detail, now),
            )
        return self.get_output(output_id)

    def approve_output(
        self,
        output_id: str,
        approved_by_user_id: Optional[str] = None,
        approved_by_username: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        now = _utc_now()
        with self._connect() as connection:
            row = connection.execute(
                "SELECT generation_id FROM generation_outputs WHERE id = ?", (output_id,)
            ).fetchone()
            if row is None:
                return None
            connection.execute(
                """UPDATE generation_outputs
                   SET review_status = 'approved', review_note = NULL,
                       approved_at = ?, approved_by_user_id = ?,
                       reviewed_by_user_id = ?, reviewed_by_username = ?, updated_at = ?
                   WHERE id = ?""",
                (now, approved_by_user_id, approved_by_user_id, approved_by_username, now, output_id),
            )
            detail = f"Approved by @{approved_by_username}" if approved_by_username else None
            connection.execute(
                """INSERT INTO generation_events
                   (generation_id, output_id, action, detail, created_at) VALUES (?, ?, 'approved', ?, ?)""",
                (row["generation_id"], output_id, detail, now),
            )
        return self.get_output(output_id)

    def _set_review_outcome(
        self,
        output_id: str,
        review_status: str,
        note: str,
        reviewer_user_id: Optional[str] = None,
        reviewer_username: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        now = _utc_now()
        cleaned_note = note.strip()
        with self._connect() as connection:
            row = connection.execute(
                "SELECT generation_id FROM generation_outputs WHERE id = ?", (output_id,)
            ).fetchone()
            if row is None:
                return None
            connection.execute(
                """UPDATE generation_outputs
                   SET review_status = ?, review_note = ?, approved_at = NULL, approved_by_user_id = NULL,
                       reviewed_by_user_id = ?, reviewed_by_username = ?, updated_at = ?
                   WHERE id = ?""",
                (review_status, cleaned_note, reviewer_user_id, reviewer_username, now, output_id),
            )
            connection.execute(
                """UPDATE video_jobs SET status = 'stale',
                   error = 'Review status changed; approve the draft before rendering video.',
                   updated_at = ?
                   WHERE output_id = ? AND status IN ('starting', 'processing', 'downloading', 'completed')""",
                (now, output_id),
            )
            connection.execute(
                """INSERT INTO generation_events
                   (generation_id, output_id, action, detail, created_at) VALUES (?, ?, ?, ?, ?)""",
                (row["generation_id"], output_id, review_status, cleaned_note, now),
            )
        return self.get_output(output_id)

    def request_changes(
        self,
        output_id: str,
        note: str,
        reviewer_user_id: Optional[str] = None,
        reviewer_username: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        return self._set_review_outcome(
            output_id,
            "changes_requested",
            note,
            reviewer_user_id=reviewer_user_id,
            reviewer_username=reviewer_username,
        )

    def reject_output(
        self,
        output_id: str,
        note: str,
        reviewer_user_id: Optional[str] = None,
        reviewer_username: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        return self._set_review_outcome(
            output_id,
            "rejected",
            note,
            reviewer_user_id=reviewer_user_id,
            reviewer_username=reviewer_username,
        )

    def record_export(self, output_id: str) -> Optional[Dict[str, Any]]:
        now = _utc_now()
        with self._connect() as connection:
            row = connection.execute(
                "SELECT generation_id FROM generation_outputs WHERE id = ? AND review_status = 'approved'",
                (output_id,),
            ).fetchone()
            if row is None:
                return None
            connection.execute(
                """UPDATE generation_outputs
                   SET export_count = export_count + 1, updated_at = ? WHERE id = ?""",
                (now, output_id),
            )
            connection.execute(
                """INSERT INTO generation_events
                   (generation_id, output_id, action, created_at) VALUES (?, ?, 'exported', ?)""",
                (row["generation_id"], output_id, now),
            )
        return self.get_output(output_id)

    @staticmethod
    def _decode_video_job(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "video_job_id": row["id"],
            "output_id": row["output_id"],
            "output_updated_at": row["output_updated_at"],
            "operation_name": row["operation_name"],
            "status": row["status"],
            "file_path": row["file_path"],
            "error": row["error"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def create_video_job(self, output_id: str, output_updated_at: str) -> Dict[str, Any]:
        video_job_id = str(uuid.uuid4())
        now = _utc_now()
        with self._connect() as connection:
            connection.execute(
                """INSERT INTO video_jobs
                   (id, output_id, output_updated_at, status, created_at, updated_at)
                   VALUES (?, ?, ?, 'starting', ?, ?)""",
                (video_job_id, output_id, output_updated_at, now, now),
            )
            row = connection.execute(
                "SELECT * FROM video_jobs WHERE id = ?", (video_job_id,)
            ).fetchone()
        return self._decode_video_job(row)

    def get_video_job(self, video_job_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM video_jobs WHERE id = ?", (video_job_id,)
            ).fetchone()
        return self._decode_video_job(row) if row else None

    def get_video_job_for_output(self, output_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as connection:
            row = connection.execute(
                """SELECT * FROM video_jobs WHERE output_id = ?
                   ORDER BY created_at DESC, id DESC LIMIT 1""",
                (output_id,),
            ).fetchone()
        return self._decode_video_job(row) if row else None

    def submit_video_job(self, video_job_id: str, operation_name: str) -> Optional[Dict[str, Any]]:
        now = _utc_now()
        with self._connect() as connection:
            connection.execute(
                """UPDATE video_jobs SET status = 'processing', operation_name = ?,
                   updated_at = ? WHERE id = ? AND status = 'starting'""",
                (operation_name, now, video_job_id),
            )
        return self.get_video_job(video_job_id)

    def fail_video_job(self, video_job_id: str, error: str) -> Optional[Dict[str, Any]]:
        now = _utc_now()
        with self._connect() as connection:
            connection.execute(
                """UPDATE video_jobs SET status = 'failed', error = ?, updated_at = ?
                   WHERE id = ? AND status IN ('starting', 'processing', 'downloading')""",
                (error, now, video_job_id),
            )
        return self.get_video_job(video_job_id)

    def claim_video_download(self, video_job_id: str) -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                """UPDATE video_jobs SET status = 'downloading', updated_at = ?
                   WHERE id = ? AND status = 'processing'""",
                (_utc_now(), video_job_id),
            )
        return cursor.rowcount == 1

    def complete_video_job(self, video_job_id: str, file_path: str) -> Optional[Dict[str, Any]]:
        now = _utc_now()
        with self._connect() as connection:
            row = connection.execute(
                """SELECT output_id FROM video_jobs
                   WHERE id = ? AND status = 'downloading'""",
                (video_job_id,),
            ).fetchone()
            if row is None:
                return None
            connection.execute(
                """UPDATE video_jobs SET status = 'completed', file_path = ?, error = NULL,
                   updated_at = ? WHERE id = ?""",
                (file_path, now, video_job_id),
            )
            output = connection.execute(
                "SELECT generation_id FROM generation_outputs WHERE id = ?",
                (row["output_id"],),
            ).fetchone()
            if output is not None:
                connection.execute(
                    """INSERT INTO generation_events
                       (generation_id, output_id, action, created_at)
                       VALUES (?, ?, 'video_generated', ?)""",
                    (output["generation_id"], row["output_id"], now),
                )
        return self.get_video_job(video_job_id)

    def record_video_event(self, output_id: str, action: str) -> None:
        now = _utc_now()
        with self._connect() as connection:
            output = connection.execute(
                "SELECT generation_id FROM generation_outputs WHERE id = ?",
                (output_id,),
            ).fetchone()
            if output is not None:
                connection.execute(
                    """INSERT INTO generation_events
                       (generation_id, output_id, action, created_at)
                       VALUES (?, ?, ?, ?)""",
                    (output["generation_id"], output_id, action, now),
                )


generation_store = GenerationStore()
