"""SQLite persistence for API executions, job snapshots, events, and reports."""

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def _load(value: str | None, default: Any) -> Any:
    return json.loads(value) if value else default


class SQLiteStore:
    """Small per-request connection store backed by Python's sqlite3 module."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS executions (
                    execution_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    role TEXT NOT NULL,
                    location TEXT NOT NULL,
                    target_postings INTEGER NOT NULL,
                    unique_postings INTEGER NOT NULL DEFAULT 0,
                    duplicates_removed INTEGER NOT NULL DEFAULT 0,
                    api_calls INTEGER NOT NULL DEFAULT 0,
                    retry_count INTEGER NOT NULL DEFAULT 0,
                    current_batch INTEGER NOT NULL DEFAULT 0,
                    total_batches INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    errors_json TEXT NOT NULL DEFAULT '[]',
                    warnings_json TEXT NOT NULL DEFAULT '[]',
                    clarification_json TEXT NOT NULL DEFAULT '[]',
                    result_json TEXT
                );
                CREATE TABLE IF NOT EXISTS execution_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    execution_id TEXT NOT NULL REFERENCES executions(execution_id)
                        ON DELETE CASCADE,
                    stage TEXT NOT NULL,
                    status TEXT NOT NULL,
                    message TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS execution_events_execution_idx
                    ON execution_events(execution_id, event_id);
                CREATE TABLE IF NOT EXISTS jobs (
                    execution_id TEXT NOT NULL REFERENCES executions(execution_id)
                        ON DELETE CASCADE,
                    posting_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    PRIMARY KEY (execution_id, posting_id)
                );
                CREATE TABLE IF NOT EXISTS reports (
                    report_id TEXT PRIMARY KEY,
                    execution_id TEXT NOT NULL REFERENCES executions(execution_id)
                        ON DELETE CASCADE,
                    format TEXT NOT NULL CHECK (format IN ('json', 'markdown')),
                    role TEXT NOT NULL,
                    location TEXT NOT NULL,
                    generated_at TEXT NOT NULL,
                    analyzed_postings INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    UNIQUE(execution_id, format)
                );
                CREATE INDEX IF NOT EXISTS reports_generated_idx
                    ON reports(generated_at DESC);
                """
            )

    def health(self) -> bool:
        with self._connect() as connection:
            return connection.execute("SELECT 1").fetchone()[0] == 1

    def create_execution(
        self,
        *,
        execution_id: str,
        role: str,
        location: str,
        target_postings: int,
    ) -> None:
        now = _now()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO executions (
                    execution_id, status, stage, role, location, target_postings,
                    created_at, updated_at
                ) VALUES (?, 'queued', 'queued', ?, ?, ?, ?, ?)
                """,
                (execution_id, role, location, target_postings, now, now),
            )
            self._insert_event(
                connection, execution_id, "queued", "queued", "Execution queued."
            )

    @staticmethod
    def _insert_event(
        connection: sqlite3.Connection,
        execution_id: str,
        stage: str,
        status: str,
        message: str,
    ) -> None:
        connection.execute(
            """
            INSERT INTO execution_events
                (execution_id, stage, status, message, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (execution_id, stage, status, message, _now()),
        )

    def record_progress(
        self,
        execution_id: str,
        *,
        stage: str,
        message: str,
        counts: dict[str, int],
    ) -> None:
        allowed_counts = {
            "unique_postings",
            "duplicates_removed",
            "api_calls",
            "retry_count",
            "current_batch",
            "total_batches",
        }
        updates = {key: value for key, value in counts.items() if key in allowed_counts}
        assignments = ["stage = ?", "status = 'running'", "updated_at = ?"]
        values: list[Any] = [stage, _now()]
        for field, value in updates.items():
            assignments.append(f"{field} = ?")
            values.append(max(0, int(value)))
        values.append(execution_id)
        with self._connect() as connection:
            cursor = connection.execute(
                f"UPDATE executions SET {', '.join(assignments)} "
                "WHERE execution_id = ?",
                values,
            )
            if cursor.rowcount == 0:
                raise KeyError("Execution was not found.")
            self._insert_event(
                connection, execution_id, stage, "running", message
            )

    def queue_resume(self, execution_id: str) -> None:
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE executions SET status = 'queued', stage = 'queued',
                    updated_at = ? WHERE execution_id = ?
                """,
                (_now(), execution_id),
            )
            if cursor.rowcount == 0:
                raise KeyError("Execution was not found.")
            self._insert_event(
                connection,
                execution_id,
                "queued",
                "queued",
                "Human clarification received; execution queued to resume.",
            )

    def complete_execution(
        self,
        execution_id: str,
        *,
        status: str,
        stage: str,
        message: str,
        result: dict[str, Any],
        counts: dict[str, int],
        errors: list[str] | None = None,
        warnings: list[str] | None = None,
        clarification_questions: list[dict[str, str]] | None = None,
    ) -> None:
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE executions SET
                    status = ?, stage = ?, updated_at = ?,
                    unique_postings = ?, duplicates_removed = ?, api_calls = ?,
                    retry_count = ?, current_batch = ?, total_batches = ?,
                    errors_json = ?, warnings_json = ?, clarification_json = ?,
                    result_json = ?
                WHERE execution_id = ?
                """,
                (
                    status,
                    stage,
                    _now(),
                    counts.get("unique_postings", 0),
                    counts.get("duplicates_removed", 0),
                    counts.get("api_calls", 0),
                    counts.get("retry_count", 0),
                    counts.get("current_batch", 0),
                    counts.get("total_batches", 0),
                    _dump(errors or []),
                    _dump(warnings or []),
                    _dump(clarification_questions or []),
                    _dump(result),
                    execution_id,
                ),
            )
            if cursor.rowcount == 0:
                raise KeyError("Execution was not found.")
            self._insert_event(connection, execution_id, stage, status, message)

    def get_execution(self, execution_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM executions WHERE execution_id = ?",
                (execution_id,),
            ).fetchone()
            if row is None:
                return None
            events = connection.execute(
                """
                SELECT event_id, stage, status, message, created_at
                FROM execution_events WHERE execution_id = ?
                ORDER BY event_id
                """,
                (execution_id,),
            ).fetchall()
        result = dict(row)
        result["errors"] = _load(result.pop("errors_json"), [])
        result["warnings"] = _load(result.pop("warnings_json"), [])
        result["clarification_questions"] = _load(
            result.pop("clarification_json"), []
        )
        result["result"] = _load(result.pop("result_json"), None)
        result["events"] = [dict(event) for event in events]
        return result

    def get_execution_result(self, execution_id: str) -> dict[str, Any] | None:
        execution = self.get_execution(execution_id)
        return execution["result"] if execution else None

    def save_jobs(self, execution_id: str, jobs: list[dict[str, Any]]) -> None:
        with self._connect() as connection:
            connection.executemany(
                """
                INSERT OR REPLACE INTO jobs (execution_id, posting_id, payload_json)
                VALUES (?, ?, ?)
                """,
                [
                    (
                        execution_id,
                        job["posting_id"],
                        _dump(job),
                    )
                    for job in jobs
                ],
            )

    def list_jobs(
        self,
        execution_id: str,
        *,
        page: int,
        page_size: int,
        location: str | None = None,
        company: str | None = None,
        skill: str | None = None,
        keyword: str | None = None,
        minimum_salary: float | None = None,
        maximum_salary: float | None = None,
        sort: str = "newest",
    ) -> tuple[int, list[dict[str, Any]]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT payload_json FROM jobs WHERE execution_id = ?",
                (execution_id,),
            ).fetchall()
        jobs = [_load(row["payload_json"], {}) for row in rows]
        if location:
            needle = location.casefold()
            jobs = [
                job for job in jobs if needle in (job.get("location") or "").casefold()
            ]
        if company:
            needle = company.casefold()
            jobs = [
                job for job in jobs if needle in (job.get("employer") or "").casefold()
            ]
        if skill:
            needle = skill.casefold()
            jobs = [
                job
                for job in jobs
                if any(needle in item.casefold() for item in job.get("skills", []))
            ]
        if keyword:
            needle = keyword.casefold()
            jobs = [
                job
                for job in jobs
                if needle
                in " ".join(
                    (
                        job.get("title") or "",
                        job.get("description") or "",
                        job.get("snippet") or "",
                    )
                ).casefold()
            ]
        if minimum_salary is not None:
            jobs = [
                job
                for job in jobs
                if job.get("salary_max") is not None
                and job["salary_max"] >= minimum_salary
            ]
        if maximum_salary is not None:
            jobs = [
                job
                for job in jobs
                if job.get("salary_min") is not None
                and job["salary_min"] <= maximum_salary
            ]
        if sort == "salary_high":
            jobs.sort(
                key=lambda job: job.get("salary_max") or 0,
                reverse=True,
            )
        elif sort == "salary_low":
            jobs.sort(
                key=lambda job: (
                    job.get("salary_min") is None,
                    job.get("salary_min") or float("inf"),
                )
            )
        elif sort == "title":
            jobs.sort(key=lambda job: (job.get("title") or "").casefold())
        else:
            jobs.sort(
                key=lambda job: job.get("created_at") or "",
                reverse=True,
            )
        total = len(jobs)
        start = (page - 1) * page_size
        return total, jobs[start : start + page_size]

    def add_report(
        self,
        *,
        report_id: str,
        execution_id: str,
        report_format: str,
        role: str,
        location: str,
        analyzed_postings: int,
        content: str,
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT OR REPLACE INTO reports (
                    report_id, execution_id, format, role, location,
                    generated_at, analyzed_postings, content
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report_id,
                    execution_id,
                    report_format,
                    role,
                    location,
                    _now(),
                    analyzed_postings,
                    content,
                ),
            )

    def list_reports(
        self, *, execution_id: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        query = """
            SELECT report_id, execution_id, format, role, location,
                generated_at, analyzed_postings
            FROM reports
        """
        values: list[Any] = []
        if execution_id is not None:
            query += " WHERE execution_id = ?"
            values.append(execution_id)
        query += " ORDER BY generated_at DESC LIMIT ?"
        values.append(limit)
        with self._connect() as connection:
            return [
                dict(row)
                for row in connection.execute(query, values).fetchall()
            ]

    def get_report(self, report_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT report_id, execution_id, format, role, location,
                    generated_at, analyzed_postings, content
                FROM reports WHERE report_id = ?
                """,
                (report_id,),
            ).fetchone()
        return dict(row) if row else None

    def dashboard_executions(self, *, limit: int = 500) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT execution_id, status, stage, role, location,
                    unique_postings, created_at, result_json
                FROM executions
                ORDER BY created_at DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["result"] = _load(item.pop("result_json"), None)
            result.append(item)
        return result

    def distinct_job_count(self) -> int:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT COUNT(DISTINCT posting_id) AS count FROM jobs"
            ).fetchone()
        return int(row["count"])

    def execution_count(self) -> int:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT COUNT(*) AS count FROM executions"
            ).fetchone()
        return int(row["count"])
