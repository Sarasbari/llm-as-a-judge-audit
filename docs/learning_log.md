# Learning Log — LLM-as-a-Judge Audit

## Current Progress

- Current milestone: M4 — Human annotation
- Current task: Blind annotation CLI, identity mapping, immutable records, re-grade workflow, and intra-rater Kappa
- Last completed milestone: M3 — Infrastructure and persistence
- Next task: Learn and design M4 (Human annotation & rubric)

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

## Current Knowledge Gaps

- Statistical testing details: McNemar's test (discordant pairs & Exact McNemar), Quadratic Weighted Kappa vs. nominal Cohen's Kappa, Holm multiple-comparison correction, and question-level cluster bootstrap for Track B.
- Persistence & validation details: why JSON canonicalization is required before SHA-256 hashing, why `finish_reason` matters for truncated JSON, why repaired outputs must still count as first-pass failures, and why CI gates need an `INCONCLUSIVE` state.

## Interview Preparation

Record questions answered confidently and questions requiring revision.

## Milestone History

- **M1 — Dataset engineering (Completed 2026-12-03):** Created `pyproject.toml`, `schemas.py`, `datasets/track_a.py` (with 8-item balanced seed `track_a_questions.jsonl`), `datasets/mt_bench.py` (pinned SHA `f7d2896d2cc5d80f8b55c2bbc722613555233c25`, 100 turn-stratified rows across 54 unique questions in `track_b_sample.jsonl` + `track_b_provenance.json`), and `tests/unit/test_datasets.py` (7/7 tests passed, `ruff check .` passed). Note: Track A currently has an 8-item seed set to be expanded to 100 before full runs.
- **M2 — Python and provider foundations (Completed 2026-12-03):** Added `httpx` and `pyyaml`; created `.env.example`, `configs/providers.yaml`, `configs/models.yaml`, `config.py`, `providers/base.py`, `groq.py`, `gemini.py`, `mock.py`, and `tests/unit/test_providers.py`. Verified 12/12 tests passed and `ruff check .` passed.
- **M3 — Infrastructure and persistence (Completed 2026-12-03):** Created `infrastructure/db.py` (WAL, FK, 9 tables), `cache.py` (canonical SHA-256), `rate_limiter.py` (token bucket + semaphore), `executor.py` (jittered retries, `Retry-After`, budget caps, telemetry), and unit/integration tests. Verified 20/20 tests passed and `ruff check .` passed.

IMPORTANT:
Never mark a topic VERIFIED without asking me to explain it independently or demonstrate it through implementation.

Preserve historical entries. Append new entries instead of replacing old ones.