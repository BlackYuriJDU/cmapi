# PR #773 review: B4 of #753, the confirming read always reads live

The owner's decision (2026-12-01, on #753): "Always read live." The implementer was Opus 5.5 at high, and reviewer 1 was Codex (gpt-6.2-astra, xhigh): [report](reviewer-1-codex.md), [fix](reviewer-1-codex-fix.diff). There was one reviewer, under the small-fix rule: the PR changes about 20 lines of code and touches no security, auth, token, crypto, supply-chain, image-build or migration code. The coordinator (Opus 5.5) read the fix line by line before applying it.

| Finding | Ruling | Why |
|---|---|---|
| 1, High: a 404 that is not a Kubernetes NotFound confirms a removal | Accepted | With the cache bypassed, an HTML 404 from a proxy or router read as "absent". Kubernetes' `NewNotFound` sets `reason: NotFound` and `details.kind` (the resource plural) and `details.name`. Every caller of `get_object` was checked. `pipeline.live_objects` already maps `BadResponse` to 503. In `watch_sync`'s delete path, a proxy 404 no longer reads as "namespace gone"; it is a worker retry. The apply path's unmanaged-namespace check no longer treats it as absent. Argo's `client.get` is unchanged |
| 2, Medium: `pollInterval` of 0 s or less polls with no delay | Accepted | The loader refuses a value under 1 s |

Tests, on the Mac with PostgreSQL 16, database `cmapi_tb4`:
- `test_confirming_reader_review_773.py`: before the fix (production code at d53c7d9d), 4 failed and 2 passed; the 2 are the controls. After, 6 passed.
- `test_live_confirming_read_753.py`: 9 passed after.
- `scripts/doc-citations.py`: 2 citations relocated, then 0 problems.
