# Reviewer 2 (Fable 5.2) · cmapi PR #755 (closes #754)

**Verdict: request changes, with the fix in `r2-outputs/final.diff`.** Reviewer 1's High finding is confirmed on PostgreSQL in
both apply paths. Its patch keeps the guarantee; I cut about half of it and moved one check to the Backlog. One hole on the
write side predates the PR and is in the Backlog with its fix and test.

All results below are from the `review-755/` exports with fakes for Git and the cluster (`FakeKube`), on PostgreSQL 16 at
`127.0.0.1:55432`. Nothing ran on a kind or CRC cluster. What a real API server answers is marked "not tested" where it matters.

## 1. The cross-namespace delete: confirmed

**Measured on head (`93e0b01f`), PostgreSQL, both paths.** `test_a_removed_object_that_names_another_namespace_is_never_deleted_there[pr]`
and `[merged]` fail on head with `AssertionError: a delete in another team's namespace`: the RoleBinding `other-team/their-view`
is gone from the cluster, and the request ends `synced`.

The route:
- A document added by hand to `payments-dev`'s `token-issuer-rolebinding.yaml` on Git main names `metadata.namespace: other-team`.
- The next change renders that file without it, so `removed_objects` returns `("RoleBinding", "other-team", "their-view")`.
- Head's `prune_objects` passes that namespace to `client.delete` (`head/cmapi/src/cmapi/core/sync.py:106-107`).

**It is a regression of this PR.** Base deleted in the request namespace: `self.client.delete(d["kind"], namespace, d["metadata"]["name"])`
(`base/cmapi/src/cmapi/core/sync.py`, `prune_objects`).

The three questions of the brief:

| Question | Answer | Evidence |
|---|---|---|
| Can the plan legitimately hold an object for another namespace? | No. Every object the renderer writes carries `spec.namespace`. But the plan can hold one that a person wrote: the renderer keeps each ResourceQuota and LimitRange that is not cmapi's own "as Git holds it", unchecked. The previous folder is whatever Git main held | `head/cmapi/src/cmapi/core/render/manifests.py:199-206` (`meta`), `:238-252` and `:290-295` (`kept`) |
| Is the deliverer RBAC cluster-scoped for the kinds it deletes? | Yes. A ClusterRole and a ClusterRoleBinding grant `delete` on namespaces, resourcequotas, limitranges, serviceaccounts and rolebindings. The admission policy admits every namespace labelled `cmapi.net/managed=true`, so another team's managed namespace passes. The RoleBinding rule exempts DELETE | `head/deploy/manifests/environments/crc/deliverer/00-cmapi-deliverer.yaml`; `head/deploy/helm/cmapi/templates/rbac.yaml:106-145`. `deploy/` is identical on base and head |
| Does apply have the same hole on the write side? | Yes, and it predates the PR. Backlog B8 below | `test_a_kept_object_that_names_another_namespace_is_never_written_there[pr]` and `[merged]` fail on head; `KubeClient.apply` and `apply_folder` are the same on base |

**A second route that a namespace check alone does not close: the name.** Measured with httpx 0.28.1 (`r2-work/httpx_probe.py`,
a mock transport, no network):

| Object name | URL httpx sends for `…/namespaces/payments-dev/serviceaccounts/<name>` |
|---|---|
| `..` | `/api/v1/namespaces/payments-dev`: a DELETE of the request's own Namespace |
| `../../other-team/serviceaccounts/x` | `/api/v1/namespaces/other-team/serviceaccounts/x`: another namespace |
| `.` | `/api/v1/namespaces/payments-dev/serviceaccounts`: the collection |
| `review#1` | `…/serviceaccounts/review`: another object |

`quote(name, safe='')` fixes `#`, `?` and `/`, and does not fix `..` or `.` (measured: still `/api/v1/namespaces/payments-dev`).
So both the quoting and the refusal of dot names are needed. Not tested: what a real API server answers to these requests.

Sources, fetched 2026-11-30:
- Kubernetes apimachinery, `pkg/api/validation/path/name.go` (release-1.31),
  <https://raw.githubusercontent.com/kubernetes/apimachinery/release-1.31/pkg/api/validation/path/name.go>:
  "NameMayNotBe specifies strings that cannot be used as names specified as path segments (like the REST API or etcd store)"
  (`.` and `..`), and "NameMayNotContain specifies substrings that cannot be used in names specified as path segments"
  (`/` and `%`). The fix refuses exactly these.
- RFC 3986, section 6.2.2.3, <https://www.rfc-editor.org/rfc/rfc3986.txt>: "The complete path segments "." and ".." are
  intended only for use within relative references". httpx removes them, as measured above.

## 2. The fix (`r2-outputs/final.diff`, against head)

The rule: **a request deletes in its own namespace only, and exactly the object named.** Every removal is checked before the
first delete; one unsafe removal refuses the whole prune.

| File | Change |
|---|---|
| `cmapi/src/cmapi/core/sync.py` | `PruneRefused(ValueError)`. `prune_objects` refuses a removal that names another namespace, a kind that is not namespaced, or a name that is not one path segment (`.`, `..`, `/`, `%`, not a string). It then deletes with the request's namespace, never the document's |
| `cmapi/src/cmapi/core/clients/kube.py` | `delete` percent-encodes the name |
| `cmapi/src/cmapi/jobs/apply.py`, `jobs/watch_sync.py` | Two lines each: `PruneRefused` ends the request `sync_failed` at once, with the reason, instead of a wait to `syncTimeout` |
| `cmapi/tests/service/test_apply_prune_scope_754.py` (new) | 13 tests: both paths on PostgreSQL, seven refusals, one dedupe, three URL cases |
| `cmapi/tests/core/test_removed_objects_754.py` | Reviewer 1's two extra identity tests, kept as written |
| `docs/21-usage-from-thanos.md`, `docs/citations.lock.json` | Two citations moved by `scripts/doc-citations.py --relocate` (`kube.py:399` to `:402`, `sync.py:127` to `:144`) |

`plan_read.py` is unchanged from head.

**Behaviour to know.** The apply runs before the prune, as on base, so a refused prune leaves the plan applied and nothing
deleted. The message says so ("nothing pruned: RoleBinding/their-view names namespace other-team, not the request's
payments-dev"). The stored `prev` does not change, so `:retry` refuses again; `:revert` ends the request, and the foreign
document then has to leave Git by hand. Refusing at plan time (422) would be cleaner. I did not build it: the coordinator cut
a namespace-in-plan check in #752, and it is the coordinator's call.

A removed object of a kind with no API path still raises `KeyError` (B6, #753). It now raises before any delete, not midway.

## 3. Reviewer 1's patch, line by line

| Part of `r1-outputs/fix.diff` | Verdict | Why |
|---|---|---|
| `kube.py`: `quote(name, safe='')` in `delete` | **Kept**, with a comment saying why | Without it `review#1` deletes `review`. Function-local import kept: a module import moves 16 doc citations, this moves 2 (measured with `--relocate`) |
| `sync.py`: `PruneRefused`, the namespace check, the non-namespaced check | **Kept** | The guarantee. Without the second, `kind: Node` is sent as `DELETE /api/v1/nodes/<name>`; only RBAC stops it |
| `sync.py`: the name check | **Kept** | It is the apimachinery rule, and the only guard against `..` |
| `sync.py`: the `apiVersion` group check (six lines) | **Cut, to Backlog B9** with a shorter fix | The wrong delete it stops is in the request's own namespace, needs a hand-written document of another API group, and predates the PR for whole-file removals |
| `plan_read.py`: `ObjectKey`, `removed_manifests`, `removed_objects` rewritten | **Cut** | Only the group check needed the documents. It also dropped the PR's docstring that says why the read and the prune share one function |
| `sync.py`: the `removed = {}` dedupe | **Cut** | `removed_objects` already returns each identity once |
| `sync.py`: `prune_objects` docstring replaced | **Restored** and extended | The PR's text on #754 and the 404 retry was lost |
| `apply.py`, `watch_sync.py`: the two handlers | **Kept** | Without them the merged path re-applies the folder every poll until `syncTimeout` |
| Two core tests | **Kept** | They kill the identity mutants the PR's four tests miss |
| `test_apply_prune_scope_754.py` | **Rewritten** | See section 4 |

Final patch: 38 added or removed source lines in 4 files, against reviewer 1's 71 in 5 (counted from the two diffs).

## 4. What reviewer 1 missed

1. **No PostgreSQL proof.** Its sandbox could not connect. Both paths now run on PostgreSQL, fail on head and pass with the fix.
2. **The dot-name guard had no test.** Measured: with reviewer 1's name check cut down to `if "/" in name:`, its six tests
   still pass. So nothing held the `..` case, which is the delete of the request's own Namespace, nor `.`, `%` or a
   non-string name. Fix: the five name cases in `test_an_unsafe_removal_refuses_the_whole_prune_before_the_first_delete`.
   Dropping the name check now fails 5 tests (mutant M3).
3. **The refusal note did not say the plan was applied.** "cannot prune …" reads as if nothing happened. Now "nothing pruned: …".
4. **The write side** (Backlog B8). Reviewer 1 noted only that "Apply still precedes prune".

## 5. Backlog (both predate the PR; full fix and test in `r2-outputs/`, stacked on `final.diff`)

**B8, High, security: apply mode writes in another managed namespace.** `backlog-1-write-scope.diff`.
- Measured on head, PostgreSQL, both paths: a hand-written `limitrange-their-limits.yaml` in `payments-dev`'s folder with
  `metadata.namespace: other-team` is kept by the renderer and server-side applied, with `force=true`, in `other-team`.
- Cause: `KubeClient.apply` takes the namespace from the document, and `apply_folder` checks nothing. Same code on base.
- Fix: `apply_folder(files, namespace)` checks every document before the first write (`ApplyRefused`). Each must be the
  request's Namespace or an object in it, with a one-segment name. `KubeClient.apply` quotes the name. One helper,
  `_outside`, then serves the apply and the prune.
- Test: `test_apply_write_scope_backlog.py`, 8 tests, all fail on head and pass after.
- One decision for the coordinator: a kept object with no `metadata.namespace` is refused. Today it is sent to the cluster
  path and fails there. The read treats such an object as the request's (`_identity`), so writing it into the request
  namespace is the alternative.
- It is High and security, so by the file-and-fix rule it is a follow-up pull request now. The brief asked for it in the Backlog.

**B9, Low: a prune deletes by kind alone, whatever API group the document names.** `backlog-2-api-group.diff`.
- A removed `ServiceAccount` of `cloudplatform.gcp.upbound.io/v1beta1` deletes the core ServiceAccount of that name in the
  request's namespace.
- Fix: `removed_documents` in `plan_read.py` (four lines) and one group comparison in `prune_objects`.
- Test: `test_apply_prune_group_backlog.py`, 4 tests; 3 fail before and pass after.

**Noted, no fix written, not tested.** In `gitops` mode the read requires a removed foreign-namespace object absent, and the
operator notice names it without its namespace ("ServiceAccount/kept … Remove them"). It predates this PR (#751).
`read_plan` now parses both folders twice per poll (reviewer 1's note); no measurement was made.

## 6. Runs

Service runs use `venv-merged` and the brief's command. Never the whole service suite.

The "touched files" are nine: `test_apply_object_prune_754`, `test_review_255_apply`, `test_review_d_delivery`,
`test_delivery_states_db_review`, `test_delivery_states_review`, `test_deliverer_grants_only_what_the_worker_calls`,
`test_gitops_delivery_751`, `test_adoption_delivery_733`, `test_cluster_token_client_420`.

| Tree | Files | Result | Log |
|---|---|---|---|
| head | 9 touched + the two new test files | 126 passed, 19 failed: every failure is a new test (11 scope, 8 write-side) | `r2-work/run-head.log` |
| head + `final.diff` (`r2-work/fix`) | 9 touched + scope | 137 passed | `r2-work/run-fix.log` |
| **fresh export + `final.diff`** (`r2-work/fresh`) | the same | **137 passed** | `r2-work/run-fresh.log` |
| + `backlog-1` | + write-scope | 145 passed | `r2-work/run-backlog.log` |
| + `backlog-2` | + group | 149 passed | `r2-work/run-backlog2.log` |
| `tests/core`, `venv-ref`, on `r2-work/fix` | all | 1002 passed, 117 skipped | `r2-work/run-core-fix.log` |

The fresh export:
- `rsync` of `head/`, then `patch -p1 -F0 < r2-outputs/final.diff`: 8 files patched, no fuzz, no reject.
- The result is byte-identical to `r2-work/fix` (`mkdiff.py`, 0 lines each way), so the core run on `fix` holds for it.
  `tests/core` was not run a second time on the fresh tree.
- `scripts/doc-citations.py --check`: 0 problems. It needs `git ls-files`, so it ran in a scratch `git init` copy under
  `r2-work/`. No repository was touched.
- The three patches apply in order with `-F0` (`r2-work/stack`).

Mutants of the fix (`r2-work/mutants.py`), each against the scope file or the core file:

| Mutant | Result |
|---|---|
| M1: no namespace check (delete lands in the request namespace) | 3 failed |
| M2: no namespace check, delete in the document's namespace (head) | 3 failed |
| M3: no name check | 5 failed |
| M4: no namespaced-kind check | 1 failed |
| M5: name not quoted | 2 failed |
| M6: identity drops the kind (core tests) | 6 failed |
| M7: identity always in the request namespace (core tests) | 1 failed |

## Five lines

1. Confirmed on PostgreSQL, both apply paths: head deletes a RoleBinding in another managed namespace, and it is a regression of this PR (base deleted in the request namespace).
2. `r2-outputs/final.diff` refuses any prune outside the request namespace before the first delete, and closes a second route through the name (`..` addressed the request's own Namespace); it applies to a fresh export with `patch -p1 -F0` and passes 137 service tests there, with `tests/core` at 1002 passed.
3. Cut from reviewer 1: the `plan_read.py` rewrite, the dedupe and the API-group check (to Backlog B9); its dot-name guard had no test, and now has five.
4. Backlog B8, High, predates the PR: apply mode also writes into another managed namespace; fix and 8 tests in `r2-outputs/backlog-1-write-scope.diff`.
5. Nothing ran on a real cluster; all cluster behaviour is from `FakeKube` and an httpx mock transport.
