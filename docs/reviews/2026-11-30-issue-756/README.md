# #756: apply delivery writes in the request's own namespace only

**Severity:** High, security. It predates PR #755. Found by reviewer 2 of #755 as Backlog B8
(`docs/reviews/2026-11-30-issue-754/reviewer-2-fable.md`, section 5).

## What was wrong

In `delivery.mode: apply`, the deliverer is cluster-scoped, and its admission policy admits every cmapi-managed namespace.
The renderer keeps each ResourceQuota and LimitRange that is not cmapi's own as Git holds it (D9), so the plan can hold a
document that a person wrote. `KubeClient.apply` took the namespace of the write from that document, and
`ApplyDelivery.apply_folder` checked nothing. A kept `LimitRange` naming `metadata.namespace: other-team` was server-side
applied, with `force=true`, into `other-team`. This was measured on PostgreSQL through both apply paths.

## The fix

| File | Change |
|---|---|
| `cmapi/src/cmapi/core/sync.py` | `scoped_documents(files, namespace)` checks every document before the first write and raises `ApplyRefused`, naming the reason. Each must be the request's Namespace, or an object in the request's namespace with a one-segment name (`_outside`, now shared with `prune_objects`). Every namespaced document is written with `metadata.namespace` set to the request's namespace. `apply_folder(files, namespace)` writes only what `scoped_documents` returns |
| `cmapi/src/cmapi/jobs/apply.py` | The PR path checks the documents before `apply_started`, so a refusal ends the PR `failed` with nothing applied. `ApplyRefused` is handled with `PruneRefused` |
| `cmapi/src/cmapi/jobs/watch_sync.py` | The merged path passes the request's namespace. `ApplyRefused` ends the request `sync_failed` at once, with its reason |
| `cmapi/src/cmapi/core/clients/kube.py` | `apply` percent-encodes the name, as `delete` already did (#755) |

## Decisions

**D1: a kept document with no `metadata.namespace` is written into the request's namespace.** This is the coordinator's
ruling. Reviewer 2's patch refused such a document; this change does not. Three sources agree on it:

- The read already treats such a document as the request's. `plan_read._identity`: "with the request's namespace for a
  namespaced object that names none."
- kubectl does the same with `-n`. In `k8s.io/cli-runtime`, `pkg/resource/visitor.go` (release-1.31, fetched 2026-11-30,
  <https://raw.githubusercontent.com/kubernetes/cli-runtime/release-1.31/pkg/resource/visitor.go>), the comment on
  `RequireNamespace` says: "RequireNamespace will either set a namespace if none is provided on the Info object, or if the
  namespace is set and does not match the provided value, returns an error. This is intended to guard against
  administrators accidentally operating on resources outside their namespace." Its error reads: "the namespace from the
  provided object %q does not match the namespace %q."
- The API server accepts a body with no namespace on a namespaced URL, and refuses a body whose namespace differs from the
  URL. In `k8s.io/apiserver`, `pkg/endpoints/handlers/rest.go` (release-1.31, fetched 2026-11-30,
  <https://raw.githubusercontent.com/kubernetes/apiserver/release-1.31/pkg/endpoints/handlers/rest.go>), `checkName` has
  `if len(objNamespace) > 0 && objNamespace != namespace`, which returns "the namespace of the object (%s) does not match
  the namespace on the request (%s)."

cmapi sets `metadata.namespace` on each document it writes, so the URL and the body always name the same namespace.

Before this change, such a document was sent to the cluster-wide collection path (`/api/v1/limitranges/<name>`). This is
read from `resource_path`, and in `FakeKube` it was stored outside payments-dev. It was never written into the request's
namespace. What a real API server answers to that PATCH was not tested.

**D2: the PR path refuses before `apply_started`.** If `ApplyRefused` were raised only inside `apply_folder`, it would come
after `mark_apply_started`. The request would then end `sync_failed`, with the note "the cluster may hold part of …",
which is false because nothing was written. Checking first follows the pattern of the unmanaged-namespace refusal just
above it: the PR ends `failed`, and its note ends "nothing applied". `apply_folder` still checks every document itself,
because it is the one write path.

**D3: a kind with no API path is refused by name (#758, Low).** `_outside` checks the kind before it reads `RESOURCES[kind]`.
Before this change, a removed `ConfigMap` made `prune_objects` raise `KeyError`, which the worker retried up to
`MAX_ATTEMPTS`. Now it is refused at once: `nothing pruned: ConfigMap/settings: cmapi has no API path for ConfigMap`. This
was filed as #758 and fixed here, because it sits in the lines this change edits.

**Out of scope:** the API-group check (B9, Low, #753) is unchanged. `examples/local/adapters.py` is the in-memory
reference app, has no cluster client, and is unchanged.

**Way out of a refusal:** remove the foreign document from the folder in Git, then send the change again.
- **PR path:** the request is `failed`, and nothing was applied.
- **Merged path:** the request is `sync_failed`. `:retry` refuses again, so use `:revert`.

## Tests

`cmapi/tests/service/test_apply_write_scope_756.py` had 13 tests at first; after review it collects 33 cases (8 failed on unmodified head, 25 passed; see "Review" below):

- reviewer 2's eight, with the no-namespace case changed to expect a write into the request's namespace;
- two PostgreSQL tests of both apply paths (`pr` and `merged`) for the no-namespace case;
- one test of the write, with the namespace set;
- one test of a kind with no API path, in apply;
- one test of a kind with no API path, in prune (#758).

`test_review_255_apply.py` follows the new signature.

## Runs

Every service run used `venv-merged`, with PostgreSQL 16 at `127.0.0.1:55432/cmapi_impl_756`. No cluster was used: all
cluster behaviour comes from `FakeKube` and a `Mock` client. Logs are in `wt-756-outputs/`.

| Run | Result |
|---|---|
| The new file on head 215f6921 (source stashed) | 13 failed. Both `pr` and `merged`: "a write in another team's namespace". Both no-namespace paths: written as `LimitRange//team-limits`, not in payments-dev. The unit tests: the old signature, `KeyError: 'ConfigMap'`, and `review#1` unquoted |
| The new file, fixed | 13 passed |
| Mutants (`mutants.sh`), each weakening one guarantee | 8 of 8 killed |
| The touched and apply, delivery, deliverer-grants and gitops files (11) | 150 passed |
| `tests/core`, `venv-ref` | 1002 passed, 117 skipped |
| `scripts/doc-citations.py --check` | 0 problems, after `--relocate` moved 15 citations of `docs/21` (the hoisted `quote` import), each target read, then `--write` |

## Review and the coordinator's rulings (2026-11-30)

**Reviewers:**
- **Reviewer 1:** Codex gpt-6.2-astra xhigh (`review/reviewer-1-codex.md`).
- **Reviewer 2:** Opus 5.5 high, on PostgreSQL (`review/reviewer-2-opus.md`).

Fable wrote the base patch, so it did not review.

| Finding | Ruling |
|---|---|
| Medium: an empty object name (with `generateName`) passed the preflight. Both paths wrote 5 objects and then `LimitRange/payments-dev/`, and ended `synced` | **Fixed**: refused before any write. The PR path ends `failed` with no `apply_started`; the merged path ends `sync_failed` |
| Low, new in #759: a falsy namespace (`false`, `0`) was rewritten into the request namespace | **Fixed**: refused |
| Low: non-object metadata | **Fixed** in `sync.py`. Through the API the renderer crashes first with a 500, which predates #759 and goes to #753 |

**Reviewer 2's search for other routes found none.** Each case is now a test, refused before any write:
- lookalike spellings: case, a trailing space, U+2010 and a zero-width space, on PostgreSQL through both paths;
- a List with items from another namespace;
- ClusterRole, ClusterRoleBinding, CRD and PriorityClass;
- a Namespace object with a different name;
- `generateName` with no name.

**Retracted by reviewer 2:** the hypothesis that an empty-name prune becomes a deletecollection. `plan_read._docs` drops unnamed objects, and the deliverer has no `deletecollection` verb.

**Runs (reviewer 2):**
- the final test file on unmodified head: 8 failed, which are exactly the new regressions, and 25 passed;
- a fresh export with `-F0`: 127 of 127 on 10 files;
- `tests/core`: 1002 passed.
