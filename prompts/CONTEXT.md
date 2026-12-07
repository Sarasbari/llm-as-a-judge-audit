# prompts - Rubric and Judge Prompt Templates

One job: hold the versioned `0-2` evaluation rubric and all judge prompt templates with untrusted-content XML delimiters.

## Inputs
- Shared scoring rubric (human + LLM): `rubric.md`
- Baseline and mitigation templates: `judge_baseline.txt`, `judge_anti_verbosity.txt`, `judge_evidence_first.txt`, `judge_external_reference.txt`, `judge_solve_first.txt`

Do NOT load: `expected_answer_points` or `critical_errors` inside `judge_baseline.txt` (leakage-restricted to `judge_external_reference.txt` only).

## Process
1. Keep `<question>`, `<answer_1>`, and `<answer_2>` delimiters around all candidate/question placeholders to mitigate prompt injection.
2. Keep human and LLM criteria synchronized with [rubric.py](../src/judge_audit/evaluation/rubric.py).

## Outputs
- Loaded by [judge.py](../src/judge_audit/evaluation/judge.py) and [ablations.py](../src/judge_audit/experiments/ablations.py).

## Check
Run `uv run pytest tests/unit/test_rubric_and_annotation.py tests/regression/test_invariants.py -v`.

