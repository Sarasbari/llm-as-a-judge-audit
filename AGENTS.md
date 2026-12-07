# LLM-as-a-Judge Audit — Workspace Entry

Reproducible CLI evaluation and bias-audit harness (`judge-audit`) for measuring LLM judge agreement, position bias, verbosity sensitivity, self-preference, and repeatability.

## Where things live

| Folder | Role | Entry |
|---|---|---|
| `src/judge_audit/` | Code factory (Python package & CLI) | [ARCHITECTURE.md](docs/specs/ARCHITECTURE.md) |
| `tests/` | Unit, integration, regression tests | [pyproject.toml](pyproject.toml) |
| `configs/` | Factory: provider & model registries | [configs/CONTEXT.md](configs/CONTEXT.md) |
| `prompts/` | Factory: rubric & judge prompt templates | [prompts/CONTEXT.md](prompts/CONTEXT.md) |
| `data/` | Factory: Track A & Track B benchmarks | [data/CONTEXT.md](data/CONTEXT.md) |
| `results/` | Product: SQLite DB, charts, `RESULTS.md` | [results/CONTEXT.md](results/CONTEXT.md) |
| `docs/` | Governance, specs, learning logs, audits | [docs/CONTEXT.md](docs/CONTEXT.md) |

## Route by task

| If you are | Open first | Then stop at |
|---|---|---|
| Editing or refactoring code | [ARCHITECTURE.md](docs/specs/ARCHITECTURE.md) (or local `map/effects/CONTEXT.md`) | owning `src/` module + `pytest` |
| Understanding data & control flow | [DATA_FLOW.md](docs/specs/DATA_FLOW.md) (or local `map/AGENTS.md`) | the owning `src/` citation |
| Following collaboration / learning rules | [docs/governance/AGENTS.md](docs/governance/AGENTS.md) | developer approval gate |
| Checking scientific spec & rubric | [EXPERIMENTAL_DESIGN.md](docs/specs/EXPERIMENTAL_DESIGN.md) | [prompts/rubric.md](prompts/rubric.md) |
| Running an offline or live audit | [README.md](README.md) | [results/CONTEXT.md](results/CONTEXT.md) |

## Non-negotiable rules

1. Never leak `expected_answer_points`, `critical_errors`, or `reference_answer` into baseline judge prompts.
2. Never combine Track A and Track B into one aggregate metric.
3. Verify changes after the final edit: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src`, and `uv run pytest -v`.

