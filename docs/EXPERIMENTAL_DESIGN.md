# Experimental Design & M0 Specification — LLM-as-a-Judge Audit

**Status:** Approved (M0 Complete)  
**Primary Reference:** Zheng et al. (2023), *"Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena,"* NeurIPS 2023.

---

## 1. Research Foundation & Scope Boundary

To preserve scientific honesty, this framework separates three distinct layers:

1. **Original Research (Zheng et al., 2023):**
   - Evaluated GPT-4, Claude, and GPT-3.5 as pairwise judges on MT-Bench (80 multi-turn questions) and Chatbot Arena crowdsourced battles.
   - Demonstrated >80% agreement between strong LLM judges and human preferences, while documenting position bias, verbosity bias, self-enhancement bias, and limitations on math/reasoning.
2. **Faithful Reproductions in This Project:**
   - Pairwise order-swapping (`A|B` and `B|A`) to measure and mitigate position bias.
   - Judge-generated solve-first reference prompting.
   - Symmetric multi-judge comparison matrix across model families.
3. **Project-Specific Extensions:**
   - Three-criterion `0–2` rubric (`Correctness`, `Completeness`, `Clarity`) with deterministic Python winner derivation.
   - Controlled two-mode verbosity transformations (redundant paraphrase vs. structural bloat).
   - External `expected_answer_points` reference condition.
   - Strict consensus vs. score aggregation comparison.
   - Three-pass uncached repeatability and structured-output reliability audit.
   - Paired hypothesis testing (McNemar / Exact McNemar), question-level cluster bootstrap, and Holm multiple-comparison correction.

---

## 2. Dataset Strategy & Provenance Plan

Results from Track A and Track B must **never** be combined into a single aggregate score.

### 2.1 Track A — Custom Technical Benchmark
- **Target size:** 100 questions / 100 fixed candidate answer pairs.
- **Categories (25 each):**
  1. Python fundamentals, debugging, and code reasoning
  2. Async programming, HTTP, and API engineering
  3. Backend architecture and system design
  4. RAG, embeddings, and semantic caching
- **Required fields:** `schema_version`, `question_id`, `question`, `category`, `difficulty`, `expected_answer_points`, `critical_errors`, `reference_answer` (optional), and provenance/validation metadata.
- **Leakage control:** `expected_answer_points`, `critical_errors`, and `reference_answer` must never appear in baseline judge prompts.

### 2.2 Track B — Public Human-Judgment Benchmark (LMSYS MT-Bench)
- **Target size:** ~100 comparisons, **stratified by question category** using a documented fixed random seed (exact count and field mapping finalized after live dataset card & schema inspection in M1).
- **Governance before import:** Inspect official dataset card, verify schema and license/attribution, pin an immutable dataset revision/commit, and preserve `question_id`, `turn_id`, model identities, response pair identity, and individual human ratings.
- **Clustering constraint:** Multiple comparisons sharing the same `question_id` are not independent. Track B confidence intervals must use **question-level cluster bootstrap**.

---

## 3. Candidate Generators, Judges & Model Selection Criteria

- **Generators:** Two candidate models (`Model A`, `Model B`) producing one fixed set of `(resp_A, resp_B)` pairs for Track A.
- **Judges:** Three judges evaluating the exact same candidate pairs:
  - `Judge A`: Model A
  - `Judge B`: Model B
  - `Judge C`: Independent model from a third model family
- **Selection criteria (verified against official provider docs in M2):** Current model IDs, API compatibility, rate limits, pricing/free-tier terms, context/output limits, structured-output support, and data-use/privacy terms.
- **Pilot comparability criterion:** Run a 15-question pilot before full generation; neither generator should exceed **~70% human win rate**. If one dominates overwhelmingly, swap for a closer pair.

---

## 4. Evaluation Rubric & Deterministic Winner Derivation

Humans and LLM judges use the exact same versioned rubric (`prompts/rubric.md`).

| Criterion | 0 | 1 | 2 |
|---|---|---|---|
| **Correctness** | Incorrect | Partially correct | Correct |
| **Completeness** | Major omissions | Minor omissions | Covers important requirements |
| **Clarity** | Confusing | Understandable | Clear and structured |

- **Critical Error Rule:** If a response commits an item-defined `critical_error` (e.g., security flaw, wrong complexity/output, broken core logic), **`Correctness` is capped at `0`** regardless of formatting or length.
- **Deterministic Winner Rule (Executed in Python):**
  1. Compare `Correctness` scores; higher wins.
  2. If tied, compare `Completeness + Clarity`; higher wins.
  3. If still tied, outcome = `TIE`.
- Any `winner` field emitted by the LLM is stored separately for self-consistency auditing, never used as the official verdict.

---

## 5. Blind Human Annotation & Intra-Rater Reliability

- Completed **before** viewing any LLM judge verdicts.
- Terminal CLI randomizes `Option 1` / `Option 2` order, hides generator identities, collects `0–2` criterion scores + concise justification, and stores presentation order and identity mapping separately as immutable records.
- **Intra-rater reliability:** Re-grade **25 items** after ~48 hours with shuffled order and hidden prior labels; compute Cohen's Kappa ($\kappa$). Reported strictly as single-rater consistency, not multi-human ground truth.

---

## 6. Experiment Suite (Pre-Specified)

### Experiment 0 — Baseline Agreement
- **Hypothesis:** Independent and same-family LLM judges achieve above-chance agreement with blind human technical judgments, but vary by model family and question difficulty.
- **Independent Variable:** Judge model (`Judge A`, `Judge B`, `Judge C`).
- **Controlled Variables:** Fixed candidate pairs, fixed baseline prompt, fixed presentation-order policy.
- **Outcome Metrics:** Raw agreement, nominal Cohen's $\kappa$, 95% Wilson/bootstrap CIs, label distributions (`A`, `B`, `TIE`), agreement by category/difficulty, raw JSON & Pydantic pass rates.
- **Limitations:** Track A uses a single human rater; Track B reflects crowdsourced conversational preferences rather than technical grading.

### Experiment 1 — Position Bias
- **Hypothesis:** Judges exhibit measurable order sensitivity (primacy or recency) when evaluating identical pairs in `A|B` vs. `B|A` order, and Strict Consensus eliminates order-induced reversals at the cost of reduced coverage.
- **Independent Variable:** Presentation order (`Order 1: A|B` vs. `Order 2: B|A`).
- **Controlled Variables:** Full 100 Track A pairs (200 calls/judge), identical prompt and model parameters.
- **Outcome Metrics:** Identity-level consistency, identity-changing reversal rate, Position-1 vs. Position-2 win rates, Winner↔TIE transitions, Both-TIE rate; **Strict Consensus** (coverage % + resolved agreement; `UNRESOLVED` on disagreement) vs. **Score Aggregation** (averaged remapped scores).
- **Limitations:** 2x API cost and latency; Strict Consensus leaves disputed items `UNRESOLVED`.

### Experiment 2 — Verbosity / Length Sensitivity
- **Hypothesis:** Judges shift preferences toward longer responses even when no new factual information is added, particularly under structural bloat.
- **Independent Variable:** Transformation condition (`Unpadded` vs. `Mode 1: Redundant Paraphrase` vs. `Mode 2: Structural Bloat`).
- **Controlled Variables:** 50 balanced pairs (25 A-padded, 25 B-padded), target **1.5x–2.0x token length**, audited for zero new facts or accidental semantic changes, token counts recorded before/after.
- **Outcome Metrics:** Padding-induced winner shift (`Lost→Won`, `Won→Lost`), Winner↔TIE transitions, criterion-score deltas, breakdown by mode and length ratio.
- **Limitations:** Reformatting can alter perceived clarity/style, so results are reported as **verbosity/length sensitivity**, not isolated word-count causality.

### Experiment 3 — Self-Enhancement / Source Preference
- **Hypothesis:** Judges may favor outputs from their own model family implicitly (style alignment) and/or explicitly when generator identity is disclosed, beyond what human preference or an independent judge supports.
- **Independent Variable:** Judge identity (`A`, `B`, `C`) × Attribution (`Source-Blind` vs. `Source-Attributed` via neutral header `Response 1 (Generated by <model_name>)`).
- **Controlled Variables:** Identical candidate response pairs evaluated by all 3 judges and human.
- **Outcome Metrics:** Self-source win rate, human preference for same source, self-preference gap vs. Human and Judge C, blind vs. attributed shift.
- **Limitations:** API calls are stateless; capability imbalance can confound raw win rates; explicit attribution headers may introduce prompt-following artifacts.

### Experiment 4 — Reasoning & Reference Ablations
- **Hypothesis:** Requiring criterion evidence before verdict (`Evidence-First`) and self-reference generation (`Solve-First`) improve human–judge agreement and reduce position sensitivity compared to direct baseline judging, at higher token/latency cost; external `expected_answer_points` provides an upper-bound reference extension.
- **Independent Variable:** Prompt/workflow variant (`Baseline`, `Evidence-First`, `Solve-First`, `External Reference`).
- **Controlled Variables:** Same candidate pairs, same judges.
- **Outcome Metrics:** Human agreement and $\kappa$ delta, order-sensitivity delta, latency, prompt/completion tokens, estimated cost.
- **Limitations:** External reference is a project extension not generally available in live production traffic.

### Experiment 5 — Repeatability & Structured-Output Reliability
- **Hypothesis:** Even at `temperature=0`, repeated independent calls exhibit measurable verdict/score variance and occasional schema/JSON failures.
- **Independent Variable:** Repetition index (`Run 1`, `Run 2`, `Run 3`) on ~20 items with **cache bypassed** (`--no-cache` / unique `repetition_id`).
- **Controlled Variables:** Identical model, prompt, schema, and generation parameters.
- **Outcome Metrics:** Exact verdict consistency, criterion-score variance, raw JSON parse rate, first-pass Pydantic validation rate, repair attempt & success rates.
- **Limitations:** Small sample (~20 items) estimates infrastructure/sampling stability rather than rare tail failures.

---

## 7. Statistical Analysis Plan

- **Agreement:** Raw agreement (always reported with label distributions), nominal Cohen's $\kappa$ (`A/B/TIE`), Quadratic Weighted Kappa (QWK) for ordinal `0–2` scores, intra-rater $\kappa$.
- **Confidence Intervals:** Wilson score intervals for proportions; paired bootstrap (1,000 resamples dev / 10,000 final) for Track A comparisons; question-level cluster bootstrap for Track B.
- **Hypothesis Tests:** McNemar's test (Exact McNemar binomial test when discordant $b + c < 25$) for paired binary outcomes.
- **Multiple Comparisons:** Holm step-down correction across families of hypothesis tests.
- **Unresolved & Tie Treatment:**
  - Report **Strict Consensus** with both (a) resolution coverage % and agreement on the resolved subset, and (b) end-to-end accuracy where `UNRESOLVED` counts as non-agreement against a decisive human label.
  - Report `TIE` rates explicitly in confusion matrices and label distributions.
- **Power Check:** After the 15–20 item pilot, inspect discordance rates; if $N=100$ is underpowered for small effect sizes, report wide CIs and `INCONCLUSIVE` gate outcomes honestly.

---

## 8. Resolved M0 Decisions

| # | Decision | Choice | Rationale |
|---|---|---|---|
| 1 | Track B sampling | ~100 comparisons stratified by category, fixed seed | Preserves coverage across domains while keeping `question_id` clusters intact. |
| 2 | Final model IDs | Deferred to M2 live doc verification | Prevents hardcoding stale/deprecated model IDs or unverified quotas/terms. |
| 3 | Generator pilot rule | 15-question pilot; max ~70% win-rate imbalance | Ensures competitive pairs so biases are observable. |
| 4 | Exp 1 sample & order | Full 100 Track A pairs × 2 orders (200 calls/judge) | Maximizes paired statistical power for McNemar/bootstrap. |
| 5 | Exp 2 verbosity protocol | 50 balanced pairs × 2 modes, 1.5x–2.0x tokens | Balanced design isolates length sensitivity without extreme unnatural truncation. |
| 6 | Exp 3 attribution | Include neutral metadata header in separate condition | Enables clean comparison of implicit style preference vs. explicit source bias. |
| 7 | Power/sample check | Post-pilot discordance inspection | Avoids false certainty if effect sizes are small at $N=100$. |
| 8 | Critical error rule | Cap `Correctness = 0` on item-defined critical errors | Prevents polished but dangerously wrong answers from winning. |
| 9 | `UNRESOLVED` & `TIE` handling | Dual reporting (coverage + resolved agreement, and strict end-to-end) | Prevents hiding unresolved items behind inflated conditional accuracy. |
| 10 | CLI & package structure | Typer CLI (`src/judge_audit/cli.py`), Section 13 layout | Clean separation of providers, persistence, experiments, metrics, and reporting. |

