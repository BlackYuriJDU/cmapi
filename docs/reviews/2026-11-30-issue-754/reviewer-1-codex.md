# Reviewer 1 · cmapi PR #755

**PostgreSQL was unreachable.** The sandbox denied the connection to `127.0.0.1:55432/cmapi_r1_755` with `Operation not permitted`. The PR and merged PostgreSQL cases both stopped in fixture setup on base, head and the patched copy. The job results below use in-memory dependencies.

**Request changes.** Head fixes backlog B1 for supported objects in the request namespace. It also gives an old manifest control over the destination of a delete. Both apply paths exercised that authority in the call-recorder tests. [Fix against head](r1-outputs/fix.diff) · [Patched tree](r1-outputs/patched-head/) · [Job tests](r1-outputs/test_jobs_offline.py)

## High · A previous manifest selects another managed namespace for deletion

At `head/cmapi/src/cmapi/core/sync.py:107`, the writer sends the namespace from `removed_objects` directly to the client. The helper takes an explicit namespace from the old object. The two job callers supply the request’s previous Git folder. The branch and merge checks authenticate the folder contents, and the live management check examines the **request’s** Namespace. None compares a proposed delete destination with that namespace. A hand-maintained document can therefore direct a request’s prune to a different team. This requires relevant content in the previous folder and a deliverer permitted to delete the resource in the destination. [Identity and set difference](head/cmapi/src/cmapi/core/plan_read.py) · [PR job](head/cmapi/src/cmapi/jobs/apply.py) · [Merged job](head/cmapi/src/cmapi/jobs/watch_sync.py)

The CRC ClusterRole grants cluster-wide delete on ResourceQuotas, LimitRanges, ServiceAccounts and RoleBindings. Its admission policy checks the destination Namespace’s managed label for these kinds. Another managed namespace satisfies that condition. The RoleBinding subject restriction explicitly exempts DELETE. Recursive comparison found the entire `deploy/` tree identical on base and head, including the helm template and the CRC manifest. The regression is in the use of existing authority. [CRC grant and admission policy](head/deploy/manifests/environments/crc/deliverer/00-cmapi-deliverer.yaml) · [Helm template](head/deploy/helm/cmapi/templates/rbac.yaml)

**Before and after.** For the foreign removal the recording client observed the foreign namespace in both head jobs. Base used the request namespace for a whole-file removal, which could delete a local namesake. The patch preserves the declared identity through comparison and refuses the entire prune batch before its first DELETE if any candidate falls outside the request. Both jobs report the refusal through their existing failure handling. Neither retries an invalid target. Apply still precedes prune, so an ordinary planned apply can already have occurred when the prune is refused. [Base writer](base/cmapi/src/cmapi/core/sync.py) · [Patched writer](r1-outputs/patched-head/cmapi/src/cmapi/core/sync.py) · [Refusal tests](r1-outputs/patched-head/cmapi/tests/service/test_apply_prune_scope_754.py)

## Inherited target-selection defects newly reachable from a kept file

- **High · API group confusion.** The client selects the resource collection using `kind` alone. A previous object declared in a different API group under a recognized kind can select the built-in collection for deletion. Changes between versions *within* a group correctly preserve identity. The patch checks the declared group against the client’s collection for each removal, including duplicate declarations, before any delete. It also refuses known cluster-scoped candidates in a namespace prune. The stock ClusterRole already denies deletion of kinds such as Node. [Resource table and client](head/cmapi/src/cmapi/core/clients/kube.py) · [Group and scope regressions](r1-outputs/patched-head/cmapi/tests/service/test_apply_prune_scope_754.py)
- **High · A name can select a different URL.** Head interpolates the old name directly into the DELETE URL. A URL delimiter in a RoleBinding name can truncate the transmitted name and select a namesake prefix that the plan still holds. The patch encodes the name as a single URL segment and rejects invalid segment names during batch validation. The HTTP-boundary regression checks the exact outgoing path using a mock. Base has the same URL builder. Both defects in this section already affected whole-file removals. [Base client](base/cmapi/src/cmapi/core/clients/kube.py) · [Patched client](r1-outputs/patched-head/cmapi/src/cmapi/core/clients/kube.py)

The base read also consulted explicit object namespaces. The new risk is passing that identity to the writer. B6 (an unmapped kind raises `KeyError`) and B7 (the local demo prunes by file) remain the separate #753 items. This review covers the prune write. [Full-plan design, D2 and backlog B1](head/docs/reviews/2026-11-27-issue-751/README.md)

## Other checks

| Question | Result |
|---|---|
| Can a move or duplicate remove a retained object? | The helper compares all named documents in the folder’s `.yaml` files by exact kind, effective namespace and name. A retained copy anywhere protects the identity. Removing the last copies produces one deletion. Same-name objects in different kinds or namespaces remain distinct. The Namespace itself is excluded. |
| Do case and version differences matter? | Kind and name comparisons are case-sensitive. The client’s kind table is also case-sensitive. An invalid kind spelling can fail lookup (B6). A version-only change for the same group and identity produces no prune. The group hazard above arises when resolving a removal to a client collection. |
| Do both apply paths fix B1? | Each job test supplied one dropped object in a kept file and one in a removed file. Base deleted only the whole-file removal. Head and fix deleted both exactly once, preserved the kept object, and reached their expected APPLIED or SYNCED transition. The existing renderer-based rename test passed on all three trees. |
| Do gitops and argocd still behave as on base? | In each mode an in-memory merged job confirmed a delivered plan and waited on an outstanding removal without obtaining a deliverer client. All four cases passed on base, head and fix. The Argo status and revision were supplied by the fixture. The jobs still compare the approved folder and read the plan. |
| Is the change free of other costs? | On head, each call to `read_plan` parses the current and previous folders for comparison, then parses them again inside `removed_objects`. Base reused the identities it had already parsed. This adds YAML parsing work on every confirmation poll. No latency measurement was made. |

## Test evidence

| Check | Base | Head | Patched |
|---|---:|---:|---:|
| Full `tests/core` | 994 passed, 119 skipped | 998 passed, 119 skipped | 1,000 passed, 119 skipped |
| Eight database-free job cases | 4 passed, 4 failed | 6 passed, 2 failed | 8 passed |
| Six prune-boundary and client tests | Different prune signature | 1 passed, 5 failed | 6 passed |
| PR’s two PostgreSQL cases | 2 setup errors | 2 setup errors | 2 setup errors |

The unmodified PR core test overlaid on base fails to collect because base lacks `removed_objects`. The two normal apply job failures on base provide the behavioral red test for B1. The other two base failures show its blind redirection of a foreign removal. The two head job failures are the new foreign writes. On the fresh patched tree the eight job cases, six identity tests, six boundary tests and existing rename test passed together (21 passed).

| Isolated mutation | Result |
|---|---|
| Head compares only the name when deciding retention | All four PR identity tests still passed. Two of six extended identity tests failed, including the same-name kind/namespace collision. |
| Head always substitutes the request namespace in the identity | All four PR identity tests still passed. The extended cross-namespace test failed (1 of 6). |
| Patch drops its namespace equality check and redirects deletes to the request namespace | The foreign-candidate boundary assertion failed (1 of 6). A same-name object in the request namespace receives no authority from the foreign declaration. |

The full core runs used the reference venv and a workspace-local `GOCACHE` after the default cache denied writes. For service tests the specified database and service venv were used with `CMAPI_MIGRATE_WAIT_SECONDS=0` on the repeat run. TokenSave served a different checkout with 30 stale files, so source evidence came directly from the supplied snapshots. Applying the supplied PR diff to a base copy reproduced the head snapshot byte for byte, including its file inventory. The exported fix applied with `patch -p1 -F0` to a fresh head copy, passed the reverse applicability check, and the documentation citation check found zero problems using the snapshot’s file inventory.

The following command repeats the focused run from the review directory using the service venv.

```sh
tree="$PWD/r1-outputs/patched-head/cmapi"
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$tree/src" \
  ../wt-655-outputs/venv-merged/bin/python -m pytest -c /dev/null --noconftest -q -p no:cacheprovider \
  r1-outputs/test_jobs_offline.py "$tree/tests/core/test_removed_objects_754.py" \
  "$tree/tests/service/test_apply_prune_scope_754.py" "$tree/tests/service/test_review_255_apply.py"
```

## Five-line summary

1. PostgreSQL verification remains pending because the sandbox denied the connection.
2. Both head apply paths solve B1 and can also delete in another managed namespace.
3. The patch refuses unsafe prune batches and encodes object names in DELETE URLs.
4. GitOps and Argo CD retained their tested read-only behavior. The deployment grants are identical.
5. The patched core suite and all 21 focused checks passed. Three mutations were detected.
