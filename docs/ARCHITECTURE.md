# System Architecture — `judge_audit`

## Layered Package Design

- **`cli.py` (Typer):** Command-line entrypoint (`init`, `models list`, `data validate`, `generate`, `judge`, `audit ...`, `analyze`, `gate`, `report`).
- **`config.py` (`configs/providers.yaml`, `configs/models.yaml`):** Validates provider endpoints, model capabilities, rate limits, pricing, and role mappings.
- **`datasets/` (`track_a.py`, `mt_bench.py`):** Pydantic-validated JSONL loaders, leakage-safe `BlindQuestionItem` projection, and pinned MT-Bench stratified sampling.
- **`providers/` (`base.py`, `groq.py`, `gemini.py`, `mock.py`):** Async `LLMProvider` `Protocol`, `NormalizedResponse`, and HTTP error classification (`retryable` + `Retry-After`).
- **`infrastructure/` (`db.py`, `cache.py`, `rate_limiter.py`, `executor.py`):** SQLite WAL repository, canonical JSON SHA-256 cache, token-bucket + semaphore rate limiter, jittered retries, and budget caps.
- **`annotation/` (`blind.py`):** Blind `Option 1` / `Option 2` terminal grading, immutable records, and 25-item re-grade workflow.
- **`evaluation/` (`rubric.py`, `generator.py`, `judge.py`, `gate.py`):** Shared `0–2` rubric, deterministic winner derivation, bounded 1-shot JSON repair, and `PASS`/`FAIL`/`INCONCLUSIVE` CI gate.
- **`experiments/` (`position_bias.py`, `verbosity.py`, `self_preference.py`, `ablations.py`, `repeatability.py`, `mitigation.py`):** Controlled audit and mitigation modules.
- **`metrics/` (`stats.py`):** Pure-Python Cohen's Kappa, QWK, Wilson intervals, paired & cluster bootstrap, McNemar / Exact McNemar, and Holm correction.
- **`reporting/` (`charts.py`, `markdown.py`):** Headless `matplotlib` PNG charts and `RESULTS.md` generation from SQLite.

