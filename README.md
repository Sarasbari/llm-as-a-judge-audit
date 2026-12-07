# JudgeLab — LLM-as-a-Judge Audit (`judge-audit`)

A reproducible **CLI + Local-First Web Platform** for auditing the reliability, biases, and statistical rigor of LLM-as-a-Judge evaluation pipelines.

Using an LLM as an automated judge scales far faster than human-only grading, but LLM judges are probabilistic evaluators with measurable failure modes. **JudgeLab** measures those failure modes empirically, tests prompt and order-swap mitigations, collects blind human labels, and enforces evidence-based CI quality gates (`PASS` / `FAIL` / `INCONCLUSIVE`).

---

## Core Concepts & Why This Exists

When one LLM scores two candidate responses (`Answer 1` vs `Answer 2`), four systematic biases and reliability issues distort evaluation outcomes:

1. **Position Bias:** Favoring `Answer 1` or `Answer 2` solely due to presentation order (`A|B` vs `B|A`).
2. **Verbosity Sensitivity:** Rewarding padded, repetitive, or structurally bloated answers that add no new technical facts.
3. **Self-Enhancement / Source Preference:** Favoring outputs from the judge's own model family when model identities are known or inferred.
4. **Non-Determinism & Schema Drift:** Emitting malformed JSON, drifting across repeated runs, or contradicting rubric sub-scores (`proposed_winner` vs `Correctness`/`Completeness`/`Clarity`).

### Key Guardrails Built Into the Harness

- **Zero Reference Leakage:** Track A questions project through `BlindQuestionItem`, stripping `expected_answer_points`, `critical_errors`, and `reference_answer` before generation or baseline judging.
- **Deterministic Python Winner Rule:** Both humans and LLM judges score on the shared `0–2` rubric (`Correctness`, `Completeness`, `Clarity` + `has_critical_error` cap at `0`). Python derives the official canonical verdict (`A` / `B` / `TIE`) via `derive_winner()` + `remap_winner()`—never trusting an LLM's raw `proposed_winner` blindly.
- **Track Separation:** Custom technical questions (**Track A**, 100 items, 25 per category) and stratified MT-Bench human comparisons (**Track B**, 100 comparisons across 54 `question_id` clusters) are never merged into a single aggregate score.
- **Single Source of Truth:** All runs, raw judge outputs, per-attempt token/latency telemetry, blind human annotations, and experiments persist in **SQLite WAL** (`results/judge_audit.db`).

---

## System Architecture Evolution (`v1` → `v2`)

### v1 Architecture — Reproducible CLI & Audit Engine

`v1` establishes the core research-grade evaluation engine behind `judge-audit`:

![LLM-as-a-Judge Audit v1 High-Level System Architecture & Data Flow](docs/assets/architecture-v1.jpg)

1. **Data & Config Ingestion:** Loads validated Track A (`BlindQuestionItem` projection) and SHA-pinned Track B (`lmsys/mt_bench_human_judgments`) benchmarks alongside Pydantic-validated YAML provider/model configs and the `0–2` rubric.
2. **CLI & Resilient Execution Engine:** Typer CLI drives `ResilientExecutor` (`asyncio` + `httpx`), providing canonical SHA-256 response caching (`bypass_cache=True` for repeatability), RPM/TPM/OTPM token-bucket rate limiting, jittered backoff retries, budget caps, and provider-specific JSON schema adaptation.
3. **Multi-Family LLM Providers:** Separates candidate generators and judges across three distinct model families (`openai/gpt-oss-120b` and `qwen/qwen3.8-27b` on Groq; independent `gemini-3.5-flash-lite` on Google Gemini).
4. **Judging & Bias-Audit Pipeline:** Wraps untrusted text in XML delimiters, executes 1-shot JSON repair, enforces deterministic Python winner derivation, and runs Position Swap, 2-Mode Verbosity, Self-Preference, 3-Pass Repeatability, and Ablations.
5. **SQLite Persistence:** Stores 9 core audit tables (`items`, `candidate_responses`, `cache_entries`, `model_calls`, `human_annotations`, `judge_evaluations`, `experiment_results`, `computed_metrics`, `experiment_runs`).
6. **Metrics, CI Gate & Reporting:** Computes Cohen's Kappa, QWK, Wilson CIs, cluster bootstrap, McNemar, and Holm correction (`stats.py`), enforces exit codes `0`/`1`/`2` (`gate.py`), and renders 5 `matplotlib` PNG charts + `RESULTS.md`.

---

### v2 Architecture — JudgeLab Full-Stack Web Platform + CLI

`v2` upgrades the harness into **JudgeLab**, a local-first full-stack platform where both the CLI and web UI share one decoupled application layer:

![JudgeLab v2 Full-Stack Web & CLI System Architecture](docs/assets/architecture-v2.jpg)

What changed in `v2`:
- **Next.js 16 Web Workspace (`frontend/`):** React 19 + TypeScript + Tailwind CSS v4 + TanStack Query v5 + Recharts across interactive routes: Dashboard (`/`), Datasets (`/datasets/[datasetId]`), Models & Live Playground (`/models`, `/playground`), Experiments (`/experiments`), Live Run Monitor (`/runs/[runId]`), Evaluation Inspector (`/evaluations`), Blind Human Annotation (`/annotation/[sessionId]`), Analytics (`/analytics`), and Settings (`/settings`).
- **FastAPI + SSE Backend (`src/judge_audit/web_api/`):** Exposes REST routers (`system`, `datasets`, `models`, `experiments`, `annotations`, `runs`) with CORS, `X-Request-ID` tracing, and `text/event-stream` Server-Sent Events (`/runs/{run_id}/events` with `Last-Event-ID` replay).
- **Shared Application Services (`src/judge_audit/application/`):** Extracts orchestration from `cli.py` into reusable async/sync services so CLI commands and FastAPI routes share identical behavior.
- **Durable Background Worker (`src/judge_audit/web_jobs/`):** Embedded `asyncio` polling worker executes queued generation, judging, and bias-audit jobs outside HTTP requests, supporting pause/resume/cancel controls and emitting `run_events`.
- **Expanded SQLite WAL Schema (13 Tables):** Adds 4 web-platform tables (`web_jobs`, `run_events`, server-side blind `annotation_sessions`, and immutable `dataset_versions`) alongside the 9 core audit tables.

---

## Setup & Quickstart

### Prerequisites

- **Python** `>= 3.12` and [`uv`](https://docs.astral.sh/uv/)
- **Node.js** `>= 20` and `npm` *(required only for the JudgeLab v2 web frontend)*

### 1. Install Python Backend & Dependencies

```bash
# Full install (CLI + FastAPI/Uvicorn web backend + dev tools)
uv sync --locked --extra web --group dev

# Or CLI-only install without web server dependencies
# uv sync --locked --group dev
```

### 2. Run an Offline End-to-End CLI Audit (`$0` API Spend)

Every command supports `--mock` so you can validate the entire pipeline locally without API keys:

```bash
# Initialize SQLite schema & validate Track A (100 items) + Track B (100 comparisons)
uv run judge-audit init
uv run judge-audit data validate --expected-per-category 25

# Generate fixed candidate pairs & run baseline judge evaluation
uv run judge-audit generate --mock --limit 4 --run-id demo_run
uv run judge-audit judge --mock --run-id demo_run

# Run controlled bias, repeatability, ablation & mitigation experiments
uv run judge-audit audit position --mock --run-id demo_run
uv run judge-audit audit length --mock --run-id demo_run
uv run judge-audit audit self-preference --mock --run-id demo_run
uv run judge-audit audit repeatability --mock --run-id demo_run
uv run judge-audit audit ablation --variant evidence_first --mock --run-id demo_run
uv run judge-audit audit mitigation --mock --run-id demo_run

# Summarize telemetry, evaluate CI gate (PASS=0 / FAIL=1 / INCONCLUSIVE=2), and build report
uv run judge-audit analyze --run-id demo_run
uv run judge-audit gate --run-id demo_run --min-samples 4
uv run judge-audit report --run-id demo_run
```

Generated artifacts (`results/judge_audit.db`, `results/RESULTS.md`, and `results/charts/*.png`) are written to `results/` (gitignored except [results/CONTEXT.md](results/CONTEXT.md)).

### 3. Launch the JudgeLab v2 Web Platform (Local-First)

Run the FastAPI backend (with its embedded `WebWorker`) and the Next.js frontend in two terminals:

**Terminal 1 — FastAPI Backend (`http://127.0.0.1:8000`):**

```bash
uv run uvicorn judge_audit.web_api.main:app --host 127.0.0.1 --port 8000
```

**Terminal 2 — Next.js Frontend (`http://127.0.0.1:3000`):**

```bash
cd frontend
npm install
npm run dev
```

Open [http://127.0.0.1:3000](http://127.0.0.1:3000) in your browser. *(Optional: set `NEXT_PUBLIC_API_BASE_URL` in `frontend/.env.local` if the API runs on a different host or port.)*

### 4. Live Provider Setup (Groq + Google Gemini)

1. Copy [.env.example](.env.example) to `.env` (gitignored) and fill in `GROQ_API_KEY` and/or `GEMINI_API_KEY`. Both the CLI and FastAPI automatically load `.env` at startup.
2. Inspect configured models and role assignments in [configs/models.yaml](configs/models.yaml):
   ```bash
   uv run judge-audit models list
   uv run judge-audit models preflight
   ```
3. Preview a live run with `--dry-run` before spending API quota, then omit `--mock`:
   ```bash
   uv run judge-audit generate --dry-run --limit 4 --run-id live_pilot
   uv run judge-audit generate --limit 4 --run-id live_pilot
   ```

---

## Verification & Testing

Run the full quality suite (`ruff`, `mypy`, `pytest` offline tests, and frontend checks):

```bash
# Backend lint, formatting, strict type check, and offline tests
uv run ruff check .
uv run ruff format --check src tests
uv run mypy src
uv run pytest -v

# Frontend lint & production build
cd frontend && npm run lint && npm run build
```

*(Note: `pytest` deselects `live`-marked provider contract tests by default via [pyproject.toml](pyproject.toml).)*

---

## Repository Structure & Documentation

| Path | Role |
|---|---|
| `src/judge_audit/` | Core Python package (providers, infrastructure, datasets, evaluation, experiments, metrics, reporting, `application/`, `web_api/`, `web_jobs/`, `cli.py`) |
| `frontend/` | JudgeLab v2 Next.js 16 + React 19 web workspace |
| `configs/` | Provider & model registries ([configs/CONTEXT.md](configs/CONTEXT.md)) |
| `prompts/` | Versioned `0–2` rubric & judge templates ([prompts/CONTEXT.md](prompts/CONTEXT.md)) |
| `data/` | Track A & Track B benchmark slices & manifests ([data/CONTEXT.md](data/CONTEXT.md)) |
| `results/` | Per-run SQLite DB, PNG charts, and `RESULTS.md` ([results/CONTEXT.md](results/CONTEXT.md)) |
| `tests/` | Unit, integration, and regression test suites |
| [AGENTS.md](AGENTS.md) | Workspace entry router and non-negotiable project rules |
| [docs/CONTEXT.md](docs/CONTEXT.md) | Index of specs, governance rules, learning logs, and audits |
| [Experimental Design](docs/specs/EXPERIMENTAL_DESIGN.md) | Research foundation, metrics, and experiment protocols |
| [Architecture](docs/specs/ARCHITECTURE.md) | Layered Python package overview |
| [Data Flow](docs/specs/DATA_FLOW.md) | Stage-by-stage data flow specification |
| [Engineering Decisions](docs/specs/ENGINEERING_DECISIONS.md) | Key architectural trade-offs and rationale |
| [Interview Prep](docs/learning/INTERVIEW_PREP.md) | Technical Q&A and system-design defense notes |
