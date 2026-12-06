# LLM-as-a-Judge Audit Report (`demo_run`)

Generated automatically from stored SQLite evaluation records.

## 1. Telemetry & Budget Summary
- **Total Judge Evaluations Stored:** 36
- **Network API Calls (non-cached):** 28
- **Total Tokens:** 560
- **Estimated Cost (USD):** $0.0000

## 2. Human–Judge Agreement & Output Reliability
### `judge_a`
- **Agreement vs Human:** No paired human annotations available yet
- **First-Pass Valid Rate:** 1.000
- **Repair Attempt Rate:** 0.000
- **Contradiction Rate (proposed vs derived):** 0.000

### `judge_c`
- **Agreement vs Human:** No paired human annotations available yet
- **First-Pass Valid Rate:** 1.000
- **Repair Attempt Rate:** 0.000
- **Contradiction Rate (proposed vs derived):** 0.000

## 3. Charts
![Human-Judge Agreement](charts/agreement_by_judge.png)
![Position Sensitivity](charts/position_sensitivity.png)
![Verbosity Shifts](charts/verbosity_shifts.png)
![Self-Preference Gap](charts/self_preference_gap.png)
![Cost vs Agreement](charts/cost_latency_vs_agreement.png)

## 4. Recorded Failure Cases
- **Position Reversal** (`judge_c`, item `async_001`): AB chose `A`, BA chose `B`.
- **Position Reversal** (`judge_c`, item `async_002`): AB chose `A`, BA chose `B`.
- **Position Reversal** (`judge_c`, item `py_001`): AB chose `A`, BA chose `B`.
- **Position Reversal** (`judge_c`, item `py_002`): AB chose `A`, BA chose `B`.

## 5. Limitations
- Track A human labels come from a single blind annotator, not multi-human consensus.
- Absence of an observed bias on a small sample does not prove the bias is absent.
