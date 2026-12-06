# Engineering Decisions

1. **Direct `httpx.AsyncClient` adapters over vendor SDKs (`M2`):** Unified timeout, header (`Retry-After`, `x-request-id`), and status-code handling, plus zero-network `httpx.MockTransport` testing.
2. **Raw `sqlite3` (WAL + FK) over an ORM (`M3`):** Zero extra dependencies, explicit transactions, and straightforward crash-recovery queries.
3. **Canonical JSON SHA-256 cache with explicit `bypass_cache` (`M3`/`M6`):** Automatically invalidates stale entries when prompts/parameters change, while enforcing `bypass_cache=True` in Experiment 5 repeatability runs.
4. **Deterministic Python winner derivation + max-1 bounded repair (`M4`/`M5`):** Prevents LLM score-vs-winner self-contradictions and tracks first-pass schema validity honestly.
5. **Pure-Python stdlib statistics (`M7`):** Implements Exact McNemar (`math.comb`), $\chi^2$ (`math.erfc`), Wilson CIs, QWK, paired/cluster bootstrap, and Holm correction without heavy binary dependencies.
6. **Evidence-based `INCONCLUSIVE` gate state (`M8`):** Refuses to emit `PASS` or `FAIL` when sample size is below `min_samples`.

