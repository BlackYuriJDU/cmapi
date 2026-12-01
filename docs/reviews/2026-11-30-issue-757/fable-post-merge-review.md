# Third review (Fable 5.2) · #752 `delivery.mode: gitops` and #750 adoption findings

Reviewed: `main` at `bf06c1af`, the export `review-fable-1130/main/`, read-only. Reviewer: Fable 5.2, which wrote none of
it. Codex and Opus each reviewed it once; this report holds what they did not find, and says where their findings still hold.

No repository, GitHub or cluster was changed. No command was refused by the permission system. No cluster was used: every
result below is from the test doubles, on PostgreSQL 16 at `127.0.0.1:55432` (database `cmapi_fable_1130`) for the service
tests and the reference venv for the core tests.

## Result in short

- **Target 1, the claim "no false `synced`": it holds for everything the renderer writes.** I found no way to get `synced`
  from a rendered plan that the cluster does not hold. Two Low gaps are in plans that hold what a person committed (a kind
  outside the five, an object that names another namespace). Two findings are false failures, not false confirmations: a
  `:retry` in `apply` mode that has no clock (Medium), and an answer that is not JSON in `argocd` mode (Low).
- **Target 2, "every real deviation adds the extra approver": it does not hold in three cases.** Keys that only cmapi or an
  operator may set are adopted with no finding at all (Medium). Under Flux, the `skipped-key` promise "stays on the cluster"
  is false for a key that `kubectl label` wrote (Medium). A provisioner's label with a value the site does not list is
  informational (Low, the owner's call). The opt-in exemption of the policies is exact: nothing found.

| # | Severity | Target | Finding | New, or known |
|---|---|---|---|---|
| F1 | Medium | 2 | A system or operator-only key that the namespace already holds is adopted with no finding | New |
| F2 | Medium | 2, and 1 (`gitops` with Flux) | A `skipped-key` left out of Git is removed by Flux, though the plan says it stays | New |
| F3 | Medium | 1 | `apply` mode: a `:retry` keeps the first clock, so it gets one read | New (the defect is #286's; #752's stricter read makes it bite) |
| F4 | Low | 1 | The read skips a planned object of a kind outside the five | New; the removal side is the known B5 |
| F5 | Low | 1 | The read confirms an object in the namespace its file names, not the request's | New |
| F6 | Low | 1 | `argocd` mode: an answer that is not JSON is `sync_failed` in under four minutes | New (predates #752) |
| F7 | Low, the owner's call | 2 | An adoption label with an unlisted value is informational | New |

Everything is in `fix.diff` (one patch, `patch -p1 -F0`), with the tests in `tests/`. Each test fails on `main` and passes
with the fix; the runs are at the end.

---

## Medium

### F1. A key of cmapi's or of an operator's that the namespace already holds is adopted with no finding

**Where.** `cmapi/src/cmapi/core/metadata.py:1473` (`adoption_findings`: `if key in ignore or key in self.system: continue`,
and no branch for an operator-only key), `core/adoption.py:421` (`stamp` records only the keys that cmapi writes over),
`core/pipeline.py:749` to `791`.

**What happens.** D3 keeps every key of the live namespace. `adoption_findings` skips each system key and has no case for an
operator-only one, and `stamp` only reports a system key whose value cmapi replaces. So a key that the adoption does *not*
write is kept in Git with no finding, and `actionableFindingCount` stays 0. cmapi then acts on that key:

| Held key | What cmapi does with it after the adoption | Source |
|---|---|---|
| `cmapi.net/expires-at` (annotation), `cmapi.net/expiry` (label) | The namespace enters the expiry cycle: notices, grace, then the delete request of the expired-namespace policy | `jobs/expire_check.py`: "reads each managed Namespace that carries `cmapi.net/expires-at` from the watch cache" |
| `cmapi.net/protected`, `do-not-delete` | The namespace is protected, though "only an operator protects (#366)" and D20 says "an operator-only key needs `namespaces:protect`, as on any change" | `metadata-keys.yaml` `operatorOnly`; `approval-rules.yaml` `protected.labels` |
| `cmapi.net/beyond-tier` on a ResourceQuota or LimitRange | Its keys read as values approved beyond the tier | `core/tiers.py:670` `rendered_overrides`; D4: "an adopted object gains no annotation that reads as an approval it never had" |

**Measured on `main`** (run 46's namespace, requester `ola`, role `cmapi-requester`, no `namespaces:protect`): with
`cmapi.net/protected: "true"`, `do-not-delete: "true"`, `cmapi.net/expiry: managed`, `cmapi.net/expires-at: 2025-01-01`
and `cmapi.net/beyond-tier` on it, the plan lists only run 46's own nine findings and asks for
`[{approver-platform, 1, "Adoption of an existing namespace"}]`. The planned `namespace.yaml` holds all five keys.

Neither earlier review has it: their reports do not name `protected`, `expires-at` or an operator-only key.

**Why Medium.** It is the question the brief asks, answered yes: a real deviation escapes the extra approver, and it is
worse than "counted as informational", because it is not listed at all. A requester who can label the namespace gets an
operator's protection through self-service. A namespace that carries an old expiry date is later deleted by cmapi's own
policy. It is not High: it needs someone to have put cmapi's keys on an unmanaged namespace, and the delete still goes
through the delete request.

**Fix.** `held_owned_keys` (`core/adoption.py`): for the Namespace and each adopted ResourceQuota and LimitRange, each label
and annotation whose class is `system` and that D4 does not write is `system-key-held`; on the Namespace, each
`operatorOnly` key is `operator-only-key-held`. Neither is in `INFORMATIONAL_FINDINGS`, so each counts. D4's keys move into
one function, `stamps(owner)`, which `adopted_files` and the new check both read, so the two cannot drift. Nothing is
changed on the object: D3 stands.

**Tests** (`tests/service/test_adoption_review_1130.py`, red on `main`):
- `test_an_expiry_that_the_namespace_already_carries_adds_the_findings_approver`
- `test_a_protection_label_that_the_namespace_already_carries_adds_the_findings_approver` (both labels)
- `test_an_approval_mark_that_a_quota_already_carries_adds_the_findings_approver`
- control, green on both: `test_the_keys_that_the_adoption_writes_itself_are_no_such_finding` (one approval)

### F2. Under Flux, a key that the plan says "stays on the cluster" is removed

**Where.** `core/adoption.py:327` (`skipped_keys`, the `elif managers:` branch: `kept=False`, "none of its managers is
kubectl-client-side-apply ... so it stays on the cluster"), and `INFORMATIONAL_FINDINGS` (`skipped-key`).

**What happens.** D3a's rule is Argo CD's: only `kubectl-client-side-apply` is taken over, so a key that `kubectl label` or
`kubectl create` wrote keeps its owner when Git leaves it out. #751 made Flux a supported deliverer (`delivery.mode: gitops`,
`delivery.signal: flux`), and Flux does not behave that way. The primary sources, fetched 2026-11-30:

- fluxcd/kustomize-controller, `internal/controller/kustomization_controller.go` at `9ed68b79`
  (<https://raw.githubusercontent.com/fluxcd/kustomize-controller/main/internal/controller/kustomization_controller.go>):
  the managers it replaces are `{Name: "kubectl", OperationType: metav1.ManagedFieldsOperationApply}` ("to undo changes made
  with 'kubectl apply --server-side --force-conflicts'"), `{Name: "kubectl", OperationType: metav1.ManagedFieldsOperationUpdate}`
  ("to undo changes made with 'kubectl apply'"), `{Name: "before-first-apply", ...}` and its own name with `Update`.
- fluxcd/pkg, `ssa/patch.go` at `3a999db0`, `matchFieldManager`: "When true, requires an exact match. When false, it uses
  prefix matching", and `return strings.HasPrefix(entry.Manager, manager.Name)`. `ExactMatch` is not set in the list above,
  so `kubectl-label`, `kubectl-create`, `kubectl-edit` and `kubectl-patch` all match. `ssa/manager_apply.go` runs this
  (`cleanupMetadata`) on every apply of an object that exists, before the apply.
- Flux, FAQ (<https://fluxcd.io/flux/faq/>): "If you use kubectl to edit an object managed by Flux, all changes will be
  undone when kustomize-controller reconciles a Flux Kustomization containing that object."

So a label such as `pod-security.kubernetes.io/enforce: privileged`, set with `oc label namespace` (manager
`kubectl-label`), is left out of Git, reported as the informational `skipped-key` with the words "so it stays on the
cluster", approved with the base approval, and removed by Flux's first sync. The namespace's pod security changes. The
full-plan read does not see it: keys under a skip prefix are left out (`plan_read.py:236`), so the request is `synced`.

**Why Medium.** The live object changes in a way the plan says it will not, on a security label, with no extra approver.
It needs three things together: Flux as the deliverer, an adoption, and a skip-prefix key written by a `kubectl` manager.
On OpenShift the label synchroniser writes the pod-security labels under its own manager, which is not affected; a label a
person set by hand is.

**Not measured:** this is from Flux's source and FAQ. No Flux ran. A kind cluster with Flux would prove it in one sync.

**Fix.** `adoption.yaml` gets `skip.takenOverManagers`: a list of field manager names or shell globs whose fields the
deliverer takes over. A key under a skip prefix that one of them wrote stays in Git with `skipped-key-kept` (counted), as a
client-side apply's key already does. The default is empty, which is Argo CD's rule, so run 46's namespace still needs one
approval. A Flux site sets `["kubectl*", before-first-apply, kustomize-controller]`; docs/18 and the adoption design's D3a
say so, with the sources. An unknown key under `skip` now stops the start, so a misspelt `takenOverManagers` cannot load as
"none".

**For the owner or the coordinator.** I kept this a setting, because #750's review cut "the delivery-mode plumbing". The
alternative is to derive the list when `delivery.signal` is `flux`. That is safer for a site that forgets the setting, and
it is the plumbing that was cut. I recommend the derivation as a follow-up decision.

**Tests** (same file, red on `main`):
- `test_under_flux_a_key_that_kubectl_label_wrote_stays_in_git_and_is_judged`
- `test_a_manager_list_that_is_not_one_stops_the_start`
- control, green on both: `test_under_argo_cd_the_same_key_is_left_out_as_before`

### F3. `apply` mode: a `:retry` of an apply that had not finished keeps the first clock

**Where.** `cmapi/src/cmapi/jobs/apply.py:168` (`_wait`), against `routers/requests.py:248`.

**What happens.** The route sends the retried job a new clock, `payload={"since": utcnow().isoformat()}`, as it does to
`watch_sync`, whose comment says why: "A :retry restarts the clock; the merge time would leave it one attempt"
(`watch_sync.py:106`). `apply.py` never reads it. `_wait` measures from the last `apply_started` event, and a retry writes
no new one (`mark_apply_started` runs only when `not started`). So a retry made after `syncTimeout` is past its deadline
before it starts: it applies, reads once, and if that read is not the plan yet it stops with "refused", and the request
stays `sync_failed`.

**Measured on `main`:** the events of the request end
`('retry', 'retry requested'), ('refused', 'not confirmed after 7201 s: the reader has not seen the apply yet')`.

**Why it matters now.** The confirming read is cache-first (D2) and runs in the same job, straight after the apply. When a
retry's apply changes anything, the first read can still see the cached object from before it. Before #752 the read
compared the Namespace and the quota's hard values; now it compares the full plan, so more can differ on that first read.
The operator's way out is to retry again and hope. CRC runs in this mode.

**Fix.** Four lines in `_wait`: the clock is the later of the last `apply_started` and `payload.since`.

**Test** (`tests/service/test_delivery_review_1130.py`, on a real repository through `test_git_layer`'s fixture):
`test_a_retried_apply_waits_on_its_own_clock`.

---

## Low

### F4. The read skips a planned object of a kind outside the five

**Where.** `core/plan_read.py:254` (`if kind not in counts: continue`).

A `:revert` restores the folder that Git held before the reverted request (`jobs/open_pr.py:83`, `files = prev`), and that
is whatever a person committed: a NetworkPolicy, say. The read skips it and can say `synced` without reading it. The same
object *removed* by a plan is a difference (`Unreadable`, the known B5), so the two directions disagree. The renderer never
writes such a kind, so no ordinary request reaches this.

**Fix.** Every planned object is read. A kind outside the five must be present; one the reader cannot read is a
difference, as its removal is. The note of a confirmation says what was only seen: "and 1 object of another kind is
present, not compared". **A consequence to accept:** a revert that restores a kind with no reader path now ends
`sync_failed`, like B5, instead of `synced` unread. B5's own fix (say so, and document that the folder holds rendered
kinds) covers both.

**Tests** (`tests/core/test_read_plan_review_1130.py`): `test_a_planned_object_of_a_kind_the_read_cannot_read_is_not_confirmed`,
`test_a_planned_object_of_another_kind_that_the_reader_can_read_must_be_there`.

### F5. The read confirms an object in the namespace its file names, not the request's

**Where.** `core/plan_read.py:97` (`_identity`: `meta.get("namespace") or namespace`).

A change keeps each ResourceQuota and LimitRange it does not own "as Git holds it" (`render/manifests.py:290`), and nothing
checks that a folder's object names the folder's namespace (I searched `pipeline.py`, `render/manifests.py`, `validate/`
and `tiers.py`). The planner counts such an object as the request's namespace's. The read then looks for it in the
namespace the file names, finds it, and reports "1 ResourceQuota ... match the plan" for a namespace that has none.

**Measured on `main`** through the renderer: a second quota committed into `payments-dev`'s folder with `namespace:
payments-prod` is kept as written by a label change, and the read answers "2 ResourceQuotas ... match the plan" while
`payments-dev` holds one.

This is reviewer 1's "identity" idea from the other side. Reviewer 2 refuted H2b rightly: a GET cannot return another
object. This is the *plan* naming another namespace, which is reachable through a hand-written file.

**Fix.** A namespaced object, planned or removed, that names another namespace is a difference on `metadata.namespace`.
**Better, as a follow-up:** refuse such a folder at plan time, as `folder_not_yaml` refuses a file it cannot parse. That
needs a new problem code in the contract, so it is not in this patch.

**Test:** `test_an_object_that_names_another_namespace_is_not_this_requests`.

### F6. `argocd` mode: an answer that is not JSON ends `sync_failed` in minutes

**Where.** `jobs/watch_sync.py:200` (`except (_NotYet, ClusterUnreachable, KubeError, GitUnavailable)`).

`ArgoCdSignal.status` reads the Application with `client.get`, which raises `BadResponse` for a body that is not JSON (a
proxy's page, #419). It is not in the `except`, so the job fails. The worker retries at 5, 15, 45 and 135 s, and after the
fifth attempt moves the request to `sync_failed` (`worker.py:166`). A cluster that does not answer at all waits for
`syncTimeout`, 30 minutes. `gitops` mode is not affected: `_live` and `deliverer_signal` both catch it.

**Fix.** `BadResponse` joins the `except`. **Test:** `test_argocd_an_answer_that_is_not_json_is_a_wait`.

### F7. An adoption label with a value the site does not list is informational (the owner's call)

**Where.** `core/metadata.py:1476`.

`adoptionLabels` lists the provisioners a site knows (`recognise`). A value outside the list is reported with the same code,
`adoption-label`, and only the words "(not a recognised value)" differ. So `company.net/provisioner: terraform-prod` needs
one approval, as `cluster-configs` does. **Measured on `main`:** one approval. The design's table counts `instance-label`
because "another tool may own the namespace"; an unlisted provisioner is the same doubt.

**Fix.** The unlisted value gets its own code, `adoption-label-unrecognised`, which counts. The listed one is unchanged.
If the owner reads D7 as "any provisioner label is only a mark", drop this hunk: it is separate from the others.

**Test:** `test_a_provisioner_that_the_site_lists_stays_informational_and_another_one_is_judged`.

---

## What I checked and could not break

### Target 1

| Question | Verdict | Evidence |
|---|---|---|
| Kinds the renderer emits but the read skips | **Holds.** The renderer writes five kinds (`render/manifests.py:230` to `279`), and `_ORDER` has the same five | Read; `test_read_plan_751.py` passes |
| Keys hidden by `liveOnlyKeys`, D3 skips or the Argo CD wildcard | **Holds under the shipped configuration.** Every key those rules hide has a reserved prefix. No request can set *or remove* a reserved key (`metadata.py:1312`: `cls in ("system", "reserved")` is `reserved_key`, for a `null` too), and the loader refuses a declared key under one. So a hidden key in a plan always has Git's earlier value | Read, not tested |
| The same, with a site's own configuration | **Residual, the family of B3.** Nothing refuses a `liveOnlyKeys` glob or a skip prefix that covers a declared key. B3 covers only a skip prefix over `cmapi.net/`. Not counted as a finding; B3's check should cover both lists | Read, not tested |
| Quantities and LimitRange defaults | **Holds.** I fetched Kubernetes v1.31.0 `pkg/apis/core/v1/defaults.go` and `zz_generated.defaults.go` again: `SetDefaults_LimitRangeItem` is the three loops that `defaulted_limit` copies, for `LimitTypeContainer` only, and `SetObjectDefaults_LimitRange` rounds all five maps (`val.RoundUp(milliScale)`), as `SetObjectDefaults_ResourceQuota` rounds `Spec.Hard` | Source fetched 2026-11-30 |
| A right name in the wrong namespace | **F5** | Test |
| A stale watch-cache hit, beyond B4 | **Nothing else.** The registry's cache stores whole objects (`registry.py:545`: no `project`; `ledger.admit` returns the value). ServiceAccounts and RoleBindings are listed directly, without `limit` or `resourceVersion`, so in one consistent response | Read |
| Removals across files and kinds | **Holds in the read**: removals are by kind, namespace and name, not by file. #754 is the `apply` write side | Read; the existing rename test |
| A request open for ever | **None found.** A `watch_sync` or `prune` job that keeps raising is moved to `sync_failed` after five attempts (`worker.py:166`). A change in `awaiting_prune` is bounded for everything but removals, which is the design (notice, `CmapiPruneStuck`) | Read |
| A false `sync_failed` under Argo CD, Flux or server-side apply | **F3 and F6.** Flux's `kustomize.toolkit.fluxcd.io/*` labels, Argo CD's tracking keys and a Kyverno label are live keys that the plan does not hold, so they are not compared. A dropped key that another manager co-owns stays live and ends `sync_failed`: that is D2's stated design, and it names the key | Read; the existing server-added-keys test |

One note, not a finding: `_grant` compares subjects exactly. `SetDefaults_Subject` (v1.31.0 `pkg/apis/rbac/v1/defaults.go`,
fetched) leaves a ServiceAccount's `apiGroup` empty and sets `rbac.authorization.k8s.io` on a User or Group. The renderer
writes only ServiceAccount subjects, so this cannot differ today. A hand-written binding with a User subject, restored by a
revert, would.

### Target 2

| Question | Verdict | Evidence |
|---|---|---|
| A site-bounded key | **Holds** (#750's H2 fix): `_bound` runs for an uninterpreted key before `continue`, and for a scoped quota | Read; the existing bounded-key test passes |
| A validator finding | **Holds**: `len(validated)` is added whole, whatever the policy's name | Read; the existing test passes |
| A held failure | **Holds**: `len(held)` is added, and each becomes `policy-ratcheted` | Read; the existing test passes |
| A key that is both skipped and governed | **Cannot happen under the shipped configuration** (every skip prefix is reserved). With a site's skip prefix over a declared key, the key is left out of Git and its value is never checked: B3's family, as above | Read, not tested |
| The five informational codes | `skipped-key`: **F2**. `adoption-label`: **F7**. `not-adopted`, `scoped-only`, `uninterpreted-key`: nothing found | |
| The opt-in exemption | **Exact.** `_other_key_checks` builds one `exempt` term, `k == <label> && labels[k] == <value>`, for labels only, and uses it in both policies: `prefix` (through `allowed`) and `max` (through `counted`). The annotation policies do not get it. Both callers of `render_bundle` pass `cfg.adoption.label` and `.value` (`core/context.py:114`, `tools/policies.py:24`) | Read; `test_adoption_findings_746.py` passes |

One observation, not counted: a namespace whose every quota is scoped has no namespace-wide quota, and gets `scoped-only`
(informational), where a namespace with no quota gets `no-resourcequota` (counted). The design lists `scoped-only` as
informational on purpose, so I did not change it.

---

## The patch

`fix.diff`, against `main`, 12 files:

| File | Change |
|---|---|
| `cmapi/src/cmapi/core/adoption.py` | `stamps`, `held_owned_keys`; `skip.takenOverManagers` and its branch in `skipped_keys`; an unknown key under `skip` stops the start |
| `cmapi/src/cmapi/core/metadata.py` | `adoption-label-unrecognised` |
| `cmapi/src/cmapi/core/pipeline.py` | The held-key findings join the plan |
| `cmapi/src/cmapi/core/plan_read.py` | Every planned object is read; an object of another namespace is a difference |
| `cmapi/src/cmapi/jobs/apply.py` | The retry's clock |
| `cmapi/src/cmapi/jobs/watch_sync.py` | `BadResponse` is a wait |
| `cmapi/tests/core/test_read_plan_review_1130.py`, `cmapi/tests/service/test_adoption_review_1130.py`, `cmapi/tests/service/test_delivery_review_1130.py` | The tests |
| `docs/18-configuration.md`, the two design records | The setting, the new codes, D3a under Flux, and this review |

No contract change: finding codes are free text in the API document, and no model changed. `examples/` is a symlink to
`cmapi/src`, so it is not in the patch.

**Each hunk stands alone**, so the coordinator can take F1 and F3 and leave F7, for example. F4 and F5 share
`plan_read.py`.

## Runs

Cluster: none. Database: PostgreSQL 16 at `127.0.0.1:55432`, `cmapi_fable_1130`. The full service suite was not run (the
owner's rule); CI gates the rest. Logs are in `outputs/logs/`.

| Run | Tree | Result | Log |
|---|---|---|---|
| The new core tests | `main` plus the tests | **3 failed**, 1 passed (the control) | `red-core.log` |
| The new service tests (2 files) | `main` plus the tests | **9 failed**, 2 passed (the two controls) | `red-service.log` |
| `tests/core`, whole | `main` plus `fix.diff` | **1000 passed**, 117 skipped (`main` has 996: the 4 new ones) | `fixed-core.log` |
| 13 service files: the 2 new ones, `test_adoption_26`, `test_adoption_findings_746`, `test_adoption_delivery_733`, `test_self_service_adoption_739`, `test_gitops_delivery_751`, `test_review_255_apply`, `test_git_layer`, `test_watch_sync_client_once_402`, `test_review_d_delivery`, `test_second_pass`, `test_flow` | `main` plus `fix.diff` | **251 passed** | `fixed-service.log` |
| `fix.diff` on a fresh copy of the export, `patch -p1 -F0` | fresh | 12 files patched, no fuzz and no rejects; `diff -rq` against the tested tree shows no difference | |
| The new tests on that fresh copy | fresh plus `fix.diff` | core: 66 passed, 4 skipped (4 files); service: **11 passed** | `verify-core.log`, `verify-service.log` |

Also measured on `main`, without a test file: the renderer keeps a hand-committed ResourceQuota that names `payments-prod`
in `payments-dev`'s folder, and the read answers "1 Namespace, 2 ResourceQuotas and 2 LimitRanges match the plan" while
`payments-dev` holds one quota (F5).

**Not run:** the Kyverno CLI tests (they skip without the pinned CLI), the chart and CRC script tests (nothing they read
changed), any cluster, and Flux itself (F2 rests on Flux's source and FAQ).

## Five-line summary

Target 1: no false `synced` found for anything the renderer writes; the five kinds, quantities, defaults, skip rules and the lock were read again and hold.
Target 1 findings: an `apply`-mode `:retry` has no clock of its own (Medium), and three Low ones: a planned kind outside the five is skipped, an object naming another namespace is confirmed there, and a non-JSON answer in `argocd` mode fails in 200 s.
Target 2: a system or operator-only key the namespace already holds (expiry, protection, beyond-tier) is adopted with no finding and one approval (Medium); under Flux a `skipped-key` written by `kubectl label` is removed though the plan says it stays (Medium, from Flux's source, not run); an unlisted provisioner value is informational (Low, the owner's call).
The policies' opt-in exemption is exact, and the #750 fixes (site-bounded key, validator and held findings) hold.
`fix.diff` applies with `patch -p1 -F0`; 12 new tests fail on `main` and pass with it; core 1000 passed, 251 service tests in 13 files passed.
