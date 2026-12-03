"""SQLite persistence layer with WAL mode, foreign keys, and run recovery."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS experiment_runs (
    run_id TEXT PRIMARY KEY,
    run_type TEXT NOT NULL,
    config_snapshot_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'running',
    created_at_utc TEXT NOT NULL,
    completed_at_utc TEXT
);

CREATE TABLE IF NOT EXISTS items (
    item_id TEXT PRIMARY KEY,
    track TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS candidate_responses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    item_id TEXT NOT NULL,
    role TEXT NOT NULL,
    model_key TEXT NOT NULL,
    model_id TEXT NOT NULL,
    response_text TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    UNIQUE(run_id, item_id, role),
    FOREIGN KEY(run_id) REFERENCES experiment_runs(run_id),
    FOREIGN KEY(item_id) REFERENCES items(item_id)
);

CREATE TABLE IF NOT EXISTS cache_entries (
    cache_key TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    model_id TEXT NOT NULL,
    response_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS model_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT,
    item_id TEXT,
    purpose TEXT NOT NULL,
    provider TEXT NOT NULL,
    model_id TEXT NOT NULL,
    attempt_number INTEGER NOT NULL,
    cache_hit INTEGER NOT NULL,
    status TEXT NOT NULL,
    status_code INTEGER,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    latency_ms REAL NOT NULL,
    estimated_cost_usd REAL NOT NULL DEFAULT 0.0,
    request_id TEXT,
    error_message TEXT,
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY(run_id) REFERENCES experiment_runs(run_id)
);

CREATE TABLE IF NOT EXISTS human_annotations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    annotation_id TEXT UNIQUE NOT NULL,
    item_id TEXT NOT NULL,
    is_regrade INTEGER NOT NULL DEFAULT 0,
    presentation_order_json TEXT NOT NULL,
    identity_mapping_json TEXT NOT NULL,
    scores_json TEXT NOT NULL,
    derived_winner TEXT NOT NULL,
    justification TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY(item_id) REFERENCES items(item_id)
);

CREATE TABLE IF NOT EXISTS judge_evaluations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    item_id TEXT NOT NULL,
    judge_role TEXT NOT NULL,
    condition TEXT NOT NULL,
    presentation_order TEXT NOT NULL,
    raw_output TEXT NOT NULL,
    raw_json_valid INTEGER NOT NULL,
    pydantic_valid INTEGER NOT NULL,
    repair_attempted INTEGER NOT NULL DEFAULT 0,
    repair_succeeded INTEGER NOT NULL DEFAULT 0,
    scores_json TEXT,
    proposed_winner TEXT,
    derived_winner TEXT,
    created_at_utc TEXT NOT NULL,
    UNIQUE(run_id, item_id, judge_role, condition, presentation_order),
    FOREIGN KEY(run_id) REFERENCES experiment_runs(run_id),
    FOREIGN KEY(item_id) REFERENCES items(item_id)
);

CREATE TABLE IF NOT EXISTS experiment_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    experiment_name TEXT NOT NULL,
    item_id TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY(run_id) REFERENCES experiment_runs(run_id)
);

CREATE TABLE IF NOT EXISTS computed_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    metric_name TEXT NOT NULL,
    metric_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY(run_id) REFERENCES experiment_runs(run_id)
);
"""


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(UTC).isoformat()


class AuditDatabase:
    """SQLite repository managing operational state, telemetry, and cache."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Open a configured SQLite connection with WAL mode and foreign keys."""
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("PRAGMA busy_timeout=5000;")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def init_schema(self) -> None:
        """Create tables if they do not exist."""
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)

    def create_run(
        self,
        *,
        run_id: str,
        run_type: str,
        config_snapshot: dict[str, Any],
    ) -> None:
        """Persist a new experiment run with an immutable config snapshot."""
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO experiment_runs (
                    run_id, run_type, config_snapshot_json, status, created_at_utc
                ) VALUES (?, ?, ?, 'running', ?)
                """,
                (run_id, run_type, json.dumps(config_snapshot, sort_keys=True), utc_now_iso()),
            )

    def mark_run_completed(self, run_id: str, status: str = "completed") -> None:
        """Update run status and completion timestamp."""
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE experiment_runs
                SET status = ?, completed_at_utc = ?
                WHERE run_id = ?
                """,
                (status, utc_now_iso(), run_id),
            )

    def upsert_item(self, *, item_id: str, track: str, payload: dict[str, Any]) -> None:
        """Insert an evaluation item if not already stored."""
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO items (item_id, track, payload_json, created_at_utc)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(item_id) DO NOTHING
                """,
                (item_id, track, json.dumps(payload, sort_keys=True), utc_now_iso()),
            )

    def save_candidate_response(
        self,
        *,
        run_id: str,
        item_id: str,
        role: str,
        model_key: str,
        model_id: str,
        response_text: str,
    ) -> None:
        """Persist a candidate generator response transactionally."""
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO candidate_responses (
                    run_id, item_id, role, model_key, model_id, response_text, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id, item_id, role) DO NOTHING
                """,
                (run_id, item_id, role, model_key, model_id, response_text, utc_now_iso()),
            )

    def get_completed_candidate_items(self, *, run_id: str, role: str) -> set[str]:
        """Return item_ids that already have a saved candidate response for (run_id, role)."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT item_id FROM candidate_responses
                WHERE run_id = ? AND role = ?
                """,
                (run_id, role),
            ).fetchall()
        return {row["item_id"] for row in rows}

    def record_model_call(
        self,
        *,
        run_id: str | None,
        item_id: str | None,
        purpose: str,
        provider: str,
        model_id: str,
        attempt_number: int,
        cache_hit: bool,
        status: str,
        latency_ms: float,
        status_code: int | None = None,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        estimated_cost_usd: float = 0.0,
        request_id: str | None = None,
        error_message: str | None = None,
    ) -> None:
        """Record telemetry for a single provider attempt or cache hit."""
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO model_calls (
                    run_id, item_id, purpose, provider, model_id, attempt_number,
                    cache_hit, status, status_code, prompt_tokens, completion_tokens,
                    latency_ms, estimated_cost_usd, request_id, error_message, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    item_id,
                    purpose,
                    provider,
                    model_id,
                    attempt_number,
                    int(cache_hit),
                    status,
                    status_code,
                    prompt_tokens,
                    completion_tokens,
                    latency_ms,
                    estimated_cost_usd,
                    request_id,
                    error_message,
                    utc_now_iso(),
                ),
            )

    def get_run_usage_totals(self, run_id: str) -> dict[str, float]:
        """Aggregate non-cached request count, tokens, and estimated USD cost for a run."""
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS network_calls,
                    COALESCE(SUM(COALESCE(prompt_tokens, 0) + COALESCE(completion_tokens, 0)), 0)
                        AS total_tokens,
                    COALESCE(SUM(estimated_cost_usd), 0.0) AS total_cost_usd
                FROM model_calls
                WHERE run_id = ? AND cache_hit = 0
                """,
                (run_id,),
            ).fetchone()
        return {
            "network_calls": float(row["network_calls"]),
            "total_tokens": float(row["total_tokens"]),
            "total_cost_usd": float(row["total_cost_usd"]),
        }

    def get_cache_entry(self, cache_key: str) -> dict[str, Any] | None:
        """Fetch a cached normalized response payload by SHA-256 key."""
        with self.connect() as conn:
            row = conn.execute(
                "SELECT response_json FROM cache_entries WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
        if row is None:
            return None
        return json.loads(row["response_json"])

    def put_cache_entry(
        self,
        *,
        cache_key: str,
        provider: str,
        model_id: str,
        response_payload: dict[str, Any],
    ) -> None:
        """Store a normalized response payload under its SHA-256 key."""
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO cache_entries (
                    cache_key, provider, model_id, response_json, created_at_utc
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(cache_key) DO NOTHING
                """,
                (
                    cache_key,
                    provider,
                    model_id,
                    json.dumps(response_payload, sort_keys=True),
                    utc_now_iso(),
                ),
            )

