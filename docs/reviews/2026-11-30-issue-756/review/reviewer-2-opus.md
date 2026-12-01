# Reviewer 2 (Opus 5.5, high) · PR #759 (closes #756 and #758)

**PostgreSQL was reachable.** Every service result below ran on PostgreSQL 16 at `127.0.0.1:55432` (`cmapi_r2_759`, and
`cmapi_r2_759_head` for the runs on unmodified head), with `venv-merged`. No cluster was used: the cluster is `FakeKube` and
`Mock`. The patch is [`r2-outputs/final.diff`](r2-outputs/final.diff), against head `7a4d0559`.

**Verdict.** Head blocks every write outside the request namespace that I could construct, on both worker paths, on PostgreSQL.
Codex's Medium is confirmed on PostgreSQL. Codex's two Lows are confirmed as stated, and one of them cannot be reached through the
renderer. I accept all three of Codex's code changes unchanged and cut nothing from the code. I moved its tests into the issue's test
file, added a PostgreSQL regression for the Medium on both paths, and added the hunt cases as tests. I found no further route.

## 1. Codex's findings

| Finding | Verdict | Evidence on PostgreSQL (head, then with the fix) |
|---|---|---|
| **Medium: an empty `metadata.name` passes the preflight** | **Confirmed.** | A kept LimitRange with `name: ""` and `generateName: team-limits-`, then a tier change. On head both paths wrote five objects before it, then wrote `LimitRange/payments-dev/` itself, and both ended `synced`. With the fix, both wrote nothing. The PR path ended `failed` with no `apply_started`, and the merged path ended `sync_failed`. Both carried the note "nothing applied: LimitRange name '' is not one URL path segment". [Head](r2-outputs/logs/explore-head.log), [fixed](r2-outputs/logs/explore-codex-patch.log) |
| **Low: a falsy non-string namespace is replaced silently** | **Confirmed.** It is new in #759, introduced by `meta.get("namespace") or namespace`. | Head wrote `namespace: false` and `namespace: 0` into payments-dev on both paths, with the body rewritten, and ended `synced`. With the fix both values are refused before any write: `failed` on the PR path, `sync_failed` on the merged path. The destination was always local, so this is not a security defect. The new rule matches the API server's `checkName`, where only `len(objNamespace) > 0` is compared. |
| **Low: non-object `metadata` raises `AttributeError`** | **Confirmed at the unit level. Not reachable through the pipeline.** | Through the API, a kept LimitRange with `metadata: [..]` never reaches the deliverer. The renderer's `_name` raises first, and the PATCH answers **500**. That 500 predates #759 and is a separate Low. Codex's two lines give `scoped_documents` a typed refusal at the write boundary. I kept them as narrow defense in depth. |

**Codex's patch, line by line.** All three `sync.py` changes do what they claim and nothing else:

- The `""` added to `_outside` also covers prune. Prune cannot reach it, though: `plan_read._docs` skips an object whose name is falsy, so `removed_objects` never yields `""`. I measured this on PostgreSQL.
- The `isinstance(meta, dict)` check changes only the message for a missing `metadata`. That case was refused before as well, because the name is `None`.
- The namespace default is now exactly missing, null or `""`.

The guarantee holds after the patch: no write happens before every document is checked, and no write goes outside the request namespace. Codex's citation relocation (184→187) was right for its patch. My extra docstring line moves the line to **188**. I relocated it with `scripts/doc-citations.py --relocate` and the check then reported `--check`: **0 problems**.

**What I changed in Codex's patch:**

- **The tests.** I moved them from a new `test_apply_preflight_759.py` into the issue's file, `test_apply_write_scope_756.py`, as cases of the existing parametrized refusal test and as one parametrized unset-namespace test. The cases are the same.
- **Two WHY comments.**
  - The `_outside` docstring now says why `""` is refused: the API server trims the trailing `/`.
  - The namespace line says what counts as unset (`checkName`).
- **No code removed.** Nothing in Codex's code over-builds.

## 2. What Codex missed

- **No PostgreSQL regression for the Medium.** I added `test_a_kept_object_with_an_empty_name_refuses_the_apply_before_the_first_write[pr|merged]`. It fails on head on both paths and passes with the fix.
- **The wire consequence of an empty name is worse for a DELETE than for a PATCH.** In `k8s.io/apiserver` `pkg/endpoints/request/requestinfo.go` (release-1.31, fetched 2026-11-30), `splitPath` does `path = strings.Trim(path, "/")`. The same file has the comment "if there's no name on the request and we thought it was a delete before, then the actual verb is deletecollection". So `DELETE .../resourcequotas/` is a **deletecollection**. I then tested whether prune can reach it. **I retract that hypothesis: it cannot.** `plan_read._docs` drops objects with no name. I measured `removed_objects` returning `[]` and zero delete calls on both paths. The CRC and chart deliverer ClusterRoles also hold no `deletecollection` verb. Codex's `""` in the shared `_outside` closes it anyway.
- **The hunt cases were only in Codex's private checks.** They were in `r1-outputs/test_review_scope.py`, not in the PR. They are now in the PR's test file (see section 3).

## 3. The route hunt: no remaining route outside the namespace

Each case is a test in `test_apply_write_scope_756.py`. On head, each refuses before any `client.apply`, except the empty-name, falsy-namespace and metadata-list cases (the findings above).

| Route | Result | Why |
|---|---|---|
| Lookalike namespace: case, trailing space, U+2010 hyphen, zero-width space | Refused, on PostgreSQL through both paths (8 runs) and in unit tests | `ns != namespace` is an exact string comparison, and the body is then overwritten with the request namespace |
| `List` with nested items from another namespace | Refused: "cmapi has no API path for List" | `kube_yaml.load_all` does not expand items, and `List` is not in `RESOURCES` |
| ClusterRole, ClusterRoleBinding, CRD, PriorityClass | Refused: no API path | Not in `RESOURCES`. Node is in `RESOURCES` and cluster-scoped, and is refused as "not a namespaced kind" (existing test) |
| Namespace object with a different name | Refused (existing test) | An exact `meta.get("name") == namespace` |
| `generateName` with no name | Refused: "name None is not one URL path segment" | — |
| `generateName` with `name: ""` | Refused after the fix | The Medium |

**Reachability.** The renderer keeps only kinds in `OBJECT_FILE_STEM` (ResourceQuota and LimitRange; `manifests.py:239`, 250–251), so a hand-written document reaching apply is always one of those two kinds. The other routes are reachable only by calling `apply_folder` directly. They are guarded either way.

## 4. Runs (all with the final patch unless noted)

| Run | Result |
|---|---|
| The PR's 756 file on head, PostgreSQL: the four DB scenarios Codex could not run, plus the nine others | **13 passed** |
| Exploration on head, PostgreSQL (empty name ×2, lookalike ×8, falsy namespace ×4, metadata list, empty-name prune ×2) | Empty name: **2 failed**, with writes as described above. The others ran and printed the behavior shown. [log](r2-outputs/logs/explore-head.log) |
| The same exploration with Codex's patch | **17 passed**. Empty name and falsy namespace refused before any write. [log](r2-outputs/logs/explore-codex-patch.log) |
| The final 756 file on **unmodified head source**, PostgreSQL | **8 failed, 25 passed**. The 8 are exactly the new regressions: empty name on PostgreSQL ×2 and in a unit test ×1, falsy namespace ×4, metadata list ×1. Every hunt case passes on head. [log](r2-outputs/logs/head-new-tests-before-fix.log) |
| `final.diff` applied with `patch -p1 -F0` to a **fresh export** of head | Applied, 4 files, no fuzz |
| On the fresh export: the touched file and the apply, delivery, deliverer-grants and gitops files (10 files), PostgreSQL | **127 passed**, 0 failed, in 12 min 42 s. Of these, 33 are in the 756 file. [log](r2-outputs/logs/fresh-service-10-files.log) |
| `tests/core`, `venv-ref`, fresh export | **1002 passed, 117 skipped** [log](r2-outputs/logs/fresh-core.log) |
| `scripts/doc-citations.py --check` (in a throwaway `git init` copy, because it needs `git ls-files`) | 0 problems after `--relocate` (1 citation moved, 187→188) |

The whole service suite was not run, as the brief said.

## 5. For the coordinator

- **Records.** `docs/reviews/2026-11-30-issue-756/README.md` still says "13 tests". The file now has the 13 plus the PostgreSQL empty-name pair, three unset-namespace cases and 17 new refusal cases. The coordinator owns that record and should update the count from the run above.
- **Separate Low, predates #759, to file.**
  - **What fails:** a kept ResourceQuota or LimitRange in Git whose `metadata` is not a mapping makes every change of that namespace answer **500**. The trace shows `AttributeError` in `render/manifests.py` `_name`.
  - **Scope:** it is not in #759's lines.
  - **Proof:** `test_metadata_list_pg` in `r2-work/tests/test_r2_759_explore.py`.
- **Observed and not changed:** apply still precedes the prune check on both paths. A refused prune therefore leaves the applies in place. This predates #759 and is the #754 ruling.
- **Permissions:** no command was refused.
