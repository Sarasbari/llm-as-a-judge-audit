# JudgeLab (`llm-as-a-judge-audit`) — Workspace Entry

Local-first Next.js + FastAPI platform and CLI (`judge-audit`) for auditing LLM-as-a-Judge reliability, biases, blind human agreement, and CI quality gates.

## Where things live

| Folder | Role | Entry |
|---|---|---|
| `src/judge_audit/` | Code factory (core, `application/`, `web_api/`, `web_jobs/`, `cli.py`) | [ARCHITECTURE.md](docs/specs/ARCHITECTURE.md) |
| `frontend/` | JudgeLab v2 Next.js 16 + React 19 web workspace | [frontend/CONTEXT.md](frontend/CONTEXT.md) |
| `tests/` | Unit, integration (CLI, Web API, WebJobs), regression suites | [pyproject.toml](pyproject.toml) |
| `configs/` | Factory: provider & model registries | [configs/CONTEXT.md](configs/CONTEXT.md) |
| `prompts/` | Factory: rubric & judge prompt templates | [prompts/CONTEXT.md](prompts/CONTEXT.md) |
| `data/` | Factory: Track A/B benchmarks & runtime `uploads/` | [data/CONTEXT.md](data/CONTEXT.md) |
| `results/` | Product: 13-table SQLite WAL DB, PNG charts, `RESULTS.md` | [results/CONTEXT.md](results/CONTEXT.md) |
| `docs/` | Governance, specs, web specs, learning logs, audits | [docs/CONTEXT.md](docs/CONTEXT.md) |

## Route by task

| If you are | Open first | Then stop at |
|---|---|---|
| Editing Python core, `application/`, `web_api/`, or `web_jobs/` | [ARCHITECTURE.md](docs/specs/ARCHITECTURE.md) (or local `map/effects/CONTEXT.md`) | owning `src/` module + `pytest` |
| Editing Next.js UI, API client, or charts | [frontend/CONTEXT.md](frontend/CONTEXT.md) | `npm run lint && npm run build` |
| Checking web design / API / job specifications | [docs/web/CONTEXT.md](docs/web/CONTEXT.md) | live spec (`FUNCTIONAL_SPEC.md` / `UI_UX_SPEC.md`) |
| Understanding data & control flow | [DATA_FLOW.md](docs/specs/DATA_FLOW.md) (or local `map/AGENTS.md`) | owning `src/` citation |
| Following collaboration / learning rules | [docs/governance/AGENTS.md](docs/governance/AGENTS.md) | developer approval gate |
| Running CLI or JudgeLab web platform | [README.md](README.md) | [results/CONTEXT.md](results/CONTEXT.md) |

## Non-negotiable rules

1. Never leak `expected_answer_points`, `critical_errors`, or `reference_answer` into baseline judge prompts, or `identity_mapping` before blind annotation submission.
2. Never combine Track A and Track B into one aggregate metric.
3. Verify after final edit: `uv run ruff check .`, `uv run ruff format --check src tests`, `uv run mypy src`, `uv run pytest -v` (and `cd frontend && npm run lint && npm run build` for UI changes).
