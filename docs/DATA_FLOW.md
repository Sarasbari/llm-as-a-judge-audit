# End-to-End Data Flow

1. **Dataset Validation (`datasets/`):**
   - Track A questions load into `TrackAQuestion` and project to `BlindQuestionItem` (stripping `expected_answer_points`, `critical_errors`, and `reference_answer`) before generation or baseline judging.
   - Track B (`lmsys/mt_bench_human_judgments`, `cc-by-4.0`) is pinned by commit SHA and sampled deterministically by turn while preserving `question_id` clusters.
2. **Candidate Generation (`evaluation/generator.py`):**
   - `Model A` and `Model B` generate fixed `(response_a, response_b)` pairs through `ResilientExecutor`, persisted in SQLite `candidate_responses`.
3. **Blind Human Annotation (`annotation/blind.py`):**
   - Pairs are shuffled into `Option 1` / `Option 2` with hidden identities; scores and canonicalized verdicts are appended to `human_annotations`.
4. **Judging & Audits (`evaluation/judge.py`, `experiments/`):**
   - `ResilientExecutor` checks SHA-256 cache (unless `bypass_cache=True`), enforces budgets, throttles via `AsyncRateLimiter`, retries transient errors, and logs every attempt to `model_calls`.
   - Raw judge outputs are saved first, parsed strictly (`json.loads` + `JudgeOutputSchema`), optionally repaired once, and converted to canonical verdicts in Python via `derive_winner` + `remap_winner`.
5. **Analysis, Gate & Reporting (`metrics/`, `evaluation/gate.py`, `reporting/`):**
   - `stats.py` computes agreement, CIs, and paired tests; `gate.py` outputs `PASS`/`FAIL`/`INCONCLUSIVE`; `markdown.py` and `charts.py` render `RESULTS.md` and PNG charts.

