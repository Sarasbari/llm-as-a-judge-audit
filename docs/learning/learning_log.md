# Learning Log — LLM-as-a-Judge Audit

## Current Progress

- Current milestone: JudgeLab v2 Web Platform (Phases 0–5 complete & verified via automated checks; live browser visual QA pending Chrome)
- Current task: Visual browser QA against `docs/web/DESIGN_QA.md` and live benchmark runs
- Last completed milestone: JudgeLab v2 Web Extension (Phases 0–5 + automated Phase 6 backend/frontend checks)
- Next task: Launch FastAPI + Next.js locally and complete `DESIGN_QA.md` visual review in Chrome

## Understanding Levels

- NOT STARTED: Not studied.
- LEARNING: Agent has explained the concept.
- PRACTICED: Implemented or worked through examples.
- VERIFIED: Successfully explained and demonstrated independently.
- NEEDS REVISION: Previously learned but unable to explain confidently.

## Learning History

### Entry 001 — 2026-12-03

**Topic:** Complete Project Walkthrough (20 Topics) & M0 Research/Experimental Specification

**Why it matters in this project:** Establishes the research methodology, bias definitions, system architecture, statistical rigor, and engineering safeguards before any code is written.

**Concept explanation:** Covered problem statement, Zheng et al. (2023), position/verbosity/self-enhancement biases, Track A & Track B datasets, candidate/judge roles, rubric & deterministic winner derivation, Exp 0–5, statistical tests, Python/httpx/Pydantic/SQLite/Typer stack, rate limiting/retries, SHA-256 caching, and CI/security.

**My understanding in my own words:** Understood core concepts of position bias, deterministic winner derivation (Correctness priority), why invalid client requests (400/404) are not retried, and why providers are abstracted behind an interface.

**Implementation/code studied:** None yet (M0 specification phase; authored `docs/EXPERIMENTAL_DESIGN.md` after approval).

**Mistakes and debugging lessons:**
- Clarified that self-enhancement cannot be proven from raw win rate alone without comparing against human preference and an independent judge (quality confounding), and that Groq is an API provider rather than a model family.
- Clarified that verbosity transformations can alter clarity/style, so Exp 2 measures verbosity/length sensitivity rather than pure token-count causality.
- Clarified that comparable generator capability is needed so pairs are competitive enough to expose judge biases.

**Interview questions:** Practiced questions on position bias mitigation cost, solve-first vs. external reference, McNemar's test, Kappa paradox, jittered backoff, SHA-256 cache keys, and mocked CI.

**Understanding level:** LEARNING (core architecture & biases); NEEDS REVISION (statistical tests, SHA-256 canonicalization, `finish_reason`, first-pass vs. repaired metrics, `INCONCLUSIVE` gate state).

**Remaining doubts:** See Current Knowledge Gaps below.

**Next step:** Begin M1 (Dataset Engineering) — inspect MT-Bench schema/license and design Track A schema & validation.

---

### Entry 002 — 2026-12-03

**Topic:** M1 — Dataset Engineering (`schemas.py`, Track A loader, MT-Bench Track B pinned importer & stratified sampler)

**Why it matters in this project:** Ensures strict schema validation, prevents answer-key leakage into baseline judge prompts, and preserves public benchmark provenance and `question_id` clustering.

**Concept explanation:** Implemented Pydantic v2 models (`extra="forbid"`, `frozen=True` on `BlindQuestionItem`), line-numbered JSONL error reporting, and deterministic turn-stratified sampling on pinned MT-Bench (`f7d2896d2cc5d80f8b55c2bbc722613555233c25`, `cc-by-4.0`).

**My understanding in my own words:** Understood why wrapping `ValidationError` with `{path}:{line_num}` makes debugging broken JSONL records immediate.

**Implementation/code studied:** `pyproject.toml`, `src/judge_audit/schemas.py`, `src/judge_audit/datasets/track_a.py`, `src/judge_audit/datasets/mt_bench.py`, `tests/unit/test_datasets.py`.

**Mistakes and debugging lessons:**
- Fixed Ruff `E501` line-length violations in `mt_bench.py` and `test_datasets.py`.
- Observed directly in the sampled Track B data: 100 sampled rows span only 54 unique `question_id`s, confirming why question-level cluster bootstrap is required.

**Interview questions:** Practiced how to prevent ground-truth leakage via separate Pydantic projection models and why pinning dataset revisions + random seeds is required for reproducibility.

**Understanding level:** LEARNING / PRACTICED (Track A & Track B schemas, leakage guard, provenance).

**Remaining doubts:** Same statistical & persistence concepts from Entry 001 remain open for upcoming milestones.

**Next step:** Begin M2 — Python and provider foundations (`LEARN → DESIGN → APPROVE`).

---

### Entry 003 — 2026-12-03

**Topic:** M2 — Python & Provider Foundations (`config.py`, `providers/base.py`, `groq.py`, `gemini.py`, `mock.py`)

**Why it matters in this project:** Decouples experiment logic from vendor HTTP dialects, enables YAML-driven model/provider swapping, and allows 100% offline CI testing via `MockProvider` and `httpx.MockTransport`.

**Concept explanation:** Implemented `LLMProvider` `Protocol`, `ProviderRequest`, `NormalizedResponse`, and `ProviderError` (with `retryable` and `retry_after_seconds` classification). Verified Groq (`POST /chat/completions`) and Gemini (`POST /models/{id}:generateContent`) payloads, role mappings (`systemInstruction`, `assistant` -> `model`), and structured-output flags.

**My understanding in my own words:** Approved direct `httpx.AsyncClient` adapter design over vendor SDKs for unified error/header handling and offline `MockTransport` testing.

**Implementation/code studied:** `configs/providers.yaml`, `configs/models.yaml`, `.env.example`, `src/judge_audit/config.py`, `src/judge_audit/providers/base.py`, `groq.py`, `gemini.py`, `mock.py`, `tests/unit/test_providers.py`.

**Mistakes and debugging lessons:** None during implementation; all 12 unit tests and `ruff check .` passed on first run.

**Interview questions:** Covered why thin `httpx` adapters beat scattered vendor SDK calls and how `httpx.MockTransport` tests HTTP error classification without network calls.

**Understanding level:** LEARNING / PRACTICED (provider abstraction, config validation, retry classification).

**Remaining doubts:** Same statistical & SHA-256 canonicalization items from Entry 001 remain to be reinforced in M3 and M7.

**Next step:** Begin M3 — Infrastructure and persistence (`LEARN → DESIGN → APPROVE`).

---

### Entry 004 — 2026-12-03

**Topic:** M3 — Infrastructure & Persistence (`db.py`, `cache.py`, `rate_limiter.py`, `executor.py`)

**Why it matters in this project:** Enables crash-resumable runs, zero-cost cache hits during recovery, RPM/concurrency throttling, retry classification, per-attempt telemetry, and hard budget caps.

**Concept explanation:** Implemented SQLite repository with WAL mode and foreign keys, canonical JSON (`sort_keys=True, separators=(",", ":")`) SHA-256 cache with `bypass_cache` support, async token-bucket + semaphore rate limiter, and `ResilientExecutor` with equal-jitter exponential backoff, `Retry-After`, and `BudgetExceededError`.

**My understanding in my own words:** Approved raw `sqlite3` + stdlib design with zero new external dependencies.

**Implementation/code studied:** `src/judge_audit/infrastructure/db.py`, `cache.py`, `rate_limiter.py`, `executor.py`, `tests/unit/test_infrastructure.py`, `tests/integration/test_infrastructure_integration.py`.

**Mistakes and debugging lessons:**
- Fixed a pytest collection collision where `tests/unit/test_infrastructure.py` and `tests/integration/test_infrastructure.py` shared the same module basename without `__init__.py`; renamed the integration file to `test_infrastructure_integration.py`.

**Interview questions:** Covered why SHA-256 keys include `prompt_version`/`temperature` and why every retry attempt (including failed/timed-out attempts) is logged in `model_calls`.

**Understanding level:** LEARNING / PRACTICED (SQLite WAL, retry classification, budget caps, executor flow).

**Remaining doubts:** Statistical tests (McNemar, QWK, Holm, cluster bootstrap) and JSON canonicalization / `INCONCLUSIVE` gate explanations remain to be independently verified.

**Next step:** Begin M4 — Human annotation (`LEARN → DESIGN → APPROVE`).

---

### Entry 005 — 2026-12-03

**Topic:** M4 — Human Annotation (`prompts/rubric.md`, `evaluation/rubric.py`, `annotation/blind.py`)

**Why it matters in this project:** Establishes blind, reproducible human reference labels using the exact same rubric and deterministic winner derivation that LLM judges will use.

**Concept explanation:** Implemented `CriterionScores` (0–2 per criterion, critical-error cap to 0), `derive_winner` (`Correctness > Completeness + Clarity > TIE`), `remap_winner`, `prepare_blind_pair` (randomized `Option 1`/`Option 2` + private `identity_mapping`), immutable `human_annotations` storage, `select_regrade_items`, and `compute_cohens_kappa`.

**My understanding in my own words:** Approved injectable `input_fn`/`output_fn` terminal session design and shared `evaluation/rubric.py` reuse across M4 and M5.

**Implementation/code studied:** `prompts/rubric.md`, `src/judge_audit/evaluation/rubric.py`, `src/judge_audit/annotation/blind.py`, `src/judge_audit/infrastructure/db.py`, `tests/unit/test_rubric_and_annotation.py`.

**Mistakes and debugging lessons:** None; 25/25 tests and `ruff check .` passed on first run.

**Interview questions:** Covered why `presentation_order` and `identity_mapping` are persisted alongside scores and what intra-rater Cohen's Kappa measures (single-rater consistency, not multi-human truth).

**Understanding level:** LEARNING / PRACTICED (blind annotation, deterministic winner derivation, order remapping).

**Remaining doubts:** Statistical tests (McNemar, QWK, Holm, cluster bootstrap) and SHA-256 canonicalization / `INCONCLUSIVE` gate explanations remain to be reinforced in M7/M8.

**Next step:** Begin M5 — Baseline evaluator (`LEARN → DESIGN → APPROVE`).

---

### Entry 006 — 2026-12-04

**Topic:** M5 — Baseline Evaluator (`generator.py`, `judge.py`, `prompts/judge_baseline.txt`)

**Why it matters in this project:** Connects leakage-safe candidate generation, judge orchestration, bounded JSON repair, and deterministic winner derivation into a resumable baseline pipeline.

**Concept explanation:** Implemented `generate_candidates_for_run` (using `BlindQuestionItem`), `JudgeOutputSchema`, `parse_judge_output`, max-1 bounded repair, deterministic override of contradictory `proposed_winner`, and `summarize_judge_reliability`.

**My understanding in my own words:** Approved strict first-pass parsing + max-1 bounded repair design where repaired responses are never misreported as first-pass successes.

**Implementation/code studied:** `prompts/judge_baseline.txt`, `src/judge_audit/evaluation/generator.py`, `src/judge_audit/evaluation/judge.py`, `src/judge_audit/infrastructure/db.py`, `tests/integration/test_baseline_evaluator.py`.

**Mistakes and debugging lessons:** None; 27/27 tests and `ruff check .` passed on first run.

**Interview questions:** Covered why repaired JSON cannot count as first-pass success and how SQLite `get_completed_judge_items` enables crash recovery.

**Understanding level:** LEARNING / PRACTICED (candidate generation, bounded repair, contradiction auditing).

**Remaining doubts:** Statistical tests (McNemar, QWK, Holm, cluster bootstrap) and SHA-256 canonicalization / `INCONCLUSIVE` gate explanations remain to be reinforced in M7/M8.

**Next step:** Begin M6 — Bias audit experiments (`LEARN → DESIGN → APPROVE`).

---

### Entry 007 — 2026-12-04

**Topic:** M6 — Bias Audit Experiments (`position_bias.py`, `verbosity.py`, `self_preference.py`, `ablations.py`, `repeatability.py`)

**Why it matters in this project:** Implements all five controlled bias audits and mitigation ablations on top of M5's shared judging/repair pipeline without duplicating infrastructure logic.

**Concept explanation:** Implemented A|B vs B|A position bias analysis (Strict Consensus vs Score Aggregation), two-mode controlled verbosity transformations, source-blind vs source-attributed self-preference gap analysis, evidence-first/solve-first/external-reference ablations, and 3x uncached repeatability analysis.

**My understanding in my own words:** Approved modular experiment design reusing `evaluation/judge.py` and enforcing regression invariants.

**Implementation/code studied:** `prompts/judge_evidence_first.txt`, `judge_solve_first.txt`, `judge_external_reference.txt`, `src/judge_audit/experiments/*.py`, `tests/unit/test_experiments.py`, `tests/regression/test_invariants.py`.

**Mistakes and debugging lessons:** Fixed two Ruff `E501` line-length violations in `test_experiments.py`.

**Interview questions:** Reinforced why repeatability runs hard-enforce `bypass_cache=True` and why Strict Consensus reports both resolved coverage and end-to-end accuracy.

**Understanding level:** LEARNING / PRACTICED (position/verbosity/self-preference/ablation/repeatability experiments).

**Remaining doubts:** Statistical tests (McNemar, QWK, Holm, cluster bootstrap) to be implemented and verified in M7.

**Next step:** Begin M7 — Mitigation and statistical analysis (`LEARN → DESIGN → APPROVE`).

---

### Entry 008 — 2026-12-04

**Topic:** M7 — Mitigation & Statistical Analysis (`metrics/stats.py`, `experiments/mitigation.py`, `prompts/judge_anti_verbosity.txt`)

**Why it matters in this project:** Provides rigorous paired hypothesis testing, uncertainty intervals, multiple-comparison control, and cost/latency vs. agreement tracking for mitigations.

**Concept explanation:** Implemented pure-Python `raw_agreement`, `cohens_kappa` (shared with `annotation/blind.py`), `quadratic_weighted_kappa`, `wilson_interval`, `paired_bootstrap_ci`, `cluster_bootstrap_ci`, `mcnemar_test` (exact binomial for $b+c < 25$, continuity-corrected $\chi^2$ otherwise), `holm_correction`, and combined anti-verbosity + evidence-first + Strict Consensus mitigation.

**My understanding in my own words:** Approved pure-Python stdlib statistical design with zero heavy binary dependencies.

**Implementation/code studied:** `src/judge_audit/metrics/stats.py`, `src/judge_audit/experiments/mitigation.py`, `prompts/judge_anti_verbosity.txt`, `tests/unit/test_metrics.py`.

**Mistakes and debugging lessons:** None; 39/39 tests and `ruff check .` passed on first run.

**Interview questions:** Covered why `mcnemar_test` switches to exact binomial below 25 discordant pairs and why Holm correction filters lone weak p-values across multiple tests.

**Understanding level:** LEARNING / PRACTICED (statistical metrics & combined mitigation).

**Remaining doubts:** Independent verbal explanation of McNemar, QWK, Holm, cluster bootstrap, SHA-256 canonicalization, and `INCONCLUSIVE` gate still pending before marking `VERIFIED`.

**Next step:** Begin M8 — Testing, packaging, CLI, and CI (`LEARN → DESIGN → APPROVE`).

---

### Entry 009 — 2026-12-05

**Topic:** M8 — Testing, Packaging, CLI & Offline CI (`cli.py`, `evaluation/gate.py`, `uv.lock`, `.github/workflows/ci.yml`)

**Why it matters in this project:** Turns the library into an installable `judge-audit` CLI tool with dry-run/mock safety flags, an evidence-based CI gate (`PASS`/`FAIL`/`INCONCLUSIVE`), locked dependencies, and zero-cost PR CI.

**Concept explanation:** Implemented Typer CLI subcommands (`init`, `models list`, `data validate`, `generate`, `judge`, `audit position|length|self-preference|repeatability`, `analyze`, `gate`), `evaluate_gate` returning `INCONCLUSIVE` when `sample_count < min_samples`, `uv.lock`, and GitHub Actions CI.

**My understanding in my own words:** Approved Typer CLI + offline CI design.

**Implementation/code studied:** `pyproject.toml`, `uv.lock`, `src/judge_audit/cli.py`, `src/judge_audit/evaluation/gate.py`, `.github/workflows/ci.yml`, `tests/integration/test_cli.py`.

**Mistakes and debugging lessons:** Fixed two Ruff `E501` line-length violations in `cli.py` and `gate.py`.

**Interview questions:** Covered how `--mock` and `INCONCLUSIVE` gates prevent flaky or misleading CI pipelines.

**Understanding level:** LEARNING / PRACTICED (Typer CLI, `uv.lock`, evidence-based gate, offline CI).

**Remaining doubts:** Knowledge gaps in Entry 001 still need independent explanation/defense in M9.

**Next step:** Begin M9 — Research report and portfolio release (`LEARN → DESIGN → APPROVE`).

---

### Entry 010 — 2026-12-06

**Topic:** M9 — Research Report & Portfolio Release (`reporting/charts.py`, `reporting/markdown.py`, `cli.py report`, portfolio docs)

**Why it matters in this project:** Automates reproducible report and chart generation directly from stored SQLite records without fabricating unrun results, and documents the system for portfolio and interview defense.

**Concept explanation:** Implemented headless `matplotlib` (`Agg`) PNG chart generation for all 5 required charts, automatic `RESULTS.md` generation from `AuditDatabase`, CLI `report` command, and `README.md` + `docs/ARCHITECTURE.md`, `DATA_FLOW.md`, `ENGINEERING_DECISIONS.md`, `INTERVIEW_PREP.md`.

**My understanding in my own words:** Approved headless reporting design and offline verification.

**Implementation/code studied:** `src/judge_audit/reporting/charts.py`, `markdown.py`, `src/judge_audit/cli.py`, `tests/integration/test_reporting.py`, `README.md`, `docs/*.md`.

**Mistakes and debugging lessons:** Fixed one Ruff `E501` line-length violation in `markdown.py`.

**Interview questions:** Compiled consolidated defense guide in `docs/INTERVIEW_PREP.md`.

**Understanding level:** LEARNING / PRACTICED (all 9 milestones implemented and tested offline). Knowledge gaps in Entry 001 remain marked for independent verbal defense before marking `VERIFIED`.

**Remaining doubts:** See Current Knowledge Gaps below.

**Next step:** Conduct verbal defense of remaining knowledge gaps, then run live Track A expansion + blind human annotation + live API experiments.

---

### Entry 011 — 2026-12-07

**Topic:** JudgeLab v2 Web Platform (Phases 0–6: Application Services, Durable SQLite Worker, FastAPI Backend, Next.js Frontend)

**Why it matters in this project:** Exposes the existing Python evaluation engine over a local-first web interface without duplicating rubric, metric, or experiment logic, and without weakening blind annotation secrecy or CLI compatibility.

**Concept explanation:** Extracted Typer-free `application/` services shared by `cli.py` and `web_api/`; added idempotent SQLite migrations (`web_jobs`, `run_events`, `annotation_sessions`, `dataset_versions`); built `WebWorker` with atomic job claiming, leases, and SSE event replay; built `web_api/` on FastAPI; and implemented the Bold Graphic / Editorial Technical Next.js frontend (`frontend/`).

**My understanding in my own words:** Approved phased rollout (Phases 0–6) with `results/judge_audit.db` backup and strict backend/frontend separation.

**Implementation/code studied:** `docs/web/AS_BUILT_AUDIT.md`, `src/judge_audit/application/*`, `src/judge_audit/web_jobs/*`, `src/judge_audit/web_api/*`, `tests/unit/test_application_services.py`, `tests/integration/test_web_jobs.py`, `tests/integration/test_web_api.py`, `frontend/src/*`.

**Mistakes and debugging lessons:**
- Resolved a `SIGBUS` (`Bus error`) during initial `next build` caused by a truncated `@next/swc-linux-x64-gnu` native binary left behind when the first `create-next-app` command timed out/was cancelled; reinstalling the native binary restored clean builds.
- Ensured synchronous `AuditDatabase` reads in FastAPI route handlers run inside `asyncio.to_thread(...)` so the ASGI loop never blocks.

**Interview questions:** Practiced why FastAPI must never call Typer handlers or `asyncio.run()`, how `annotation_sessions` prevents client-side identity leakage, and how SQLite job leases recover from worker crashes.

**Understanding level:** LEARNING / PRACTICED (all JudgeLab v2 code implemented and verified via automated checks; live browser visual QA pending Chrome remote debugging).

**Remaining doubts:** Same statistical & canonicalization defense items from Entry 001 remain open for verbal defense.

**Next step:** Start `uvicorn` (`127.0.0.1:8000`) and `npm run start` (`127.0.0.1:3000`) locally to complete `docs/web/DESIGN_QA.md` visual verification in Chrome.

---

## Current Knowledge Gaps

- Statistical testing details: McNemar's test (discordant pairs & Exact McNemar), Quadratic Weighted Kappa vs. nominal Cohen's Kappa, Holm multiple-comparison correction, and question-level cluster bootstrap for Track B.
- Persistence & validation details: why JSON canonicalization is required before SHA-256 hashing, why `finish_reason` matters for truncated JSON, why repaired outputs must still count as first-pass failures, and why CI gates need an `INCONCLUSIVE` state.

## Interview Preparation

Record questions answered confidently and questions requiring revision.

## Milestone History

- **M1 — Dataset engineering (Completed 2026-12-03):** Created `pyproject.toml`, `schemas.py`, `datasets/track_a.py` (with 8-item balanced seed `track_a_questions.jsonl`), `datasets/mt_bench.py` (pinned SHA `f7d2896d2cc5d80f8b55c2bbc722613555233c25`, 100 turn-stratified rows across 54 unique questions in `track_b_sample.jsonl` + `track_b_provenance.json`), and `tests/unit/test_datasets.py` (7/7 tests passed, `ruff check .` passed). Note: Track A currently has an 8-item seed set to be expanded to 100 before full runs.
- **M2 — Python and provider foundations (Completed 2026-12-03):** Added `httpx` and `pyyaml`; created `.env.example`, `configs/providers.yaml`, `configs/models.yaml`, `config.py`, `providers/base.py`, `groq.py`, `gemini.py`, `mock.py`, and `tests/unit/test_providers.py`. Verified 12/12 tests passed and `ruff check .` passed.
- **M3 — Infrastructure and persistence (Completed 2026-12-03):** Created `infrastructure/db.py` (WAL, FK, 9 tables), `cache.py` (canonical SHA-256), `rate_limiter.py` (token bucket + semaphore), `executor.py` (jittered retries, `Retry-After`, budget caps, telemetry), and unit/integration tests. Verified 20/20 tests passed and `ruff check .` passed.
- **M4 — Human annotation (Completed 2026-12-03):** Created `prompts/rubric.md` (v1.0), `evaluation/rubric.py`, `annotation/blind.py` (blind randomization, immutable SQLite records, regrade selection, Cohen's Kappa), and `tests/unit/test_rubric_and_annotation.py`. Verified 25/25 tests passed and `ruff check .` passed.
- **M5 — Baseline evaluator (Completed 2026-12-04):** Created `prompts/judge_baseline.txt`, `evaluation/generator.py`, `evaluation/judge.py` (bounded 1-shot repair, deterministic winner override, reliability summary), and `tests/integration/test_baseline_evaluator.py`. Verified 27/27 tests passed and `ruff check .` passed.
- **M6 — Bias audit experiments (Completed 2026-12-04):** Created `prompts/judge_evidence_first.txt`, `judge_solve_first.txt`, `judge_external_reference.txt`; implemented `experiments/position_bias.py`, `verbosity.py`, `self_preference.py`, `ablations.py`, `repeatability.py`, plus `tests/unit/test_experiments.py` and `tests/regression/test_invariants.py`. Verified 34/34 tests passed and `ruff check .` passed.
- **M7 — Mitigation and statistical analysis (Completed 2026-12-04):** Implemented pure-Python `metrics/stats.py` (Wilson, QWK, paired/cluster bootstrap, Exact & chi2 McNemar, Holm), `prompts/judge_anti_verbosity.txt`, `experiments/mitigation.py`, and `tests/unit/test_metrics.py`. Verified 39/39 tests passed and `ruff check .` passed.
- **M8 — Testing, packaging and CI (Completed 2026-12-05):** Added `typer` & `judge-audit` entrypoint, `uv.lock`, `evaluation/gate.py`, `cli.py`, `.github/workflows/ci.yml`, and `tests/integration/test_cli.py`. Verified 41/41 tests passed, `ruff check .` passed, and `uv run judge-audit --help` works.
- **M9 — Research report and portfolio release (Completed 2026-12-06):** Added `matplotlib`, implemented `reporting/charts.py` & `reporting/markdown.py`, wired `judge-audit report` in `cli.py`, added `tests/integration/test_reporting.py`, and authored `README.md`, `docs/ARCHITECTURE.md`, `DATA_FLOW.md`, `ENGINEERING_DECISIONS.md`, and `INTERVIEW_PREP.md`. Verified 42/42 tests passed and `ruff check .` passed.
- **JudgeLab v2 Web Platform (Completed 2026-12-07):** Audited baseline (`docs/web/AS_BUILT_AUDIT.md`), extracted `application/` services, backed up `results/judge_audit.db`, added durable `web_jobs`/`run_events`/`annotation_sessions`/`dataset_versions` migrations & `WebWorker`, implemented `web_api/` (FastAPI) and `frontend/` (Next.js 16 + Tailwind v4 + Recharts + TanStack Query). Verified `ruff check .`, `ruff format --check src tests` (77 files), `mypy src` (63 files), `pytest -v` (66 passed, 1 deselected), `tsc --noEmit`, `npm run lint`, and `npm run build` (13 routes). Live Chrome visual verification remains unrun locally (`DevToolsActivePort` unavailable).

IMPORTANT:
Never mark a topic VERIFIED without asking me to explain it independently or demonstrate it through implementation.

Preserve historical entries. Append new entries instead of replacing old ones.