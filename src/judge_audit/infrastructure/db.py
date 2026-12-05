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

    def save_human_annotation(
        self,
        *,
        annotation_id: str,
        item_id: str,
        is_regrade: bool,
        presentation_order: list[str],
        identity_mapping: dict[str, str],
        scores_payload: dict[str, Any],
        derived_winner: str,
        justification: str,
    ) -> None:
        """Append an immutable blind human annotation record."""
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO human_annotations (
                    annotation_id, item_id, is_regrade, presentation_order_json,
                    identity_mapping_json, scores_json, derived_winner,
                    justification, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    annotation_id,
                    item_id,
                    int(is_regrade),
                    json.dumps(presentation_order),
                    json.dumps(identity_mapping, sort_keys=True),
                    json.dumps(scores_payload, sort_keys=True),
                    derived_winner,
                    justification,
                    utc_now_iso(),
                ),
            )

    def get_human_annotations(self, *, is_regrade: bool | None = None) -> list[dict[str, Any]]:
        """Fetch stored human annotations in chronological order."""
        query = "SELECT * FROM human_annotations"
        params: tuple[Any, ...] = ()
        if is_regrade is not None:
            query += " WHERE is_regrade = ?"
            params = (int(is_regrade),)
        query += " ORDER BY id ASC"

        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [
            {
                "annotation_id": row["annotation_id"],
                "item_id": row["item_id"],
                "is_regrade": bool(row["is_regrade"]),
                "presentation_order": json.loads(row["presentation_order_json"]),
                "identity_mapping": json.loads(row["identity_mapping_json"]),
                "scores": json.loads(row["scores_json"]),
                "derived_winner": row["derived_winner"],
                "justification": row["justification"],
                "created_at_utc": row["created_at_utc"],
            }
            for row in rows
        ]

    def get_candidate_pairs_for_run(self, run_id: str) -> list[dict[str, str]]:
        """Return items that have both generator_a and generator_b responses for a run."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    a.item_id AS item_id,
                    i.payload_json AS item_payload_json,
                    a.response_text AS response_a,
                    b.response_text AS response_b
                FROM candidate_responses a
                JOIN candidate_responses b
                    ON a.run_id = b.run_id AND a.item_id = b.item_id
                JOIN items i
                    ON a.item_id = i.item_id
                WHERE a.run_id = ?
                  AND a.role = 'generator_a'
                  AND b.role = 'generator_b'
                ORDER BY a.item_id ASC
                """,
                (run_id,),
            ).fetchall()
        return [
            {
                "item_id": row["item_id"],
                "question": json.loads(row["item_payload_json"])["question"],
                "response_a": row["response_a"],
                "response_b": row["response_b"],
            }
            for row in rows
        ]

    def save_judge_evaluation(
        self,
        *,
        run_id: str,
        item_id: str,
        judge_role: str,
        condition: str,
        presentation_order: str,
        raw_output: str,
        raw_json_valid: bool,
        pydantic_valid: bool,
        repair_attempted: bool,
        repair_succeeded: bool,
        scores_payload: dict[str, Any] | None,
        proposed_winner: str | None,
        derived_winner: str | None,
    ) -> None:
        """Persist a single judge evaluation record (including invalid raw outputs)."""
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO judge_evaluations (
                    run_id, item_id, judge_role, condition, presentation_order,
                    raw_output, raw_json_valid, pydantic_valid,
                    repair_attempted, repair_succeeded,
                    scores_json, proposed_winner, derived_winner, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id, item_id, judge_role, condition, presentation_order)
                DO NOTHING
                """,
                (
                    run_id,
                    item_id,
                    judge_role,
                    condition,
                    presentation_order,
                    raw_output,
                    int(raw_json_valid),
                    int(pydantic_valid),
                    int(repair_attempted),
                    int(repair_succeeded),
                    json.dumps(scores_payload, sort_keys=True) if scores_payload else None,
                    proposed_winner,
                    derived_winner,
                    utc_now_iso(),
                ),
            )

    def get_completed_judge_items(
        self,
        *,
        run_id: str,
        judge_role: str,
        condition: str,
        presentation_order: str,
    ) -> set[str]:
        """Return item_ids already evaluated for a specific judge/condition/order."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT item_id FROM judge_evaluations
                WHERE run_id = ?
                  AND judge_role = ?
                  AND condition = ?
                  AND presentation_order = ?
                """,
                (run_id, judge_role, condition, presentation_order),
            ).fetchall()
        return {row["item_id"] for row in rows}

    def get_judge_evaluations(
        self,
        *,
        run_id: str,
        judge_role: str | None = None,
        condition: str | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch stored judge evaluations for a run."""
        query = "SELECT * FROM judge_evaluations WHERE run_id = ?"
        params: list[Any] = [run_id]
        if judge_role is not None:
            query += " AND judge_role = ?"
            params.append(judge_role)
        if condition is not None:
            query += " AND condition = ?"
            params.append(condition)
        query += " ORDER BY id ASC"

        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [
            {
                "item_id": row["item_id"],
                "judge_role": row["judge_role"],
                "condition": row["condition"],
                "presentation_order": row["presentation_order"],
                "raw_output": row["raw_output"],
                "raw_json_valid": bool(row["raw_json_valid"]),
                "pydantic_valid": bool(row["pydantic_valid"]),
                "repair_attempted": bool(row["repair_attempted"]),
                "repair_succeeded": bool(row["repair_succeeded"]),
                "scores": json.loads(row["scores_json"]) if row["scores_json"] else None,
                "proposed_winner": row["proposed_winner"],
                "derived_winner": row["derived_winner"],
                "created_at_utc": row["created_at_utc"],
            }
            for row in rows
        ]


