# Reviewer 1 brief: cmapi PR #755 (closes #754), apply delivery prunes each removed object. A cluster write path: two reviewers.

You are reviewer 1, from the Codex model family, adversarial. Opus 5.5 high wrote it. Reviewer 2 (Fable) checks your fixes after you, on PostgreSQL.
- Work only in `/Users/olasumbo/gitRepos/workbench/cmapi/review-755/` (`head/`, `base/`, `pr.diff`).
- Read `head/docs/reviews/2026-11-27-issue-751/README.md`: the full-plan read and the Backlog B1, which is this issue.
- Write `r1-report.md`, and put your fix in `r1-outputs/fix.diff` against `head/`, applied to a copy.

**The claim:**
- A new pure function, `core/plan_read.py` `removed_objects(namespace, files, previous)`, computes the removed objects per object (kind, namespace and name), not per file, leaving out the Namespace itself.
- `ApplyDelivery.prune_objects` deletes each one with the existing contained deliverer client. `jobs/apply.py` and `jobs/watch_sync.py` now share it.
- A deleted object's namespace comes from its own `metadata.namespace`, or else the request's.
- The deliverer is granted nothing new.

**Known and out of scope** (#753):
- B6: a removed object of a kind with no API path raises `KeyError`, which predates this PR;
- B7: the local demo still prunes file by file.

**Confirm or refute, with tests:**
1. **Wrong deletes.** Can `prune_objects` delete something the plan still holds? Consider the same name in another kind or namespace, an object that moved between files, a duplicate across files, and case or `apiVersion` differences.
2. **The namespace source.** Can the per-object namespace let a request delete in **another** namespace than its own? The deliverer is cluster-scoped for some kinds. This is the key safety question. Can a file in the folder name `metadata.namespace: other-team` and cause a delete there?
3. **Missed deletes.** Is every object removed from any file, kept or removed, deleted in both the `pr` and the `merged` path?
4. **Behaviour beyond the purpose:** `apply`, `gitops` and `argocd` behave as on base, except the new deletes. The deliverer RBAC is unchanged.
5. **The tests can fail.** Run them on base and head, plus mutants of the per-object key and of the namespace source.

**How to run.** Your sandbox may not reach PostgreSQL; if so, say it at the top. Service tests, from a tree's `cmapi/`:

`CMAPI_TEST_DATABASE_URL=postgresql://cmapi:cmapi@127.0.0.1:55432/cmapi_r1_755 PYTHONPATH=src:tests/service /Users/olasumbo/gitRepos/workbench/cmapi/wt-655-outputs/venv-merged/bin/python -m pytest <files> -q -W ignore -p no:cacheprovider`

Core tests: `PYTHONPATH=src /Users/olasumbo/gitRepos/workbench/cmapi/venv-ref/bin/python -m pytest tests/core -q`.

**Severity and fixes.**
- High and Medium findings need the full fix and a test that fails before and passes after.
- Keep fixes narrow, and **separate anything that predates the PR**.

No repository, GitHub or cluster changes. End with a five-line summary.
