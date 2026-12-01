# #757: Fable's post-merge review fixes F1 to F6 (PR #760)

**Source:** Fable 5.2's independent third review of main at bf06c1af (`fable-post-merge-review.md`). Fable wrote the fixes, so Codex and an Opus reviewer reviewed them. The coordinator dropped F7 by default, because it is the owner's call.

## Review and the coordinator's rulings (2026-11-30)

**Reviewers:**
- **Reviewer 1:** Codex gpt-6.2-astra xhigh (`reviewer-1-codex.md`).
- **Reviewer 2:** Opus 5.5 high, on PostgreSQL (`reviewer-2-opus.md`). It ran the 27 integration tests that reviewer 1 could not: 39 passed.

| Finding | Ruling |
|---|---|
| M1: a site skip prefix covering a system or operator-only key hid it from F1 | **Fixed at the root:** `load_instance` refuses any skip prefix that covers such a key, which also closes #753's B3 for these keys. Low: no shipped, CRC or kind config does it |
| M2: a key both operator-only and under a reserved prefix classified as reserved, so F1 missed it | **Fixed:** `held_owned_keys` checks membership in `keys.system` and `keys.operator_only` |
| M3: an operator who supplies a protection key at adoption gets one approval, but two if the namespace already holds it | **Refuted, by design.** D10: "one approver of `approver-platform` in each environment, and one more when the plan has findings that a person should judge". A supplied key is not a finding. D20's control is `namespaces:protect`, which the request enforces (a requester gets 403), and docs/18 (#366) says "protecting a namespace needs no extra approval". A later change that adds `cmapi.net/protected` needs `[]` approvals in dev, so a second approver at adoption would close no path |
| Reviewer 2: `examples/hub/cmapi-adoption-configmap.yaml` kept old `skip` keys, which #760's new unknown-key check refuses, so a site copying it could not start | **Fixed:** the example's `skip` block now matches docs/02 |
| Reviewer 2: two test assertions checked nothing | **Removed** |

**Cut from reviewer 1's patch:**
- the M3 code;
- the F6 narrowing: `KubeError` was already a wait in the same branch;
- a Mock-based test file;
- the read-scope hunks, which predate #760, to the Backlog. They are kept at `workbench/cmapi/backlog-760-scope.diff`, and noted on #753.

**Runs (reviewer 2, on a fresh head patched with `-F0`):**
- 20 service files: 403 passed;
- `tests/core`: 1006 passed;
- the new tests: 5 fail on head, 14 pass with the fix;
- mutants: both killed.
