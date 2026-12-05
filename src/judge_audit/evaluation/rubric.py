"""Shared rubric schemas, deterministic winner derivation, and order remapping."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Winner = Literal["A", "B", "TIE"]
DisplayedChoice = Literal["1", "2", "TIE"]


class CriterionScores(BaseModel):
    """Three-criterion 0-2 rubric scores for a single candidate response."""

    model_config = ConfigDict(extra="forbid")

    correctness: int = Field(ge=0, le=2)
    completeness: int = Field(ge=0, le=2)
    clarity: int = Field(ge=0, le=2)
    has_critical_error: bool = False

    @property
    def effective_correctness(self) -> int:
        """Apply critical-error rule: any critical error caps correctness at 0."""
        return 0 if self.has_critical_error else self.correctness

    @property
    def secondary_total(self) -> int:
        """Sum of completeness and clarity used only as a tie-breaker."""
        return self.completeness + self.clarity


def derive_winner(scores_a: CriterionScores, scores_b: CriterionScores) -> Winner:
    """Deterministically derive A, B, or TIE from rubric scores."""
    corr_a = scores_a.effective_correctness
    corr_b = scores_b.effective_correctness

    if corr_a > corr_b:
        return "A"
    if corr_b > corr_a:
        return "B"

    sec_a = scores_a.secondary_total
    sec_b = scores_b.secondary_total
    if sec_a > sec_b:
        return "A"
    if sec_b > sec_a:
        return "B"
    return "TIE"


def remap_winner(
    displayed_winner: Winner | DisplayedChoice,
    presentation_order: tuple[Literal["A", "B"], Literal["A", "B"]],
) -> Winner:
    """Map a displayed position verdict ('1'/'2' or 'A'/'B' slot) back to canonical identity."""
    if displayed_winner == "TIE":
        return "TIE"
    if displayed_winner in ("1", "A"):
        return presentation_order[0]
    if displayed_winner in ("2", "B"):
        return presentation_order[1]
    raise ValueError(f"Unsupported displayed winner: {displayed_winner}")

