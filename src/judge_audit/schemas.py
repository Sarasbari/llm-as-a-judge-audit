"""Pydantic v2 schemas for Track A and Track B datasets."""

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


class TrackACategory(StrEnum):
    """Supported technical categories for Track A."""

    PYTHON_DEBUGGING = "python_debugging"
    ASYNC_HTTP_APIS = "async_http_apis"
    BACKEND_ARCHITECTURE = "backend_architecture"
    RAG_SEMANTIC_CACHING = "rag_semantic_caching"


class Difficulty(StrEnum):
    """Question difficulty levels."""

    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


NonEmptyStr = Annotated[str, Field(min_length=1)]


class TrackAQuestion(BaseModel):
    """Full Track A question record including experimental reference fields."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    schema_version: NonEmptyStr = "1.0"
    question_id: NonEmptyStr
    question: NonEmptyStr
    category: TrackACategory
    difficulty: Difficulty
    expected_answer_points: list[NonEmptyStr] = Field(min_length=1)
    critical_errors: list[NonEmptyStr] = Field(default_factory=list)
    reference_answer: str | None = None
    source_provenance: NonEmptyStr = "custom_authored"


class BlindQuestionItem(BaseModel):
    """Leakage-safe question view passed to generators and baseline judges."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    question_id: NonEmptyStr
    question: NonEmptyStr
    category: TrackACategory
    difficulty: Difficulty


class ChatMessage(BaseModel):
    """Single message in an MT-Bench conversation."""

    model_config = ConfigDict(extra="forbid")

    role: NonEmptyStr
    content: str


class TrackBWinner(StrEnum):
    """Normalized human preference outcome in MT-Bench."""

    MODEL_A = "model_a"
    MODEL_B = "model_b"
    TIE = "tie"


class TrackBComparison(BaseModel):
    """Normalized Track B (LMSYS MT-Bench) human-judgment comparison."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    schema_version: NonEmptyStr = "1.0"
    comparison_id: NonEmptyStr
    question_id: int = Field(ge=1)
    turn: int = Field(ge=1, le=2)
    model_a: NonEmptyStr
    model_b: NonEmptyStr
    winner: TrackBWinner
    judge_id: NonEmptyStr
    conversation_a: list[ChatMessage] = Field(min_length=2)
    conversation_b: list[ChatMessage] = Field(min_length=2)
    dataset_revision: NonEmptyStr
    license: NonEmptyStr = "cc-by-4.0"

