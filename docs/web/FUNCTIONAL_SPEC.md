# JudgeLab Web Platform — Functional Specification

**Document type:** User flows, interaction behavior and API contract  
**Product:** JudgeLab  
**Status:** Proposed web extension over the existing Python evaluation engine  
**Companion documents:** `UI_UX_SPEC.md`, `IMPLEMENTATION_PLAN.md`, `DESIGN_QA.md`

---

## 1. Purpose

Define what every route, control, API operation and background action must do.

A visible button is not functional merely because it responds to a click. It must perform the advertised operation, validate inputs, persist the result when applicable, report success/failure honestly and preserve the existing research guarantees.

The frontend must never become a second implementation of the evaluation engine.

---

## 2. Existing system — verified integration baseline

The public repository currently contains a Python package at `src/judge_audit/` and a Typer CLI. The package uses Python `>=3.12`, `httpx`, `matplotlib`, `pydantic`, `pyyaml` and `typer`; web dependencies are not currently part of the base dependency set.

Current relevant modules include:

- `judge_audit.cli`
- `judge_audit.config`
- `judge_audit.datasets.track_a`
- `judge_audit.datasets.mt_bench`
- `judge_audit.providers`
- `judge_audit.infrastructure.db`
- `judge_audit.infrastructure.cache`
- `judge_audit.infrastructure.executor`
- `judge_audit.infrastructure.rate_limiter`
- `judge_audit.annotation.blind`
- `judge_audit.evaluation.generator`
- `judge_audit.evaluation.judge`
- `judge_audit.evaluation.rubric`
- `judge_audit.evaluation.gate`
- `judge_audit.experiments.*`
- `judge_audit.metrics.stats`
- `judge_audit.reporting.markdown`

The existing `cli.py` performs orchestration and invokes async operations through command handlers. The API must **not** import and call Typer command functions, invoke the CLI as a subprocess for ordinary web requests, or call `asyncio.run()` inside an active FastAPI event loop.

Extract reusable application use cases and have CLI and API call those use cases.

### 2.1 Existing CLI capabilities to preserve

The public CLI currently exposes:

- `init`
- `models list`
- `models preflight`
- `data validate`
- `generate`
- `judge`
- `audit position`
- `audit length`
- `audit self-preference`
- `audit repeatability`
- `audit ablation`
- `audit mitigation`
- `analyze`
- `gate`
- `report`

The current `annotation/blind.py` module provides blind pair preparation, immutable human annotation persistence, re-grade selection and terminal annotation helpers. The web UI must reuse its logic through an application service. Do not assume a fully exposed HTTP or CLI annotation endpoint already exists.

### 2.2 Existing SQLite tables

Current `AuditDatabase` schema includes:

- `experiment_runs`
- `items`
- `candidate_responses`
- `cache_entries`
- `model_calls`
- `human_annotations`
- `judge_evaluations`
- `experiment_results`
- `computed_metrics`

Preserve the current database and its data. Do not replace or wipe it during web integration.

### 2.3 Research invariants

The web application must preserve these invariants:

1. Track A and Track B metrics remain separate.
2. `expected_answer_points`, `critical_errors` and `reference_answer` never leak into a baseline judge prompt.
3. Human annotation remains blind.
4. `identity_mapping` is server-side only.
5. Official winners are derived in Python from rubric scores; model-proposed winner remains separate.
6. Raw model output is retained even when invalid.
7. Repeated-call experiments bypass cache.
8. Experiment configuration snapshots and historical results remain immutable.
9. A result is never displayed as statistically conclusive when the gate returns `INCONCLUSIVE`.
10. No fabricated metrics or synthetic results may be mixed with real evaluation data.

---

## 3. System roles and responsibility boundaries

### Frontend

- Render pages and forms.
- Collect user intent.
- Perform client-side convenience validation.
- Call FastAPI endpoints.
- Display persisted data and job events.
- Never call LLM providers directly.
- Never hold provider API keys.
- Never calculate official research metrics as the source of truth.
- Never map blind annotation identities.

### FastAPI backend

- Authenticate/authorize requests when remote access is enabled.
- Validate request bodies using Pydantic.
- Call application services.
- Read/write through the existing repository/database abstraction.
- Create durable background jobs for long-running operations.
- Publish run events.
- Return stable response schemas and meaningful error codes.

### Application services

- Reusable use cases for datasets, models, playground, annotations, experiments, runs, analytics and reporting.
- No FastAPI `Request`, `Response` or Next.js concepts.
- No Typer dependency.
- Shared by CLI and web API.

### Existing domain/evaluation package

- Remains authoritative for model generation, judging, rubric derivation, experiments, statistics, providers, caching and resilience.
- No duplicate implementations in frontend or API routes.

### Worker

- Executes long-running operations outside the HTTP request lifecycle.
- Records progress and status.
- Supports cooperative stop/pause only at safe item boundaries.
- Uses existing idempotency/resume behavior where available.

---

## 4. User flows

### Flow A — First launch

1. User opens the application.
2. Frontend requests `/api/v1/health` and `/api/v1/dashboard/summary`.
3. Backend initializes or verifies the existing database using the configured path.
4. Dashboard displays an empty state if there are no runs.
5. User can validate existing Track A / Track B files.
6. User can inspect configured models without triggering provider calls.
7. A user must explicitly launch a preflight or generation request before live provider usage occurs.

Acceptance:

- No fake run count.
- No seeded metrics presented as real.
- Database path is not arbitrarily changed.
- No provider request is made on initial page load.

### Flow B — Dataset inspection and import

1. User opens Datasets.
2. Backend lists built-in Track A and Track B from configured paths and metadata.
3. User opens a dataset.
4. Backend returns paginated record summaries.
5. User inspects one record and sees its privileged reference fields only in this page.
6. User uploads a supported dataset file.
7. Backend validates size, encoding, JSONL structure, schema and category constraints.
8. Backend returns a validation preview with record counts and line-specific errors.
9. User confirms import.
10. Backend stores the immutable dataset version and provenance metadata.

Acceptance:

- Upload errors do not partially import records.
- Imported versions are not overwritten.
- Path traversal is rejected.
- CSV import requires an explicit field mapping.
- Baseline judging receives only the leakage-safe projection.

### Flow C — Model preflight

1. User opens Models.
2. Backend reads current `configs/providers.yaml` and `configs/models.yaml`.
3. Frontend shows configured roles and provider credential availability (boolean only).
4. User selects a role and clicks Preflight.
5. Backend warns that a real provider call will be made.
6. User confirms.
7. Backend enqueues a preflight job or runs a short bounded operation.
8. Result shows requested model ID, returned model version, schema compatibility and error details.

Acceptance:

- API key value never reaches browser.
- No preflight occurs without explicit action.
- Missing credentials appear as a clear actionable error.

### Flow D — Playground comparison

1. User enters a question/prompt.
2. Selects model/provider A and model/provider B.
3. Configures allowed parameters.
4. Clicks Compare.
5. Backend validates model configuration and budgets.
6. Backend runs requests through the existing provider/executor abstractions.
7. Frontend shows both responses and available token/latency metadata.
8. User can copy output or create a formal candidate pair only after explicit confirmation.

Acceptance:

- Playground data is not silently included in official experiment runs.
- Errors on one side do not hide the successful response from the other side.
- Usage and cost are marked unknown when not provided/derivable.

### Flow E — Configure and launch experiment

1. User opens Experiment Builder.
2. Selects dataset and immutable version/revision.
3. Selects generator roles and judge roles supported by the chosen experiment.
4. Selects experiment type and method parameters.
5. Backend validates compatibility and required prerequisites.
6. UI displays sample count, expected call count, cache policy, token/request budget and pricing certainty.
7. User confirms live execution.
8. Backend creates an immutable run configuration snapshot.
9. Backend creates a durable job and returns `202 Accepted` with `run_id` and `job_id`.
10. Worker executes the existing application use case.
11. UI opens Run Monitor and subscribes to persisted run events.

Acceptance:

- Launch uses an idempotency key.
- Duplicate clicks do not create duplicate runs.
- The API request returns quickly; long provider calls do not run inside the request handler.
- The selected dataset track and version are part of the run snapshot.

### Flow F — Blind human annotation

1. User opens Annotation queue and selects a run/queue.
2. Backend selects an unannotated item or a designated re-grade item.
3. Backend calls the existing blind pair preparation logic or an equivalent shared domain service.
4. Backend persists a server-side annotation session containing item ID, presentation order, identity map, session state and expiry.
5. API returns only question text and `Option 1` / `Option 2` response text plus an opaque session ID.
6. User scores correctness, completeness and clarity for both options and enters a justification.
7. User submits.
8. Backend validates score bounds and non-empty justification.
9. Backend retrieves the hidden mapping from the server-side session.
10. Backend calls the shared annotation service/persistence logic.
11. UI advances only after successful persistence.

Acceptance:

- No model ID, generator role, canonical A/B identity or `identity_mapping` appears in the response payload or client-side state.
- The same session cannot be submitted twice.
- An expired session cannot be submitted.
- Save failures preserve the user's entered scores.
- Re-grades append immutable records and do not overwrite original labels.

### Flow G — Monitor, pause, resume and cancel

1. User opens a run.
2. Frontend fetches current snapshot.
3. Frontend opens SSE stream for updates.
4. Worker writes progress events after completed safe units.
5. UI updates progress, stage, model calls and errors.
6. Pause/cancel requests update durable job state.
7. Worker checks control state between items and transitions accordingly.
8. Resume creates/requeues work using existing completed-item checks and cache/idempotency logic.

Acceptance:

- Progress is based on actual persisted units, not a timer.
- Browser refresh restores state from API.
- If SSE disconnects, UI reconnects and fetches a new snapshot.
- Pause/resume controls appear only when worker semantics are implemented.
- Cancelling does not claim to undo provider calls already accepted or charged.

### Flow H — Analytics and failure investigation

1. User selects a run.
2. Backend reads stored judge evaluations, human annotations, experiment results, metrics and usage telemetry.
3. Backend computes or retrieves metrics using existing `judge_audit.metrics.stats` and reporting/application services.
4. Frontend displays confidence intervals, sample sizes, label distributions and track scope.
5. User opens a specific evaluation.
6. Frontend shows raw outputs, proposed winner, Python-derived winner, human label, condition/order and model-call metadata.

Acceptance:

- The API exposes model-proposed and application-derived winners as separate fields.
- Track A and Track B are never pooled into a single KPI.
- Unavailable confidence intervals are not fabricated.
- Insufficient data is explicitly labelled.

---

## 5. API contract

Use `/api/v1` version prefix. All endpoints return JSON except SSE and file downloads.

### 5.1 Health and overview

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/health` | Backend, DB and worker health |
| `GET` | `/api/v1/dashboard/summary` | Actual aggregate overview |
| `GET` | `/api/v1/dashboard/recent-runs` | Recent run summaries |

Dashboard summary query may accept `track`, `date_from`, `date_to` and `run_type` filters. Track A and Track B outputs remain separate fields/series.

### 5.2 Datasets

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/datasets` | List configured/imported datasets |
| `POST` | `/api/v1/datasets/validate` | Validate an uploaded file or configured dataset |
| `POST` | `/api/v1/datasets/import` | Commit validated immutable dataset version |
| `GET` | `/api/v1/datasets/{dataset_id}` | Dataset metadata |
| `GET` | `/api/v1/datasets/{dataset_id}/items` | Paginated record summaries |
| `GET` | `/api/v1/datasets/{dataset_id}/items/{item_id}` | Privileged record detail |

Uploads must have limits for bytes, line length, record count and parsing time. Never use the user filename as a filesystem path.

### 5.3 Models and providers

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/models` | Configured models, roles and safe capability metadata |
| `GET` | `/api/v1/providers` | Provider availability and docs links |
| `POST` | `/api/v1/models/preflight` | Explicitly test selected model roles |

The response may include `credential_configured: true/false`; never include secret values or secret prefixes.

### 5.4 Playground

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/playground/compare` | Run bounded two-model comparison |
| `POST` | `/api/v1/playground/save-template` | Optional prompt template persistence, only after implemented |
| `POST` | `/api/v1/playground/create-pair` | Explicitly create a formal pair/run from selected outputs |

### 5.5 Experiments and runs

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/experiments` | List experiment/run records |
| `GET` | `/api/v1/experiments/catalog` | Supported experiment types and parameters |
| `POST` | `/api/v1/runs` | Validate config and create/enqueue a run |
| `GET` | `/api/v1/runs` | List runs with pagination/filtering |
| `GET` | `/api/v1/runs/{run_id}` | Run details and status |
| `GET` | `/api/v1/runs/{run_id}/events` | SSE event stream |
| `POST` | `/api/v1/runs/{run_id}/pause` | Request safe-boundary pause |
| `POST` | `/api/v1/runs/{run_id}/resume` | Resume paused/interrupted run |
| `POST` | `/api/v1/runs/{run_id}/cancel` | Request cooperative cancellation |
| `POST` | `/api/v1/runs/{run_id}/analyze` | Enqueue analysis of persisted results |
| `GET` | `/api/v1/runs/{run_id}/analytics` | Metrics and visualization data |
| `GET` | `/api/v1/runs/{run_id}/report` | Download generated Markdown report |
| `GET` | `/api/v1/runs/{run_id}/report/charts/{name}` | Download a generated chart |

Experiment type payloads must map to current engine functions. Do not create arbitrary execution names accepted by the backend.

### 5.6 Annotation

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/annotation/queues` | List available annotation queues |
| `GET` | `/api/v1/annotation/queues/{queue_id}/progress` | Queue counts |
| `POST` | `/api/v1/annotation/sessions` | Assign next blind item |
| `GET` | `/api/v1/annotation/sessions/{session_id}` | Resume active session without revealing identity |
| `POST` | `/api/v1/annotation/sessions/{session_id}/submit` | Submit scores and justification |
| `POST` | `/api/v1/annotation/regrade-sessions` | Assign a designated re-grade item |

Annotation submit payload:

```json
{
  "option_1_scores": {
    "correctness": 2,
    "completeness": 2,
    "clarity": 1
  },
  "option_2_scores": {
    "correctness": 1,
    "completeness": 1,
    "clarity": 2
  },
  "justification": "Option 1 is technically correct and covers the required behavior."
}
```

No `identity_mapping`, generator labels or canonical response IDs may be accepted from the browser as authoritative input.

### 5.7 Evaluation inspector

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/evaluations/{evaluation_id}` | Evaluation detail |
| `GET` | `/api/v1/evaluations/{evaluation_id}/calls` | Related provider call telemetry |
| `GET` | `/api/v1/evaluations/{evaluation_id}/related` | Related swapped-order/ablation results |

### 5.8 Settings

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/settings` | Safe application settings/status |
| `GET` | `/api/v1/settings/providers` | Provider credential presence and configured endpoints |

Do not create a secret-writing endpoint until encrypted secret management is designed and approved.

---

## 6. Standard API response and error behavior

Use Pydantic response models. Do not return raw SQLite rows or arbitrary provider objects.

Standard error shape:

```json
{
  "error": {
    "code": "DATASET_VALIDATION_FAILED",
    "message": "The dataset contains invalid records.",
    "details": [
      {
        "line": 12,
        "field": "question_id",
        "message": "Field is required."
      }
    ],
    "request_id": "req_..."
  }
}
```

HTTP status use:

- `400` malformed or semantically invalid request.
- `401` unauthenticated when remote authentication is enabled.
- `403` authenticated but not authorized.
- `404` unknown resource.
- `409` duplicate launch, stale session or invalid state transition.
- `413` upload too large.
- `422` Pydantic/request validation failure.
- `429` application or provider quota/rate-limit protection.
- `500` unexpected internal error with safe message.
- `503` required provider/worker/database dependency unavailable.

Do not expose stack traces, environment paths, API keys or provider headers to the browser.

---

## 7. Long-running job behavior

Provider generation, judging, position audits, verbosity audits, multi-judge audits and report generation can outlive an HTTP request.

### Required execution pattern

1. API validates request.
2. API creates immutable run snapshot.
3. API enqueues durable job.
4. API returns `202 Accepted` with identifiers.
5. Worker executes application service.
6. Worker persists stage/progress and model-call telemetry.
7. Worker emits durable events.
8. Frontend receives SSE and/or polls snapshot.

### Job states

- `queued`
- `running`
- `pause_requested`
- `paused`
- `cancel_requested`
- `cancelled`
- `succeeded`
- `failed`
- `interrupted`

Do not overload the existing `experiment_runs.status` without defining state transitions and compatibility. A job is an execution attempt; a run is the research record/config snapshot. Model them distinctly if necessary.

### Pause/resume/cancel

- Pause is cooperative and takes effect at an item boundary.
- Cancel is cooperative; an in-flight provider request may still complete and may already have incurred cost.
- Resume reuses completed-item checks and only schedules remaining eligible work.
- A repeated job submission must be idempotent.
- All state transitions must be persisted before UI reports them.

If these semantics are not implemented, omit those controls. Do not present mock controls.

### SSE event example

```json
{
  "event_id": "evt_000124",
  "run_id": "run_...",
  "job_id": "job_...",
  "type": "progress",
  "stage": "judging",
  "completed": 42,
  "total": 100,
  "message": "Judge evaluation completed for item PY-042.",
  "created_at_utc": "2026-12-07T12:00:00Z"
}
```

Events must be safe to replay. The frontend should use the latest event ID or fetch a fresh run snapshot after reconnect.

---

## 8. Data model extensions

Do not replace the existing tables. Add schema migrations only after reviewing the current local DB and backup plan.

Potential additions required for complete web functionality:

### `dataset_registry`

Stores dataset logical identity, source, description and current active version.

### `dataset_versions`

Stores immutable version/revision, relative artifact path, content hash, schema version, provenance, license and validation summary.

### `annotation_sessions`

Stores opaque session ID, item ID, server-side presentation order/identity map, state, creation/expiry timestamps and re-grade indicator. Never return its private mapping fields from the API.

### `web_jobs`

Stores durable job ID, run ID, job type, payload/config hash, state, attempt number, worker lease, heartbeat, progress and sanitized error state.

### `run_events`

Stores ordered durable events for run monitoring and SSE replay.

### `prompt_templates` (optional)

Stores prompt name, version, content hash and body if prompt management is approved for the first release. Otherwise use the existing prompt files as read-only choices.

Migration requirements:

- Versioned, idempotent migrations.
- Back up `results/judge_audit.db` before migration.
- Never drop existing tables or overwrite historical rows.
- Test migration against an empty DB and a copy of a populated DB.
- Add indexes for run/time/state/item lookup paths.
- Enable foreign keys.
- Keep all timestamps UTC ISO-8601.

---

## 9. Truthfulness and data integrity

- A value with unknown cost must show unknown, not `$0.00`.
- A model response with no token usage must show `Not reported`.
- A run without completed metrics must show `Metrics pending`.
- No sample size means no confidence interval.
- A gate state `INCONCLUSIVE` must remain inconclusive in every page.
- Demo mode must have a persistent visible `DEMO DATA` label and a separate namespace/database.
- Real runs and demo runs must never be pooled.
- The frontend must not recompute authoritative winners or Kappa as a second source of truth.
- Exported reports must link back to run ID and configuration snapshot.

---

## 10. Security requirements

### Local mode

- Bind backend to `127.0.0.1` by default.
- Use same-origin proxying or a strict local CORS allowlist.
- Do not expose local API to the public network by default.
- Keep API keys in backend environment variables.
- Do not return secret values to the frontend.

### Remote deployment mode

Public deployment is blocked until these are implemented:

- Authentication.
- Workspace/user ownership on every resource.
- Authorization checks on all dataset, run, annotation and report IDs.
- Secret storage/encryption or a managed secret vault.
- Per-user request and spend limits.
- TLS and secure cookie/session settings.
- CSRF protection where cookie auth is used.
- Upload scanning/limits and safe storage.
- Audit logs for sensitive actions.
- No shared writable SQLite DB across multiple application instances or network filesystems.

Do not call a local single-user implementation production-ready for multi-user internet exposure.

---

## 11. Functional definition of done

A page is functionally complete only if:

- Every visible button maps to a real API/use case.
- Every form validates client-side and server-side.
- Loading, empty, error and populated states exist.
- API failure preserves safe user input.
- Successful actions are confirmed only after persistence.
- Data shown matches persisted records.
- No critical data leaks to the browser.
- All route transitions work.
- Refreshing a run or annotation session restores valid state.
- Tests cover success and failure cases.
