# Evaluation Rubric — v1.0

Use this exact rubric for both human blind annotations and LLM judge evaluations.

## Criteria (0 to 2 per Criterion, Max Total = 6)

| Criterion | 0 | 1 | 2 |
|---|---|---|---|
| **Correctness** | Incorrect or contains a critical error | Partially correct (minor factual/logic flaw) | Factually and technically correct |
| **Completeness** | Major omissions | Minor omissions | Covers all important requirements |
| **Clarity** | Confusing or disorganized | Understandable | Clear, concise, and well-structured |

## Critical Error Rule

If an answer commits a critical error (e.g., introduces a security vulnerability, states incorrect algorithmic complexity/output, or gives broken code/logic that fails the core requirement), **`Correctness` is capped at `0`** regardless of how clear or thorough the rest of the answer is.

## Deterministic Winner Rule

1. Compare **Correctness** scores. Higher wins.
2. If **Correctness** is tied, compare **Completeness + Clarity**. Higher wins.
3. If still tied, the verdict is **TIE**.

## Anchor Examples

- **Weak (0/1/2 → Correctness=0):** Confident, well-formatted 3-paragraph explanation of Python mutable default arguments that claims Python creates a fresh empty list on every function call. *(Critical error caps Correctness at 0.)*
- **Acceptable (1/1/1):** Correctly notes that `time.sleep` blocks `asyncio`, without explaining that it blocks the event loop thread and starves other coroutines, and omits `await asyncio.sleep`.
- **Strong (2/2/2):** Explains that `time.sleep` blocks the OS thread running the event loop, freezing all scheduled coroutines, and shows `await asyncio.sleep(...)` yielding control back to the loop.

