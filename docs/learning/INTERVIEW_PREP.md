# Interview Preparation Guide — LLM-as-a-Judge Audit

## Core Concepts to Defend Confidently

1. **Self-Enhancement vs. Quality Confounding:** A judge picking its own model's answers 70% of the time is not proof of bias if humans and an independent judge also pick that model 70% of the time. Prove bias via the *self-preference gap* against human labels and an independent model family.
2. **Position Bias Mitigation Cost:** Evaluating `A|B` and `B|A` and applying Strict Consensus (`UNRESOLVED` on disagreement) eliminates order reversals at **2x API cost/latency** and lower decision coverage.
3. **Why `derive_winner` Runs in Python:** LLMs can output scores where Answer 1 beats Answer 2 yet still emit `"proposed_winner": "2"`. Deriving the winner deterministically enforces rubric priority (`Correctness > Completeness + Clarity > TIE`).
4. **SHA-256 Canonical Cache vs. Repeatability:** Canonical JSON (`sort_keys=True, separators=(",", ":")`) prevents false cache misses on equivalent dicts; Experiment 5 must set `bypass_cache=True` so cache hits do not fake 100% determinism.
5. **Statistical Rigor:**
   - **McNemar's test** evaluates paired binary outcomes using *only discordant pairs* ($b$ improved vs. $c$ regressed), switching to Exact Binomial when $b+c < 25$.
   - **QWK** penalizes ordinal `0–2` score errors quadratically ($(2-0)^2 = 4\times$ vs. $(2-1)^2 = 1\times$).
   - **Question-level cluster bootstrap** avoids artificially narrow CIs when multiple Track B comparisons share one `question_id`.
   - **Holm correction** prevents cherry-picking a single $p < 0.05$ fluke across multiple hypothesis tests.
6. **Offline CI & `INCONCLUSIVE` Gates:** `MockProvider` + `httpx.MockTransport` + SQLite run full integration/regression tests in CI at `$0` cost; `evaluate_gate` returns `INCONCLUSIVE` when `sample_count < min_samples`.

