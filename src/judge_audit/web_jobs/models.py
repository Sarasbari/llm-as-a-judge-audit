"""Pydantic models and state-transition rules for durable web jobs and sessions."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

JobState = Literal["queued", "running", "paused", "completed", "failed", "cancelled"]
JobType = Literal[
    "generate",
    "judge_baseline",
    "audit_position",
    "audit_length",
    "audit_self_preference",
    "audit_repeatability",
    "audit_ablation",
    "audit_mitigation",
]
ControlSignal = Literal["pause", "cancel"]
SessionState = Literal["open", "submitted", "expired"]

VALID_JOB_TRANSITIONS: dict[JobState, frozenset[JobState]] = {
    "queued": frozenset({"running", "cancelled"}),
    "running": frozenset({"paused", "completed", "failed", "cancelled", "queued"}),
    "paused": frozenset({"queued", "cancelled"}),
    "completed": frozenset(),
    "failed": frozenset({"queued"}),
    "cancelled": frozenset(),
}


def validate_job_transition(current: JobState, target: JobState) -> None:
    """Ensure job state transitions obey the durable state machine."""
    if target not in VALID_JOB_TRANSITIONS[current]:
        raise ValueError(f"Invalid job state transition: {current} -> {target}")


class WebJob(BaseModel):
    """Durable background job persisted in SQLite web_jobs."""

    model_config = ConfigDict(extra="forbid")

    job_id: str
    run_id: str
    job_type: JobType
    payload: dict[str, Any]
    state: JobState
    idempotency_key: str
    attempt_number: int = Field(ge=0)
    worker_id: str | None = None
    lease_expires_at_utc: str | None = None
    heartbeat_at_utc: str | None = None
    progress_completed: int = Field(default=0, ge=0)
    progress_total: int | None = None
    control_signal: ControlSignal | None = None
    error: dict[str, Any] | None = None
    created_at_utc: str
    updated_at_utc: str


class RunEvent(BaseModel):
    """Ordered lifecycle event persisted in SQLite run_events for SSE replay."""

    model_config = ConfigDict(extra="forbid")

    event_id: int
    run_id: str
    job_id: str | None
    event_type: str
    payload: dict[str, Any]
    created_at_utc: str


class ServerAnnotationSession(BaseModel):
    """Server-side annotation session including private identity_mapping (never serialize to UI)."""

    model_config = ConfigDict(extra="forbid")

    session_id: str
    run_id: str
    item_id: str
    is_regrade: bool
    presentation_order: tuple[Literal["A", "B"], Literal["A", "B"]]
    identity_mapping: dict[str, str]
    state: SessionState
    expires_at_utc: str
    created_at_utc: str
    submitted_at_utc: str | None = None


class DatasetVersionRecord(BaseModel):
    """Immutable uploaded/registered dataset artifact metadata."""

    model_config = ConfigDict(extra="forbid")

    version_id: str
    dataset_id: str
    track: str
    filename: str
    sha256: str
    record_count: int = Field(ge=0)
    provenance: dict[str, Any]
    artifact_path: str
    created_at_utc: str
