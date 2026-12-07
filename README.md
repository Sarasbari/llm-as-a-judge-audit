# LLM-as-a-Judge Audit

A research-driven Python evaluation and bias-audit harness for auditing LLM-as-a-Judge reliability, position bias, verbosity sensitivity, self-enhancement, and structured-output stability.

## Why This Exists

Using an LLM as an automated evaluator scales far better than human-only grading, but LLM judges are probabilistic systems with measurable failure modes:
- **Position bias:** preferring Answer 1 vs Answer 2 based on presentation order.
- **Verbosity sensitivity:** rewarding padded or structurally bloated answers that add no new facts.
- **Self-enhancement / source preference:** favoring outputs from the judge's own model family.
- **Non-determinism & schema drift:** emitting invalid JSON or contradicting their own rubric scores.

This repository provides a reproducible CLI harness (`judge-audit`) to quantify these biases, test mitigations, and enforce evidence-based CI gates (`PASS` / `FAIL` / `INCONCLUSIVE`).

## Quickstart (Offline Mock Run — `$0` API Spend)

```bash
uv sync --group dev
uv run pytest -v
uv run ruff check .

# Run an end-to-end offline mock audit
uv run judge-audit init
uv run judge-audit data validate --expected-per-category 2
uv run judge-audit generate --mock --limit 4 --run-id demo_run
uv run judge-audit judge --mock --run-id demo_run
uv run judge-audit audit position --mock --run-id demo_run
uv run judge-audit audit repeatability --mock --run-id demo_run
uv run judge-audit report --run-id demo_run
```

## Live Provider Setup

1. Copy `.env.example` to `.env` and add `GROQ_API_KEY` and/or `GEMINI_API_KEY`.
2. Update `configs/models.yaml` roles (`generator_a`, `generator_b`, `judge_a`, `judge_b`, `judge_c`) after verifying quotas and pricing.
3. Run `judge-audit generate --dry-run` before executing live runs.

## Documentation

- [Workspace Routing](AGENTS.md)
- [Docs Catalog](docs/CONTEXT.md)
- [Experimental Design](docs/specs/EXPERIMENTAL_DESIGN.md)
- [Architecture](docs/specs/ARCHITECTURE.md)
- [Data Flow](docs/specs/DATA_FLOW.md)
- [Engineering Decisions](docs/specs/ENGINEERING_DECISIONS.md)
- [Interview Prep](docs/learning/INTERVIEW_PREP.md)
