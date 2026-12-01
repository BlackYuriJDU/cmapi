# Reviewer 1 brief: cmapi PR #759 (closes #756 and #758), the apply write scope. **Security:** two reviewers. Fable wrote the base patch, so it does not review.

You are reviewer 1, from the Codex model family, adversarial. Opus 5.5 high adapted it from Fable's backlog patch. Reviewer 2 (Opus) checks your fixes after you, on PostgreSQL.
- Work only in `/Users/olasumbo/gitRepos/workbench/cmapi/review-759/`. `base/` is PR #755's head (`fix/754-apply-object-prune`); `head/` is #759.
- Read `head/docs/reviews/2026-11-30-issue-756/README.md` (D1–D3 and their sources) and `head/docs/reviews/2026-11-30-issue-754/README.md`.
- Write `r1-report.md`, and put your fix in `r1-outputs/fix.diff` against `head/`, applied to a copy.

**The defect (#756):** in `delivery.mode: apply`, the deliverer is cluster-scoped, and a kept document in a request's folder that named `metadata.namespace: other-team` was server-side applied into another team's namespace.

**The claim:**
- `core/sync.py` `scoped_documents` checks every document before the first write and raises `ApplyRefused`. `_outside` is shared by apply and prune.
- Each namespaced document is written with `metadata.namespace` set to the request's namespace. A document with no namespace is written into the request namespace: the coordinator's ruling, matching `kubectl apply -n`.
- On the PR path a refusal ends the request `failed` with "nothing applied". On the merged path it ends `sync_failed`, before any write.
- `kube.apply` percent-encodes the name.
- #758: a prune of a kind with no API path is refused by name instead of raising `KeyError`.

**Confirm or refute, with tests:**
1. **Any remaining write outside the request namespace.**
   - A namespace given in a different spelling (case, whitespace, unicode lookalikes).
   - A List or multi-document YAML with nested items.
   - A non-namespaced kind other than the Namespace itself (ClusterRole, ClusterRoleBinding, CRD, PriorityClass).
   - The Namespace object itself, named differently from the request.
   - An object with an `ownerReferences` or a `generateName` trick.
   - A document that the renderer generates (not kept) slipping past.
2. **Partial writes.** Is the check truly before the first write in both paths? Can a mid-batch failure leave other-team objects written?
3. **Name encoding.** Is the name encoded in apply and in delete, with no `..`, `/` or `%2F` route?
4. **Behaviour beyond the purpose.** Rendered, cmapi-generated folders apply exactly as on base. The deliverer RBAC is unchanged.
5. **The tests can fail.** Run them on base and head, plus mutants of `_outside` and of the namespace override.

**How to run.** Your sandbox may not reach PostgreSQL; if so, say it at the top. Service tests run from a tree's `cmapi/`:

`CMAPI_TEST_DATABASE_URL=postgresql://cmapi:cmapi@127.0.0.1:55432/cmapi_r1_759 PYTHONPATH=src:tests/service /Users/olasumbo/gitRepos/workbench/cmapi/wt-655-outputs/venv-merged/bin/python -m pytest <files> -q -W ignore -p no:cacheprovider`

Core tests: `PYTHONPATH=src /Users/olasumbo/gitRepos/workbench/cmapi/venv-ref/bin/python -m pytest tests/core -q`.

**Severity and fixes.** High and Medium findings need the full fix and a test that fails before and passes after. Keep fixes narrow, and separate anything that predates the PR. Quote the primary Kubernetes sources. No repository, GitHub or cluster changes. End with a five-line summary.
