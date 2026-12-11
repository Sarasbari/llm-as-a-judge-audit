"""SQLite persistence layer with WAL mode, foreign keys, thread-safe access, and run recovery."""

import asyncio
import json
import math
import sqlite3
import threading
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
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
    returned_model_version TEXT,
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
    returned_model_version TEXT,
    attempt_number INTEGER NOT NULL,
    cache_hit INTEGER NOT NULL,
    status TEXT NOT NULL,
    status_code INTEGER,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    latency_ms REAL NOT NULL,
    estimated_cost_usd REAL,
    cost_known INTEGER NOT NULL DEFAULT 1,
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

CREATE TABLE IF NOT EXISTS web_jobs (
    job_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    job_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'queued',
    idempotency_key TEXT UNIQUE NOT NULL,
    attempt_number INTEGER NOT NULL DEFAULT 0,
    worker_id TEXT,
    lease_expires_at_utc TEXT,
    heartbeat_at_utc TEXT,
    progress_completed INTEGER NOT NULL DEFAULT 0,
    progress_total INTEGER,
    control_signal TEXT,
    error_json TEXT,
    created_at_utc TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL,
    FOREIGN KEY(run_id) REFERENCES experiment_runs(run_id)
);

CREATE INDEX IF NOT EXISTS idx_web_jobs_state_created ON web_jobs(state, created_at_utc);
CREATE INDEX IF NOT EXISTS idx_web_jobs_run_id ON web_jobs(run_id);

CREATE TABLE IF NOT EXISTS run_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    job_id TEXT,
    event_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY(run_id) REFERENCES experiment_runs(run_id)
);

CREATE INDEX IF NOT EXISTS idx_run_events_run_event ON run_events(run_id, event_id);

CREATE TABLE IF NOT EXISTS annotation_sessions (
    session_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    item_id TEXT NOT NULL,
    is_regrade INTEGER NOT NULL DEFAULT 0,
    presentation_order_json TEXT NOT NULL,
    identity_mapping_json TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'open',
    expires_at_utc TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    submitted_at_utc TEXT,
    FOREIGN KEY(item_id) REFERENCES items(item_id)
);

CREATE TABLE IF NOT EXISTS dataset_versions (
    version_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL,
    track TEXT NOT NULL,
    filename TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    record_count INTEGER NOT NULL,
    provenance_json TEXT NOT NULL,
    artifact_path TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    UNIQUE(dataset_id, sha256)
);
"""


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(UTC).isoformat()


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    rank = (len(sorted_vals) - 1) * p
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return sorted_vals[low]
    weight = rank - low
    return sorted_vals[low] * (1.0 - weight) + sorted_vals[high] * weight


class AuditDatabase:
    """SQLite repository managing operational state, telemetry, and cache."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._cost_nullable = True
        self.init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Open a thread-serialized SQLite connection with WAL mode and foreign keys."""
        with self._lock:
            conn = sqlite3.connect(self.db_path, timeout=30.0, check_same_thread=False)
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
        """Create tables if they do not exist and apply backward-compatible migrations."""
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)
            mc_cols = {
                row["name"]: row
                for row in conn.execute("PRAGMA table_info(model_calls)").fetchall()
            }
            if "returned_model_version" not in mc_cols:
                conn.execute("ALTER TABLE model_calls ADD COLUMN returned_model_version TEXT;")
            if "cost_known" not in mc_cols:
                conn.execute(
                    "ALTER TABLE model_calls ADD COLUMN cost_known INTEGER NOT NULL DEFAULT 1;"
                )
            cost_info = mc_cols.get("estimated_cost_usd")
            self._cost_nullable = cost_info is None or int(cost_info["notnull"]) == 0

            ce_cols = {
                row["name"]: row
                for row in conn.execute("PRAGMA table_info(cache_entries)").fetchall()
            }
            if "returned_model_version" not in ce_cols:
                conn.execute("ALTER TABLE cache_entries ADD COLUMN returned_model_version TEXT;")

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

    def get_run_config_snapshot(self, run_id: str) -> dict[str, Any] | None:
        """Return parsed config_snapshot_json for a run_id, or None if not found."""
        with self.connect() as conn:
            row = conn.execute(
                "SELECT config_snapshot_json FROM experiment_runs WHERE run_id = ?",
                (run_id,),
            ).fetchone()
        if row is None:
            return None
        parsed: dict[str, Any] = json.loads(row["config_snapshot_json"])
        return parsed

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

    async def a_upsert_item(self, *, item_id: str, track: str, payload: dict[str, Any]) -> None:
        """Async wrapper around upsert_item using a worker thread."""
        await asyncio.to_thread(self.upsert_item, item_id=item_id, track=track, payload=payload)

    def get_items_by_track(self, track: str) -> dict[str, dict[str, Any]]:
        """Return stored item payloads keyed by item_id for a single dataset track."""
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT item_id, payload_json FROM items WHERE track = ?",
                (track,),
            ).fetchall()
        return {str(row["item_id"]): json.loads(row["payload_json"]) for row in rows}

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

    async def a_save_candidate_response(
        self,
        *,
        run_id: str,
        item_id: str,
        role: str,
        model_key: str,
        model_id: str,
        response_text: str,
    ) -> None:
        """Async wrapper around save_candidate_response."""
        await asyncio.to_thread(
            self.save_candidate_response,
            run_id=run_id,
            item_id=item_id,
            role=role,
            model_key=model_key,
            model_id=model_id,
            response_text=response_text,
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

    async def a_get_completed_candidate_items(self, *, run_id: str, role: str) -> set[str]:
        """Async wrapper around get_completed_candidate_items."""
        return await asyncio.to_thread(self.get_completed_candidate_items, run_id=run_id, role=role)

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
        returned_model_version: str | None = None,
        status_code: int | None = None,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        estimated_cost_usd: float | None = 0.0,
        cost_known: bool | None = None,
        request_id: str | None = None,
        error_message: str | None = None,
    ) -> None:
        """Record telemetry for a single provider attempt or cache hit."""
        resolved_cost_known = (estimated_cost_usd is not None) if cost_known is None else cost_known
        db_cost: float | None = estimated_cost_usd
        if db_cost is None and not self._cost_nullable:
            db_cost = 0.0

        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO model_calls (
                    run_id, item_id, purpose, provider, model_id, returned_model_version,
                    attempt_number, cache_hit, status, status_code, prompt_tokens,
                    completion_tokens, latency_ms, estimated_cost_usd, cost_known,
                    request_id, error_message, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    item_id,
                    purpose,
                    provider,
                    model_id,
                    returned_model_version,
                    attempt_number,
                    int(cache_hit),
                    status,
                    status_code,
                    prompt_tokens,
                    completion_tokens,
                    latency_ms,
                    db_cost,
                    int(resolved_cost_known),
                    request_id,
                    error_message,
                    utc_now_iso(),
                ),
            )

    async def a_record_model_call(self, **kwargs: Any) -> None:
        """Async wrapper around record_model_call."""
        await asyncio.to_thread(self.record_model_call, **kwargs)

    def get_run_usage_totals(self, run_id: str) -> dict[str, Any]:
        """Aggregate non-cached request count, tokens, and estimated USD cost for a run."""
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS network_calls,
                    COALESCE(SUM(COALESCE(prompt_tokens, 0) + COALESCE(completion_tokens, 0)), 0)
                        AS total_tokens,
                    COALESCE(SUM(COALESCE(estimated_cost_usd, 0.0)), 0.0) AS total_cost_usd,
                    MIN(CASE WHEN estimated_cost_usd IS NULL OR cost_known = 0 THEN 0 ELSE 1 END)
                        AS all_costs_known
                FROM model_calls
                WHERE run_id = ? AND cache_hit = 0
                """,
                (run_id,),
            ).fetchone()
        network_calls = float(row["network_calls"])
        cost_available = True if network_calls == 0.0 else bool(row["all_costs_known"])
        return {
            "network_calls": network_calls,
            "total_tokens": float(row["total_tokens"]),
            "total_cost_usd": float(row["total_cost_usd"]),
            "cost_available": cost_available,
        }

    async def a_get_run_usage_totals(self, run_id: str) -> dict[str, Any]:
        """Async wrapper around get_run_usage_totals."""
        return await asyncio.to_thread(self.get_run_usage_totals, run_id)

    def get_role_usage_and_latency(self, run_id: str) -> dict[str, dict[str, Any]]:
        """Aggregate per-role cost, tokens, calls, and median/p95 latency for a run."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT purpose, status, prompt_tokens, completion_tokens,
                       latency_ms, estimated_cost_usd, cost_known
                FROM model_calls
                WHERE run_id = ? AND cache_hit = 0
                ORDER BY id ASC
                """,
                (run_id,),
            ).fetchall()

        grouped: dict[str, list[sqlite3.Row]] = defaultdict(list)
        for row in rows:
            purpose = str(row["purpose"])
            parts = purpose.split(":")
            if parts[0] in {"judge", "repair", "solve_first_ref"} and len(parts) >= 2:
                grouped[parts[1]].append(row)
            elif parts[0] == "generate" and len(parts) >= 2:
                grouped[parts[1]].append(row)

        summary: dict[str, dict[str, Any]] = {}
        for role, role_rows in sorted(grouped.items()):
            latencies = sorted(
                float(r["latency_ms"])
                for r in role_rows
                if r["status"] == "success" and r["latency_ms"] is not None
            )
            cost_known_all = all(
                r["estimated_cost_usd"] is not None and bool(r["cost_known"]) for r in role_rows
            )
            total_cost: float | None = (
                sum(float(r["estimated_cost_usd"]) for r in role_rows) if cost_known_all else None
            )
            total_tokens = sum(
                int(r["prompt_tokens"] or 0) + int(r["completion_tokens"] or 0) for r in role_rows
            )
            summary[role] = {
                "network_calls": len(role_rows),
                "total_tokens": total_tokens,
                "total_cost_usd": total_cost,
                "cost_available": cost_known_all,
                "median_latency_ms": float(median(latencies)) if latencies else None,
                "p95_latency_ms": _percentile(latencies, 0.95) if latencies else None,
            }
        return summary

    def get_cache_entry(self, cache_key: str) -> dict[str, Any] | None:
        """Fetch a cached normalized response payload by SHA-256 key."""
        with self.connect() as conn:
            row = conn.execute(
                "SELECT response_json FROM cache_entries WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
        if row is None:
            return None
        loaded: dict[str, Any] = json.loads(row["response_json"])
        return loaded

    async def a_get_cache_entry(self, cache_key: str) -> dict[str, Any] | None:
        """Async wrapper around get_cache_entry."""
        return await asyncio.to_thread(self.get_cache_entry, cache_key)

    def put_cache_entry(
        self,
        *,
        cache_key: str,
        provider: str,
        model_id: str,
        response_payload: dict[str, Any],
        returned_model_version: str | None = None,
    ) -> None:
        """Store a normalized response payload under its SHA-256 key."""
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO cache_entries (
                    cache_key, provider, model_id, returned_model_version,
                    response_json, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(cache_key) DO NOTHING
                """,
                (
                    cache_key,
                    provider,
                    model_id,
                    returned_model_version,
                    json.dumps(response_payload, sort_keys=True),
                    utc_now_iso(),
                ),
            )

    async def a_put_cache_entry(
        self,
        *,
        cache_key: str,
        provider: str,
        model_id: str,
        response_payload: dict[str, Any],
        returned_model_version: str | None = None,
    ) -> None:
        """Async wrapper around put_cache_entry."""
        await asyncio.to_thread(
            self.put_cache_entry,
            cache_key=cache_key,
            provider=provider,
            model_id=model_id,
            response_payload=response_payload,
            returned_model_version=returned_model_version,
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

    async def a_save_judge_evaluation(self, **kwargs: Any) -> None:
        """Async wrapper around save_judge_evaluation."""
        await asyncio.to_thread(self.save_judge_evaluation, **kwargs)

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

    async def a_get_completed_judge_items(
        self,
        *,
        run_id: str,
        judge_role: str,
        condition: str,
        presentation_order: str,
    ) -> set[str]:
        """Async wrapper around get_completed_judge_items."""
        return await asyncio.to_thread(
            self.get_completed_judge_items,
            run_id=run_id,
            judge_role=judge_role,
            condition=condition,
            presentation_order=presentation_order,
        )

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

    def save_experiment_result(
        self,
        *,
        run_id: str,
        experiment_name: str,
        item_id: str,
        result_payload: dict[str, Any],
    ) -> None:
        """Persist a per-item experiment metadata record (e.g., verbosity transform audit)."""
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO experiment_results (
                    run_id, experiment_name, item_id, result_json, created_at_utc
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    experiment_name,
                    item_id,
                    json.dumps(result_payload, sort_keys=True),
                    utc_now_iso(),
                ),
            )

    async def a_save_experiment_result(
        self,
        *,
        run_id: str,
        experiment_name: str,
        item_id: str,
        result_payload: dict[str, Any],
    ) -> None:
        """Async wrapper around save_experiment_result."""
        await asyncio.to_thread(
            self.save_experiment_result,
            run_id=run_id,
            experiment_name=experiment_name,
            item_id=item_id,
            result_payload=result_payload,
        )

    def get_experiment_results(
        self,
        *,
        run_id: str,
        experiment_name: str | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch persisted experiment_results records for a run."""
        query = "SELECT * FROM experiment_results WHERE run_id = ?"
        params: list[Any] = [run_id]
        if experiment_name is not None:
            query += " AND experiment_name = ?"
            params.append(experiment_name)
        query += " ORDER BY id ASC"

        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [
            {
                "experiment_name": row["experiment_name"],
                "item_id": row["item_id"],
                "result": json.loads(row["result_json"]),
                "created_at_utc": row["created_at_utc"],
            }
            for row in rows
        ]
