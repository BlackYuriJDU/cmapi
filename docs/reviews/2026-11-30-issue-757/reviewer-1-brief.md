# Reviewer 1 brief: cmapi PR #760 (closes #757), Fable's post-merge review fixes F1 to F6. **F1 is security:** two reviewers. Fable wrote the fixes, so it does not review.

You are reviewer 1, from the Codex model family, adversarial. Reviewer 2 (Opus) checks your fixes after you, on PostgreSQL.
- Work only in `/Users/olasumbo/gitRepos/workbench/cmapi/review-760/` (`head/`, `base/`, `pr.diff`).
- Read Fable's report, `/Users/olasumbo/gitRepos/workbench/cmapi/fable-1130-outputs/fable-report.md`, and the adoption design's D3, D3a, D5, D7 and D10 (`head/docs/reviews/2026-11-14-issue-26-adoption/README.md`).
- Write `r1-report.md`, and put your fix in `r1-outputs/fix.diff` against `head/`.

**The owner's intent** (2026-11-26): "adopting a namespace is very easy and promote self services". A plain adoption needs only the base approval, and every real deviation adds the extra approver.

**The claim:**
- **F1 (security):** a system or operator-only key the namespace already holds (`cmapi.net/protected`, `do-not-delete`, `cmapi.net/expires-at`, `cmapi.net/expiry`, `cmapi.net/beyond-tier`) is now a counted finding, `system-key-held` or `operator-only-key-held`. Before, a requester without `namespaces:protect` adopted such keys with one approval.
- **F2:** the `adoption.yaml` setting `skip.takenOverManagers` covers Flux taking over kubectl-written keys. An unknown `skip` key stops the start.
- **F3:** an apply-mode `:retry` uses the later of `apply_started` and `since`.
- **F4:** every planned object is read.
- **F5:** the read differs on `metadata.namespace`. It agrees with #755's rule that a request deletes in its own namespace only.
- **F6:** in argocd mode, `BadResponse` is a wait.
- F7 was dropped by the coordinator.

**Confirm or refute, with tests:**
1. **F1 completeness.**
   - Are **all** system and operator-only keys covered, as `metadata-keys.yaml` and docs/14 declare them (including `cmapi.net/*` system keys)?
   - Does an operator holding `namespaces:protect` still adopt them with the right approvals?
   - Can a requester set them through `:adopt`'s supplied metadata (#739), or a later PATCH, without the permission?
2. **F2 safety.** With the setting empty (the default), is Argo CD's behaviour unchanged? Is a misspelt key refused at start?
3. **F3 and F6:** are the clocks and waits correct, with no new infinite loop?
4. **F4 and F5:** check them against #755's `removed_objects` and `PruneRefused`.
5. **Behaviour beyond the purpose:** a plain adoption still needs only the base approval.
6. **The tests can fail.** Run them on base and head, plus mutants of each fix.

**How to run.** Your sandbox may not reach PostgreSQL; if so, say it at the top. Service tests, from a tree's `cmapi/`:

`CMAPI_TEST_DATABASE_URL=postgresql://cmapi:cmapi@127.0.0.1:55432/cmapi_r1_760 PYTHONPATH=src:tests/service /Users/olasumbo/gitRepos/workbench/cmapi/wt-655-outputs/venv-merged/bin/python -m pytest <files> -q -W ignore -p no:cacheprovider`

Core tests: `PYTHONPATH=src /Users/olasumbo/gitRepos/workbench/cmapi/venv-ref/bin/python -m pytest tests/core -q`.

**Severity and fixes.** High and Medium findings need the full fix and a test that fails before and passes after. Keep fixes narrow, and separate anything that predates the PR. No repository, GitHub or cluster changes. End with a five-line summary.
