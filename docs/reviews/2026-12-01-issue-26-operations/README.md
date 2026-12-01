# PR #774 review: #26 criterion 3, the built-in operations engine (first slice)

Who did what:
- Implementer: Opus 5.5 at high. The design is in [design.md](design.md), decisions D1 to D14.
- Reviewer 1: Codex (gpt-6.2-astra, xhigh). Its [report](reviewer-1-codex.md) has 13 findings, 7 of them High.
- Reviewer 2: Fable. [report](reviewer-2-fable.md); the applied [final.diff](final.diff) was made against the pristine head `703da75d`.
- Coordinator: Opus 5.5. It read the production hunks line by line and confirmed the applied tree is byte-identical to reviewer 2's tested tree.

| # | Codex finding | Ruling |
|---|---|---|
| 1 | The starter's identity checks were skipped | Accepted |
| 2 | A delegated change could be auto-approved where the starter's own would need a person | Accepted. It is decided both as sent and as the starter's own request, and must satisfy both (RFC 8693 §1.1) |
| 3 | A replay returned a run outside the caller's current scope | Accepted |
| 4 | A cluster moved to another environment mid-run | Accepted |
| 5 | A cancel committed after a worker loaded the run (it ended Succeeded) | Accepted (`populate_existing`). A two-session PostgreSQL test fails on the head |
| 6 | A Waiting row should hold a slot | Rejected: D2 says a Waiting row holds no slot, and the fix doubles the jobs per poll under the engine lock |
| 7 to 13 | Start races, the step key's length, Gitea paging, the report's order, permission checked before the key, the API standard's verb, the revision assertion | Accepted |

Reviewer 2's own findings:
- R2-1 (Medium): an operation's PATCH lacked the missing-required-key warning, so a namespace-update policy could auto-approve it. Fixed.
- R2-2: Codex's patch broke the citation check. Fixed.
- R2-3: design.md was updated to match.

Tests, run by reviewer 2 on PostgreSQL 16.15, one file at a time:
- `test_operations_26.py`: before, 1 failed and 20 passed; after, 21 passed.
- `test_operations_review_774.py`: before, 15 failed and 5 passed; after, 20 passed.
- `test_api_standard.py`: 177 passed.
- The migration round trip (0013 up, down, up) passes, and so does the worker-crash test.

Not tested: kind, CRC, two worker pods. Four Low observations from reviewer 2 are filed together in one Backlog issue.
