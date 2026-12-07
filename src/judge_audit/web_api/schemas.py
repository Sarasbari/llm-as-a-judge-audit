"""Pydantic v2 request and response schemas for the FastAPI REST API."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from judge_audit.evaluation.rubric import CriterionScores
from judge_audit.web_jobs.models import JobType


class HealthResponse(BaseModel):
    status: Literal["ok"]
    db_path_configured: bool
    db_ready: bool


class PreflightRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str | None = None
    use_mock: bool = False


class PlaygroundCompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(min_length=1, max_length=16000)
    model_key_a: str = Field(min_length=1)
    model_key_b: str = Field(min_length=1)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    max_tokens: int = Field(default=512, ge=16, le=4096)
    use_mock: bool = False


class DatasetImportConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_id: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    filename: str = Field(min_length=1, max_length=128)
    raw_jsonl: str = Field(min_length=1)


class ExperimentLaunchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: str = Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")
    job_type: JobType
    idempotency_key: str = Field(min_length=1, max_length=128)
    dataset_track: Literal["track_a", "track_b"] = "track_a"
    dataset_version: str = "builtin_track_a_v1"
    role: str = "judge_c"
    limit: int | None = Field(default=None, ge=1, le=500)
    no_cache: bool = False
    use_mock: bool = False
    mode: str | None = None
    variant: str | None = None
    repeats: int = Field(default=3, ge=2, le=10)
    all_judges: bool = False


class ExperimentLaunchResponse(BaseModel):
    run_id: str
    job_id: str
    created_new: bool
    state: str


class CreateAnnotationSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: str = Field(min_length=1)
    item_id: str = Field(min_length=1)
    is_regrade: bool = False


class BlindAnnotationSessionResponse(BaseModel):
    """Client-safe blind session payload: NEVER contains identity_mapping or model IDs."""

    model_config = ConfigDict(extra="forbid")
    session_id: str
    run_id: str
    item_id: str
    is_regrade: bool
    question_text: str
    option_1_text: str
    option_2_text: str
    expires_at_utc: str


class SubmitAnnotationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    option_1_scores: CriterionScores
    option_2_scores: CriterionScores
    justification: str = Field(min_length=1, max_length=4000)


class SubmitAnnotationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str
    item_id: str
    is_regrade: bool
    status: Literal["submitted"]


class JobControlResponse(BaseModel):
    job_id: str
    state: str
    control_signal: str | None


class GateEvaluateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str = "judge_c"
    min_samples: int = Field(default=20, ge=1)
    min_first_pass: float = Field(default=0.85, ge=0.0, le=1.0)
    min_human_labels: int = Field(default=0, ge=0)
    scientific: bool = False


class ErrorResponse(BaseModel):
    error: str
    detail: str
    request_id: str | None = None
    extra: dict[str, Any] | None = None
