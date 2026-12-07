# JudgeLab Web Platform — Implementation Plan

**Document type:** Architecture, migration and delivery plan  
**Repository:** `https://github.com/Sarasbari/llm-as-a-judge-audit`  
**Status:** Proposed extension; implementation requires explicit developer approval  
**Companion documents:** `UI_UX_SPEC.md`, `FUNCTIONAL_SPEC.md`, `DESIGN_QA.md`

---

## 1. Objective

Add a polished web application to the existing LLM-as-a-Judge evaluation framework.

The existing Python package and CLI remain supported. The web application becomes another interface to the same application services.

**Do not rewrite the evaluator. Do not replace the CLI. Do not duplicate experiment logic in JavaScript.**

The primary engineering task is to extract reusable application use cases from the current CLI orchestration, expose them through FastAPI, run long jobs through a durable worker, and build the Next.js interface over the API.

---

## 2. Repository baseline

The public `main` branch inspected for this plan contains:

- Python package at `src/judge_audit/`.
- CLI entrypoint `judge_audit.cli:app`.
- `pyproject.toml` with Python `>=3.12`.
- `httpx`, `matplotlib`, `pydantic`, `pyyaml`, `typer` base dependencies.
- `uv.lock`.
- Configurations in `configs/`.
- Prompt templates in `prompts/`.
- Data in `data/`.
- Results in `results/`.
- Tests in `tests/`.
- Research and learning docs under `docs/`.

The current CLI orchestrates evaluation use cases in `src/judge_audit/cli.py`. Long-running async functions are called from CLI handlers using `asyncio.run()`. FastAPI handlers must not call these Typer handlers or nest `asyncio.run()` inside the running ASGI event loop.

Current DB schema is owned by `judge_audit.infrastructure.db.AuditDatabase` and includes experiment runs, items, candidate responses, cache entries, model calls, human annotations, judge evaluations, experiment results and computed metrics.

The `judge_audit.annotation.blind` module already provides `prepare_blind_pair`, `record_human_annotation`, re-grade item selection and terminal workflow helpers. Reuse the domain logic. Add a web-specific session/presentation layer without exposing its private identity mapping.

**Repository inspection is not a substitute for checking the developer's actual local working tree.** At implementation start, run `git status`, inspect the current branch and compare the local code with the target branch before modifying anything.

---

## 3. Target architecture

### 3.1 High-level flow

```mermaid
flowchart TD
    B[Browser: Next.js] -->|REST / SSE| API[FastAPI]
    API --> APP[Application Services]
    APP --> DOMAIN[Existing judge_audit modules]
    APP --> DB[AuditDatabase / repositories]
    API --> Q[Durable Job Queue]
    Q --> W[Worker Process]
    W --> APP
    W --> DB
    APP --> P[Groq / Gemini / other providers]
    W --> E[Run Events]
    E -->|SSE replay| B
    DB --> R[Analytics / Report Services]
    R --> B
```

### 3.2 Technology choices

| Layer | Recommendation | Reason |
|---|---|---|
| Frontend | Next.js App Router + React + TypeScript | Structured multi-page application and typed UI |
| Styling | Tailwind CSS with custom CSS variables | Central design tokens and responsive styling |
| Components | Radix primitives / customized shadcn/ui patterns | Accessible primitives without accepting default visual styling |
| Icons | Lucide | Consistent, restrained iconography |
| Charts | Recharts | Interactive React charts and accessible composition |
| Server state | TanStack Query | Query caching, invalidation, mutations and polling |
| Form state | React Hook Form + Zod (where useful) | Complex experiment forms and local validation |
| API backend | FastAPI | Native Python integration and OpenAPI |
| Validation | Existing Pydantic v2 | Consistent backend validation |
| Persistence | Existing SQLite / `AuditDatabase` for local single-user mode | Preserve current results and avoid unnecessary migration |
| Background work | Separate worker process with durable job state | Long model calls must outlive HTTP requests |
| Live events | Server-Sent Events | One-way run-progress updates; simpler than WebSockets |
| API types | Generate TypeScript types from FastAPI OpenAPI | Prevent frontend/backend schema drift |
| Tests | pytest + frontend unit tests + Playwright | Verify domain, API and real browser workflows |

Do not blindly install the entire list. Inspect current dependency versions and add only packages used by an approved implementation phase.

### 3.3 Deployment profiles

#### Profile A — Local single-user application (first target)

- Frontend and FastAPI run locally.
- Backend binds to `127.0.0.1`.
- Existing SQLite database remains canonical.
- One worker process is the initial supported worker topology.
- Provider keys are read from backend environment variables.
- No public network exposure by default.
- CLI remains available.

This profile is suitable for local development and a personal portfolio demonstration.

#### Profile B — Remote multi-user deployment (separate approval)

Requires:

- Authentication and user/workspace ownership.
- Authorization at every resource boundary.
- PostgreSQL or another supported server database.
- Durable external queue/broker and independently deployed workers.
- Encrypted secret storage or managed secret service.
- Per-user quotas, rate limits and spend limits.
- TLS, CSRF/session controls, logging and operational monitoring.

Do not expose Profile A directly to the public internet and call it production-ready.

---

## 4. Proposed repository additions

Keep the existing `src/judge_audit/` package.

```text
llm-as-a-judge-audit/
├── frontend/                         # Next.js application
│   ├── src/
│   │   ├── app/
│   │   │   ├── (workspace)/
│   │   │   │   ├── layout.tsx
│   │   │   │   ├── page.tsx
│   │   │   │   ├── datasets/
│   │   │   │   ├── models/
│   │   │   │   ├── playground/
│   │   │   │   ├── experiments/
│   │   │   │   ├── annotation/
│   │   │   │   ├── runs/
│   │   │   │   ├── analytics/
│   │   │   │   ├── evaluations/
│   │   │   │   └── settings/
│   │   ├── components/
│   │   │   ├── layout/
│   │   │   ├── ui/
│   │   │   ├── data-display/
│   │   │   └── feedback/
│   │   ├── features/
│   │   │   ├── dashboard/
│   │   │   ├── datasets/
│   │   │   ├── models/
│   │   │   ├── playground/
│   │   │   ├── experiments/
│   │   │   ├── annotation/
│   │   │   ├── runs/
│   │   │   ├── analytics/
│   │   │   └── evaluations/
│   │   ├── lib/
│   │   │   ├── api/
│   │   │   ├── query/
│   │   │   ├── schemas/
│   │   │   └── formatters/
│   │   └── styles/
│   ├── public/
│   ├── package.json
│   └── ...
│
├── src/judge_audit/
│   ├── application/                   # New reusable use cases
│   │   ├── dashboard.py
│   │   ├── datasets.py
│   │   ├── models.py
│   │   ├── playground.py
│   │   ├── experiments.py
│   │   ├── annotations.py
│   │   ├── runs.py
│   │   ├── analytics.py
│   │   └── evaluations.py
│   ├── web_api/                       # New FastAPI transport layer
│   │   ├── main.py
│   │   ├── dependencies.py
│   │   ├── errors.py
│   │   ├── events.py
│   │   ├── schemas/
│   │   └── routes/
│   ├── web_jobs/                      # Durable job orchestration
│   │   ├── models.py
│   │   ├── repository.py
│   │   ├── dispatcher.py
│   │   └── worker.py
│   └── ...                            # Existing modules preserved
│
├── docs/web/
│   ├── UI_UX_SPEC.md
│   ├── FUNCTIONAL_SPEC.md
│   ├── IMPLEMENTATION_PLAN.md
│   └── DESIGN_QA.md
└── ...                                # Existing project files preserved
```

Names may be refined after inspecting actual modules. Do not move files merely to match this diagram if that creates unnecessary risk.

---

## 5. Application-service extraction

### Why this phase is mandatory

Current CLI handlers combine transport concerns (Typer options/output/exit codes) with use-case orchestration (loading config, creating executor, selecting models, running generators/judges, querying DB and building reports).

FastAPI must reuse use cases without depending on the CLI transport layer.

### Required outcome

Extract reusable services that accept typed arguments/dependencies and return typed result objects.

Example conceptual interface:

```python
class ExperimentService:
    async def generate_candidates(self, request: GenerateRequest) -> RunSummary:
        ...

    async def evaluate_baseline(self, request: JudgeRequest) -> RunSummary:
        ...

    async def run_position_audit(self, request: PositionAuditRequest) -> RunSummary:
        ...
```

This is an example contract, not approved code. Actual signatures must fit existing implementation and tests.

Rules:

- CLI handler parses options, calls the application service and formats terminal output.
- FastAPI route validates the request, calls the same application service or enqueues it and serializes the response.
- No business logic duplicated in `cli.py`, API routes or frontend.
- Preserve CLI command names, options, output semantics and exit codes where practical.
- Add regression tests before/refactoring and after.
- Keep provider construction, `ResilientExecutor`, `AsyncRateLimiter`, cache and DB wiring centralized.

---

## 6. Durable web job system

### 6.1 Why not run model calls in HTTP handlers?

Generation, judging and bias experiments can involve many network calls. They can outlast an HTTP timeout, consume quotas and need resume/cancel behavior. The API should create work, not hold the request open.

### 6.2 Initial local-worker design

- FastAPI validates and enqueues a job.
- A separate worker process polls/claims jobs.
- Each job references a persisted `experiment_runs` record or explicit run ID.
- Worker calls application services.
- Worker writes model calls, experiment results and run events.
- Frontend reads snapshot and subscribes to events.

A single worker is the initial SQLite-supported mode. SQLite WAL improves reader/writer concurrency but does not provide unrestricted multi-writer scaling. Keep transactions short.

### 6.3 Potential schema additions

Do not implement migrations until the current local DB has been copied/backed up and existing data tested.

`web_jobs` suggested fields:

- `job_id` primary key.
- `run_id` foreign key or stable link.
- `job_type`.
- `payload_json`.
- `state`.
- `attempt_number`.
- `worker_id`.
- `lease_expires_at_utc`.
- `heartbeat_at_utc`.
- `progress_completed`.
- `progress_total`.
- `error_json`.
- `created_at_utc` / `updated_at_utc`.

`run_events` suggested fields:

- `event_id` monotonic or ordered key.
- `run_id`.
- `job_id`.
- `event_type`.
- `payload_json`.
- `created_at_utc`.

`annotation_sessions` suggested fields:

- opaque `session_id`.
- `run_id` / queue reference.
- `item_id`.
- server-side `presentation_order_json`.
- server-side `identity_mapping_json`.
- state and expiry.
- `is_regrade`.
- timestamps.

Dataset registry/version tables are optional but needed for persistent upload/version history. Do not fake versioning with a mutable filename.

### 6.4 Worker correctness

- Claim jobs atomically.
- Lease/heartbeat detects dead workers.
- A job's state transition is validated.
- Progress is persisted after safe units.
- Resume uses existing completed-item lookups/idempotency.
- Duplicate submission is prevented by idempotency key/unique constraint.
- Pause/cancel take effect at safe item boundaries.
- Provider calls already in flight may complete; report that honestly.
- Do not mark a run successful until work and required post-processing succeed.

---

## 7. FastAPI backend

### 7.1 Dependencies

Add FastAPI and Uvicorn through an optional dependency group such as `[project.optional-dependencies].web`, after discussing impact. Keep CLI installation lean and stable.

Use existing Pydantic v2 models where appropriate. Do not create duplicate scoring models that drift from the domain rubric.

### 7.2 Route modules

Suggested:

- `routes/health.py`
- `routes/dashboard.py`
- `routes/datasets.py`
- `routes/models.py`
- `routes/playground.py`
- `routes/experiments.py`
- `routes/annotations.py`
- `routes/runs.py`
- `routes/analytics.py`
- `routes/evaluations.py`
- `routes/settings.py`

Routes should remain thin. They parse/validate input, check authorization, call application services and return schemas.

### 7.3 API documentation

- Use FastAPI OpenAPI.
- Generate TypeScript types from the OpenAPI schema.
- Do not manually duplicate every API type without a generation/check step.
- Keep `/docs` and OpenAPI access enabled in development; decide production exposure after deployment security is designed.

### 7.4 Async correctness

- Do not block the event loop with synchronous SQLite access, filesystem reads or blocking model calls.
- Existing async DB wrappers use `asyncio.to_thread`; reuse or formalize this behavior.
- Do not call `asyncio.run()` in a FastAPI request.
- Do not keep a single SQLite connection open globally across unrelated request/task contexts unless explicitly designed and tested.

---

## 8. Frontend implementation

### 8.1 Foundation first

1. Create frontend package and lockfile.
2. Define typography, color, spacing, radius and shadow tokens.
3. Build AppShell, Sidebar, Topbar, PageHeader and responsive container.
4. Build reusable data/feedback/form primitives.
5. Add API client and generated OpenAPI types.
6. Add query/cache/error conventions.
7. Build pages in the order below.

### 8.2 Page build order

1. Overview — validates visual system and real summary data.
2. Datasets — validates data tables, upload and validation patterns.
3. Models — validates configuration/status representation.
4. Playground — validates provider call and response rendering.
5. Experiment Builder — validates form complexity and launch workflow.
6. Run Monitor — validates durable job/SSE flow.
7. Annotation Studio — validates the most sensitive blind workflow.
8. Analytics — validates metrics and chart system.
9. Failure Inspector — validates trace/record inspection.
10. Settings — validates safe local configuration status.

It is acceptable to prioritize Annotation Studio earlier if human grading is the immediate workflow. Do not skip the app shell and API contract.

### 8.3 Client-side state

- Server state: TanStack Query or a deliberately selected equivalent.
- Form state: React Hook Form/Zod only where complexity justifies it.
- Temporary UI state: React state/context.
- Do not duplicate the SQLite/database model in browser state.
- After mutations, invalidate relevant queries.
- Do not trust client values for winner derivation, permissions, cost or annotation identity.

### 8.4 SSE

- Open SSE only on active run detail pages.
- Fetch a full snapshot before connecting.
- Reconnect with backoff.
- On reconnect, request fresh snapshot and resume event stream.
- Clean up the stream on navigation/unmount.
- Do not create a permanent connection for every page.

---

## 9. Data persistence and migration

### 9.1 Preserve current SQLite

Default DB path remains `results/judge_audit.db` unless configuration explicitly sets another path.

Do not initialize an empty second DB simply because FastAPI starts from another working directory. Resolve paths from explicit application configuration, not current process CWD assumptions.

### 9.2 Migration process

1. Identify all schema versions and current `init_schema()` behavior.
2. Back up an existing populated DB.
3. Create an explicit migration mechanism or ordered idempotent migration functions.
4. Test from empty DB.
5. Test migration from a copy of a real DB.
6. Verify existing row counts, run records, evaluations, annotations and cache entries remain intact.
7. Run existing test suite.
8. Document rollback/recovery steps.

Do not drop or rewrite existing tables to make the UI easier.

### 9.3 Dataset imports

For persistent uploaded datasets, use immutable artifact files plus registry/version metadata. The existing `items` table has a stable `item_id`; ensure item IDs cannot collide across imported datasets/versions. Choose namespacing or a documented stable composite identity before inserting.

---

## 10. Security and runtime configuration

### Local mode

- Default backend bind: `127.0.0.1`.
- Provider keys read server-side from environment variables.
- Browser never sees API keys.
- Strict allowed origin or same-origin reverse proxy.
- Upload path cannot be controlled by user filename.
- Limit upload size and parsing resources.
- Redact credentials and sensitive prompt fields from logs where configured.

### Remote mode

Do not deploy publicly until authentication, authorization, resource ownership, CSRF/session protection, TLS, secret management, per-user budgets and database/queue topology are implemented.

### Configuration

Use one explicit app configuration for:

- DB path.
- Track A/B paths.
- Provider/model config paths.
- API bind/port.
- CORS/allowed origin.
- Worker count.
- Job lease/heartbeat.
- Upload limits.
- Request limits.
- Local/remote deployment mode.

Never expose server file system paths beyond safe diagnostic information.

---

## 11. Observability

Every web request should have a request ID.

Every job should have:

- job ID.
- run ID.
- current stage.
- progress completed/total where known.
- provider call counters.
- error category.
- timestamps.

Reuse the existing `model_calls` telemetry for provider usage. Add run/job events for lifecycle information; do not copy every model-call row into a second telemetry store.

UI must show unknown cost as unknown, not zero.

---

## 12. Testing strategy

### Backend unit tests

- Application services.
- Request/response schemas.
- Dataset import validation.
- Annotation session secrecy.
- State transition rules.
- Idempotency.
- Event serialization.

### Backend integration tests

- FastAPI TestClient/ASGI client.
- Existing temporary SQLite database.
- Mock provider only.
- Background worker with controlled scheduler.
- SSE event sequence and reconnect snapshot.
- Migration against empty and populated fixture DBs.

### Frontend tests

- Shared component states.
- Form validation.
- Query loading/error/empty states.
- Annotation view does not render identities.
- Chart data labels/formatting.
- Route navigation.

### End-to-end tests

1. Start local app with mock providers.
2. Load dashboard with no runs.
3. Validate existing datasets.
4. Inspect model registry.
5. Run mock playground comparison.
6. Create a mock candidate generation/judge run.
7. Observe progress through SSE.
8. Complete blind annotation and inspect network payload for identity leakage.
9. Open analytics and verify Track A/Track B separation.
10. Open a failure detail.
11. Export report.

No paid provider keys should be required for CI.

---

## 13. Delivery phases and approval gates

### Phase 0 — Local repository audit (no code changes)

- Check Git branch and working tree.
- Read current `AGENTS.md`, project docs and module map.
- Run existing tests/lint/type checks.
- Record exact current command and database behavior.
- Confirm database backup and local DB location.

**Gate:** User approves the current-state map and service extraction plan.

### Phase 1 — Application-service extraction

- Extract use cases from Typer handlers.
- Keep CLI behavior intact.
- Add regression tests.

**Gate:** CLI quickstart and existing tests still pass; service methods are reusable without Typer.

### Phase 2 — Durable worker/job foundation

- Add approved schema migration(s).
- Add job repository, state transitions, worker and run events.
- Add pause/resume/cancel only with tested safe-boundary semantics.

**Gate:** Mock jobs survive restart and resume without duplicate completed model calls.

### Phase 3 — FastAPI backend

- Add optional web dependency group.
- Implement health, dashboard, models, datasets and run APIs.
- Add OpenAPI contract and API tests.

**Gate:** API works using temporary DB and mock provider; secrets are not exposed.

### Phase 4 — Frontend design system and shell

- Add Next.js frontend.
- Implement design tokens, typography, AppShell, Sidebar, Topbar and common components.
- Validate at desktop/tablet/mobile widths.

**Gate:** Visual QA passes before building all page features.

### Phase 5 — Functional pages

- Implement each page using the corresponding API.
- Use real data and true empty/error states.
- Add loading behavior and accessibility.

**Gate:** Every visible control has working behavior and tests.

### Phase 6 — End-to-end integration

- Run full mock workflow.
- Verify annotation blinding.
- Verify progress and resume.
- Verify reports and track separation.
- Run backend/frontend quality gates.

**Gate:** All acceptance workflows pass.

### Phase 7 — Optional remote deployment hardening

- Authentication and authorization.
- PostgreSQL and durable broker.
- Secret management.
- Deployment and operational monitoring.

**Gate:** Security review and deployment checklist pass. Not assumed in local-first release.

---

## 14. Existing commands that must remain usable

At minimum preserve these existing checks and CLI operations:

```bash
uv sync --group dev
uv run pytest -v
uv run ruff check .
uv run ruff format --check .
uv run mypy src

uv run judge-audit init
uv run judge-audit data validate --expected-per-category 2
uv run judge-audit generate --mock --limit 4 --run-id demo_run
uv run judge-audit judge --mock --run-id demo_run
uv run judge-audit audit position --mock --run-id demo_run
uv run judge-audit audit repeatability --mock --run-id demo_run
uv run judge-audit report --run-id demo_run
```

Run the exact commands supported by the actual working tree. Do not assume a public snapshot exactly matches local files.

---

## 15. Definition of complete web integration

- Existing CLI remains usable.
- Existing research/evaluation modules remain authoritative.
- FastAPI and CLI share application services.
- Long jobs execute outside request handlers.
- Run state survives refresh/restart.
- Annotation identity is private server-side.
- Frontend never calls providers directly.
- Every page has real loading/empty/error/populated states.
- Every visible action works or is clearly disabled with a reason.
- Actual results only; demo data separately labelled.
- API schemas are typed and documented.
- Unit, integration and E2E tests pass.
- Local security boundaries are documented.
- Public deployment is blocked until remote security requirements are complete.
