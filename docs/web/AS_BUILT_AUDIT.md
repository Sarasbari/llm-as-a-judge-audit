# As-Built Repository Audit — JudgeLab v2 Baseline

**Audit date:** 2026-12-07  
**Branch / Commit:** `main` @ `c8c57a9` (`ci(tooling): guard local ICM link check in CI and exclude local map tools from ruff`)  
**Working tree before audit:** Clean tracked tree; `docs/web/` added as untracked specification docs.

---

## 1. Environment & Tooling Baseline

| Check | Command | Observed Result |
|---|---|---|
| Lint | `uv run ruff check .` | Passed (`All checks passed!`) |
| Format | `uv run ruff format --check src tests` | Passed (`48 files already formatted`) |
| Type Check | `uv run mypy src` | Passed (`Success: no issues found in 37 source files`, strict mode) |
| Test Suite | `uv run pytest -v` | Passed (`56 passed, 1 deselected in 5.35s`, `-m 'not live'`) |
| Node Tooling | `which node npm npx` | `/usr/bin/node`, `/usr/bin/npm`, `/usr/bin/npx` available |

*Note:* `uv run ruff format --check .` flagged one markdown code block inside `docs/web/IMPLEMENTATION_PLAN.md`; all 48 Python files under `src/` and `tests/` pass format check cleanly.

---

## 2. Current `AuditDatabase` State (`results/judge_audit.db`)

Existing SQLite WAL database (`2,297,856` bytes) contains real evaluation data that **must be preserved**:

| Table | Observed Row Count | Role |
|---|---:|---|
| `experiment_runs` | 4 | Run records + `config_snapshot_json` |
| `items` | 100 | Track A / Track B item payloads |
| `candidate_responses` | 179 | Saved `generator_a` / `generator_b` responses |
| `cache_entries` | 177 | SHA-256 response cache |
| `model_calls` | 254 | Attempt-level telemetry (`cost_known`, `returned_model_version`) |
| `judge_evaluations` | 36 | Raw outputs, JSON/Pydantic validity, repair flags, scores, winners |
| `human_annotations` | 0 | Immutable blind human grading records |
| `experiment_results` | 0 | Per-item experiment metadata (verbosity/self-pref/ablation) |
| `computed_metrics` | 0 | Stored computed metric summaries |

Existing `AuditDatabase` (`src/judge_audit/infrastructure/db.py`) already includes `threading.RLock()`, `check_same_thread=False`, `PRAGMA journal_mode=WAL`, `PRAGMA foreign_keys=ON`, and `asyncio.to_thread` async wrappers (`a_*`).

---

## 3. CLI-to-Service Mapping (`src/judge_audit/cli.py`, 858 lines)

| CLI Command | Current Orchestration in `cli.py` | Target Application Service (`src/judge_audit/application/`) |
|---|---|---|
| `init` | Instantiates `AuditDatabase(db_path)` | `runs.init_database(...)` / `settings` |
| `models list` | `load_app_config(...)` + prints models/roles | `models.list_models_and_roles(...)` |
| `models preflight` | `asyncio.run(_probe_all())` calling `provider.generate` + `parse_judge_output` + `is_allowed_model_version` | `models.run_preflight(...)` (async) |
| `data validate` | `load_track_a_questions`, `validate_category_balance`, `load_track_b_sample` | `datasets.validate_datasets(...)` |
| `generate` | `asyncio.run(...)` → `generate_candidates_for_run` | `experiments.run_generation(...)` (async) |
| `judge` | `asyncio.run(...)` → `run_judge_batch` | `experiments.run_baseline_judging(...)` (async) |
| `audit position` | `asyncio.run(...)` → `run_position_bias_experiment` + `analyze_position_bias` | `experiments.run_position_audit(...)` (async) |
| `audit length` | `asyncio.run(...)` → `run_verbosity_experiment` | `experiments.run_verbosity_audit(...)` (async) |
| `audit self-preference` | `asyncio.run(...)` → `run_self_preference_experiment` | `experiments.run_self_preference_audit(...)` (async) |
| `audit repeatability` | `asyncio.run(...)` → `run_repeatability_experiment` + `analyze_repeatability` | `experiments.run_repeatability_audit(...)` (async) |
| `audit ablation` | `asyncio.run(...)` → `run_*_ablation` | `experiments.run_ablation_audit(...)` (async) |
| `audit mitigation` | `asyncio.run(...)` → `run_combined_mitigation` + `compare_baseline_vs_mitigated` | `experiments.run_mitigation_audit(...)` (async) |
| `analyze` | `get_judge_evaluations`, `summarize_judge_reliability`, `get_run_usage_totals` | `analytics.analyze_run(...)` |
| `gate` | `summarize_judge_reliability` + `get_human_annotations` + `evaluate_gate` | `analytics.evaluate_run_gate(...)` |
| `report` | `generate_report(db, run_id, output_dir)` | `analytics.generate_run_report(...)` |

---

## 4. Identified Gaps for Web Platform (Phases 1–5)

1. **No `src/judge_audit/application/` package:** Orchestration currently lives inside Typer commands in `cli.py` and uses `asyncio.run()` per handler.
2. **No `web_jobs` / `run_events` / `annotation_sessions` / `dataset_versions` tables:** Required for durable background execution, SSE progress replay, server-side blind annotation secrecy, and immutable dataset imports.
3. **No `web_api/` (FastAPI) or `frontend/` (Next.js) packages:** Base `pyproject.toml` intentionally omits web dependencies (`fastapi`, `uvicorn`, `python-multipart`); add under `[project.optional-dependencies] web`.
4. **Read queries missing in `AuditDatabase` for web UI:** Listing all `experiment_runs`, paginated `items`, single `judge_evaluations` by ID + `model_calls` by `(run_id, item_id)`, and `playground` stateless comparison endpoint.

