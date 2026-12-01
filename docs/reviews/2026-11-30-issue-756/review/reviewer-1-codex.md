**PostgreSQL was unreachable.** The sandbox denied the connection to `127.0.0.1:55432/cmapi_r1_759` with `Operation not permitted`. Four #756 service cases stopped in fixture setup on each tree. The worker results below use real worker and lifecycle code with in-memory test doubles. Reviewer 2 still needs to verify the persisted states and event history on PostgreSQL.

# Reviewer 1 · PR #759

**Verdict.** Head closes the reviewed cross-namespace write in #756 and gives the intended named refusal in #758. I found one Medium preflight defect and two Low input-handling defects. The Medium case allows the job to start writing local objects even though the approved folder cannot identify one of its targets. I recommend taking the attached patch before merge. [Fix against head](r1-outputs/fix.diff) · [Patched copy](r1-outputs/fixed/)

## Findings

| Severity and origin | Evidence on unmodified head | Fix and regression result |
|---|---|---|
| **Medium — empty object name.** Base already accepted this input. The new preflight promises one path segment and still accepts zero. | A kept LimitRange with an explicit empty `name` and a `generateName` survives the real renderer. The PR worker calls `mark_apply_started`. On both paths the stub accepted **seven local writes** before rejecting the empty target with a simulated 422. Appending an empty name in the real client produces a collection URL with a trailing slash. The actual API-server response was unmeasured. | Include the empty string in the shared name check. Both workers then emit the appropriate refusal in the tests before any client write. The service regression also checks a valid first document followed by the malformed one. |
| **Low — malformed namespace silently replaced.** Introduced by #759's body override. | `meta.get("namespace") or namespace` treats YAML false, zero, an empty sequence and an empty mapping as absent. Head writes all four with a valid namespace, changing the approved body. Their destination stays local. | Default only a missing, null or empty-string namespace. All four malformed cases now raise `ApplyRefused`. All three unspecified forms still produce a body naming the request namespace. |
| **Low — non-object metadata bypasses the refusal handler.** Present in the new preflight. Base also lacked a typed refusal for malformed metadata. | A nonempty YAML sequence in `metadata` raises `AttributeError` at `meta.get`. No client write occurs, but neither worker handles it as a permanent scope refusal. This was tested at the delivery boundary. A renderer may reject such a file earlier. | Check the metadata type before reading fields. The exception now names the invalid field and follows the existing refusal path. |

The patch changes the shared guard and apply preflight, adds nine service regressions, and relocates one documentation citation to the same source line content. The new regressions went from **6 failed, 3 passed** on original head code to **9 passed** on the patched copy. The diff applied to a fresh copy of head with zero fuzz. [Before](r1-outputs/logs/preflight-before.log) · [After](r1-outputs/logs/preflight-after.log)

## What the scope check covers

| Check | Observed result |
|---|---|
| Foreign namespace, spelling and YAML structure | The comparison is exact. A different team, a case change, trailing whitespace and a Unicode hyphen all refuse the batch. A named object preceding a bad document in a YAML stream produces zero writes. A Kubernetes `List` containing foreign items is refused as an unsupported kind. The loader ignores non-mapping YAML documents and the deliverer never expands their contents. |
| Cluster-scoped resources | ClusterRole, ClusterRoleBinding, CustomResourceDefinition and PriorityClass have no entry in the client resource table. Node has an entry marked cluster-scoped. All five refuse before the client is called. The Namespace exception checks its name against the request, and its client route uses that name. A differently named Namespace is refused. |
| Owner and generated names | With a specified object name, neither owner references nor `generateName` changes the named PATCH target. With only `generateName`, the missing name is already refused on head. The empty-string variant is the Medium finding above. |
| Generated objects | A real medium-tier rendering with an account and grant produced seven writes in the same order on base, head and patched head, with identical serialized bodies. This includes the generated token-issuer RoleBinding, whose subject namespace is legitimate. Changing the metadata namespace of a generated RoleBinding before delivery caused both head workers to refuse before writing. |
| Name encoding | `KubeClient.apply` and `delete` both use `quote(name, safe='')`. An httpx mock transport observed `sample%23%3F` as one segment for both verbs and the expected metadata namespace in the PATCH body. The folder boundary separately refuses dot segments, slash and percent, including `%2F`. Encoding alone leaves the dot segments unchanged. The workers take the namespace from the request row. The planning pipeline checks namespace labels. |
| Unsupported prune kind (#758) | A removed ConfigMap produces a refusal naming `ConfigMap/settings` on head and makes zero delete calls. On base the same test hits `KeyError`. The shared guard checks the kind before indexing the resource table. |
| Deliverer permissions | A recursive comparison of the deploy trees was empty. The base/head file comparison also showed no changes to example RBAC or the renderer. The patch changes neither. |

The request remains the unit of scope, while individual API calls remain the unit of persistence. Both workers preflight all apply documents, including the final write set produced for adoption. The PR worker checks them before recording a fresh `apply_started`, and `apply_folder` checks them before entering its client loop. The merged worker calls the same method after checking that Git main matches the plan. In the offline worker tests, a foreign generated object produced `pr_failed` from `pr_open` and `sync_timeout` from `merged`, mapping to `failed` and `sync_failed` with “nothing applied”. A retry with a previously recorded start retains the existing recovery semantics. [PR worker](head/cmapi/src/cmapi/jobs/apply.py) · [Merged worker](head/cmapi/src/cmapi/jobs/watch_sync.py) · [Lifecycle transitions](head/cmapi/src/cmapi/core/lifecycle.py)

A simulated 422 on a valid batch's second client call left the first local write recorded and the third unattempted. Both attempted writes named the request namespace. Apply also precedes prune validation on both paths, so an unsafe removal can leave local applies in place while deleting nothing. This ordering predates #759 and matches the #754 ruling. API-group identity remains the separately tracked B9/#753. [Delivery implementation](head/cmapi/src/cmapi/core/sync.py) · [Prior review](head/docs/reviews/2026-11-30-issue-754/README.md)

## Kubernetes sources

- D1 matches kubectl's `RequireNamespace`, which will “set a namespace if none is provided” and returns an error on a mismatch. cmapi's own `plan_read._identity` already assigns the request namespace to a namespaced object with no namespace. [Kubernetes CLI runtime](https://pkg.go.dev/k8s.io/cli-runtime/pkg/resource#RequireNamespace) · [cmapi read identity](head/cmapi/src/cmapi/core/plan_read.py)
- The release-1.31 API server's `checkName` tests `len(objNamespace) > 0 && objNamespace != namespace` and reports “the namespace of the object (%s) does not match the namespace on the request (%s)”. The mock transport checked URL and body independently. [Kubernetes API server source](https://raw.githubusercontent.com/kubernetes/apiserver/release-1.31/pkg/endpoints/handlers/rest.go)
- Kubernetes documents name generation “in a resource create request” and specifies that a path-segment name “may not contain "/" or "%"”. The deliverer uses named server-side PATCH. [Kubernetes object names](https://kubernetes.io/docs/concepts/overview/working-with-objects/names/)
- “Cross-namespace owner references are disallowed by design.” A namespaced dependent can have a cluster-scoped owner. Ownership affects garbage collection. The dependent's own identity selects the request URL. [Kubernetes owners and dependents](https://kubernetes.io/docs/concepts/overview/working-with-objects/owners-dependents/)

## Test evidence

| Suite | Base (#755) | Head (#759) | Patched head |
|---|---:|---:|---:|
| PR's #756 service file | 9 failed, 4 DB setup errors | 9 passed, 4 DB setup errors | 9 passed, 4 DB setup errors |
| Reviewer checks, using each version's own public apply signature | 2 passed, 21 failed | 21 passed, 2 failed | 23 passed |
| New malformed-identity regressions | — | 3 passed, 6 failed | 9 passed |
| Core suite | 1,000 passed, 119 skipped | 1,000 passed, 119 skipped | 1,000 passed, 119 skipped |

Seven of the nine base service failures reflect the old method signature. The reviewer's compatible harness exercises the old method directly. Its two passing base cases were generated-folder compatibility and delete encoding. The patched focused run covering #754, #756, #759 and the file-rename regression passed all 30 selected cases. Both mutations of head failed their selected test for the expected reason. Bypassing the namespace comparison lost the required refusal. Omitting the namespace assignment left the written body without `metadata.namespace`. Both mutation runs used a mock client. [Reviewer checks](r1-outputs/test_review_scope.py) · [Test logs](r1-outputs/logs/)

Runs used the two Python environments specified in the brief. For offline reviewer checks, run `python -m pytest /absolute/path/to/r1-outputs/test_review_scope.py -q` from the chosen tree's `cmapi/` with the service interpreter and `PYTHONPATH=src:tests/service`. The core runs used a writable Go build cache. The database runs with immediate failure used `CMAPI_MIGRATE_WAIT_SECONDS=0`. The review export has no TokenSave index, so the source findings come from direct inspection.

## Five-line summary

1. Head prevents the reviewed cross-namespace writes on both worker paths.
2. One Medium empty-name defect lets an invalid batch begin local writes.
3. The patch fixes that defect and two Low malformed-metadata cases.
4. All 23 offline review checks pass on the patched copy, and both guard mutations were detected.
5. PostgreSQL verification of the four service scenarios remains with reviewer 2.
