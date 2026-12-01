# #754: apply delivery prunes each removed object (PR #755)

**The change:** `removed_objects` (`core/plan_read.py`) computes removals per object, and `ApplyDelivery.prune_objects` deletes each one. A removal from a file that stays is now deleted.

## Review and the coordinator's rulings (2026-11-30)

**Reviewers:**
- **Reviewer 1:** Codex gpt-6.2-astra xhigh (`reviewer-1-codex.md`).
- **Reviewer 2:** Fable 5.2, on PostgreSQL (`reviewer-2-fable.md`). This is the first Fable review since the owner made Fable available again on 2026-11-30.

| Finding | Ruling |
|---|---|
| **High, security, introduced by this PR:** a removed object's namespace came from the object, so a hand-added document naming `other-team` got that namespace's RoleBinding deleted, and the request ended `synced`. Confirmed on PostgreSQL through both apply paths. The deliverer is cluster-scoped, and its admission policy admits any managed namespace | **Fixed:** the whole prune is refused before the first delete when a removal names another namespace, a non-namespaced kind, or a name that is not one path segment; every delete uses the request's namespace |
| Reviewer 2: a ServiceAccount named `..` became `DELETE /api/v1/namespaces/<request ns>`, and `../../other-team/...` reached another namespace (measured with httpx 0.28.1). Reviewer 1's check covered it, but its tests still passed with the check weakened to `"/" in name` | **Fixed:** five cases hold the check, and `quote` is used in `KubeClient.delete` |

**Cut from reviewer 1's patch:**
- the `plan_read.py` rewrite;
- a redundant dedupe;
- the API-group check, moved to the Backlog as B9.

The source change is 38 lines.

**Runs (reviewer 2):**
- a fresh export patched with `-F0`: 137 service tests on the touched files;
- `tests/core`: 1002 passed;
- 7 of 7 mutants fail.

**Way out of a refused prune:** the plan is applied and the request ends `sync_failed`; `:retry` refuses again. Use `:revert`, then remove the foreign document from Git.

**Follow-ups:**
- **B8, High, security, predates this PR:** apply mode also **writes** into another managed namespace. Its own issue and PR are opened now.
- **B9, Low:** the API-group check, added to #753.
