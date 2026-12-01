# Reviewer 2 (Opus 5.5, high) · cmapi PR #760 (closes #757)

I did not write any of #760. Clusters: none. Database: PostgreSQL 16 at `127.0.0.1:55432`, database `cmapi_r2_760`. No
repository, GitHub or cluster change, and no command was refused by the permission system. Trees are in `r2-work/`
(`head`, `codex` = head plus reviewer 1's patch, `final` = head plus mine, `fresh` = a new copy of `head/` with
`final.diff` applied), logs in `r2-work/logs/`.

**Verdict: changes requested, narrowly.** F1 to F6 hold on PostgreSQL. M1 and M2 are real, and both need a site's own
configuration. M3 is refuted by the shipped rule for protection (#366). From Codex's 28 KB patch I keep one line of
substance (M2). I replace its M1 fix with a check at load. I cut its M3 and F6 changes, and I move its read-scope change
to the Backlog. Codex missed one defect that #760 introduced: the hub example of `adoption.yaml` now stops the start.

[The patch](r2-outputs/final.diff) applies to head `cebe4cda` with `patch -p1 -F0`. [The Backlog patch](r2-outputs/backlog-scope.diff) applies on top of it.

## The 27 integration tests Codex could not run

On head, `test_adoption_review_1130.py`, `test_delivery_review_1130.py`, `test_self_service_adoption_739.py` and
`test_apply_prune_scope_754.py` gave **39 passed** (`logs/head-4files.log`). These are Codex's 12 plus its 27 blocked tests.
On Codex's tree the same four files plus its `test_review_760.py` gave **58 passed** (`logs/codex-5files.log`). Codex's
19 tests on head gave 6 failed and 13 passed, as Codex reported (`logs/head-codextests.log`).

## Verdict per finding

| Finding | Verdict | Evidence | What lands |
|---|---|---|---|
| **M1:** a skip prefix covers a restricted key | **Confirmed, Low.** It needs a site's `skip.keyPrefixes` to cover a `system` or `operatorOnly` key; no shipped, CRC or kind file does. The key then misses `held_owned_keys` and D4's `system-key-replaced`, and the read after the sync does not compare it (`plan_read` hides skip prefixes) | Codex's test fails on head. Mine fails on head: `DID NOT RAISE ConfigError`, for `do-not-delete`, `cmapi.net/env` and `cmapi.net/` | **The cause is fixed instead:** `load_instance` refuses a skip prefix that covers such a key. It is the known Backlog item B3 of #751, closed for these keys |
| **M2:** an operator-only key under a reserved prefix | **Confirmed, Low** (a site's file only). `classify` returns `reserved` before `operatorOnly`, as #481 orders it for writes, so `held_owned_keys` skipped the key. `protected.labels` may still name it | `test_an_operator_key_under_a_reserved_prefix_is_judged_too`, red on head (`[] == ['operator-only-key-held']`), with a real `metadata-keys.yaml` | Codex's change, taken: membership of `keys.system` and `keys.operator_only`, not `classify`. It is also simpler |
| **M3:** an operator supplies a protection key | **Refuted.** The shipped rule says a first protection by an operator adds no approver. This is a decided design, not a gap (ruling below) | Probe on head: operator adopts with `cmapi.net/protected` → `[approver-platform, 1]`, the base. The change after it that adds the same label → `[]`, `sensitiveKeyChanged: False` in dev | Nothing. A control test pins the ruling |
| Confirmation-read scope (Codex's second Medium) | **Pre-existing, Low → Backlog.** A foreign Namespace name, an unquoted GET and a removal of a cluster-scoped kind all predate #760, as Codex says. The one new part is F4's cluster-wide read of a planned cluster-scoped kind. It reads the object where it lives, and base skipped it unread; I found no false `synced` from it | Read: `plan_read.py`, `watch_sync._live`, `clients/kube.py` | [Backlog patch](r2-outputs/backlog-scope.diff): Codex's hunks, unchanged apart from moving its quote test to a service file, since the core venv has no `structlog`. 5 core tests fail without it and pass with it |
| F6 narrowing (Codex's Low) | **Refuted.** `KubeError` from the same apply branch was already a wait on base (`except (_NotYet, ClusterUnreachable, KubeError, GitUnavailable)`). Treating `BadResponse` the same keeps one rule for "the cluster answered badly". Narrowing it would make a 200 with HTML fail in five attempts, where a 500 waits | Read: `watch_sync.py` 150 to 200, base and head | Cut; head stays |
| F1 to F6 | **Hold.** F1 (shipped keys), F2, F3, F4, F5 and F6 pass their tests on PostgreSQL. Run 46's plain adoption keeps one approval | Runs below | — |

### M3: the ruling

**D10** (the adoption design): "Default rules in the shipped `approval-rules.yaml`: one approver of `approver-platform` in each
environment, and one more when the plan has findings that a person should judge (`actionableFindingCount`, #746)."
**D20:** "an operator-only key needs `namespaces:protect`, as on any change".

**My decision: an operator-only key that the request supplies does not add the extra approver. Head stays as it is.**

1. The extra approver in D10 is for findings, and a finding in D6 and #746 is a difference between what the namespace
   already holds and the instance's rules. A supplied key is not that. D20 names the control for it, the permission
   `namespaces:protect`, and the plan enforces it: a requester gets 403. The tests of #739 and my control prove both.
2. The rule for protection is already decided, and it says no extra approver. docs/18, `sensitiveKeys`: "The shipped files
   list `cmapi.net/protected` and `do-not-delete`: protecting a namespace needs no extra approval, and removing the
   protection adds one approver-platform approval (#366)". The code agrees: `MetadataKeys.change_facts`, "the first value of
   a create … and the first protection of an operator-only key (#366) do not" count. I measured it on head. An operator's
   change that adds `cmapi.net/protected` to the adopted namespace in dev needs `[]` approvals, with
   `sensitiveKeyChanged: False`.
3. So Codex's two approvals would close no path. An operator can adopt plainly (one approval) and then protect in a change
   (no approval). The rule would only make the one-step path dearer than the two-step one, against the owner's "adopting a
   namespace is very easy".
4. A held key and a supplied key differ for a reason. For a held key, nothing shows that anyone with `namespaces:protect`
   set it, so a second person stands in for that missing proof. A supplied key carries the proof, checked by the request.

**For the owner (an observation, not changed):** an *operator* who adopts a namespace that already holds `do-not-delete`
gets two approvals (F1). Had the operator supplied the label instead, the adoption would need one. By point 4 the two
approvals are defensible, because nobody can tell who wrote the held label. Under #366 an operator could argue for one.
Fable designed F1 this way and the coordinator accepted it, so I leave it.

## What I cut from reviewer 1's patch, and why

| Codex hunk | Decision | Why |
|---|---|---|
| `held_owned_keys(..., live_namespace)`: held values from the live Namespace, and a second `system-key-replaced` path for skipped stamps | **Replaced** by the load check (8 lines in `config.py`) | It works, but it treats the symptom: a second copy of D4's replacement logic, and a protection or stamp key that stays on the cluster and out of Git. The read after the sync then never compares that key (`plan_read` hides skip prefixes). Refusing the configuration keeps every such key in Git, so the existing finding, the replacement count and the read all see it. This is the owner's rule: simpler, with no guarantee lost |
| `key in keys.system` / `key in keys.operator_only` | **Kept** | M2 |
| `pipeline.py`: `operator-only-key-added` | **Cut** | M3 refuted |
| `kube_resources.py`, the GET quote, `read()` identity checks, `sync.py`, `test_plan_scope_760.py` | **Backlog** (with its fix) | Pre-existing, outside #760's purpose, and no false `synced` that #760 introduced |
| `watch_sync.py`: `BadResponse` only around the Application read | **Cut** | Refuted (above) |
| `tests/service/test_review_760.py` (211 lines, Mock and `SimpleNamespace` doubles) | **Cut** | It needed no database. The cases that stand are rewritten in the suite's own style (the `world` app, a real configuration folder, PostgreSQL). The other cases test cut code or repeat Fable's tests. #750's review cut a Mock-based test file for the same reason |

## What Codex missed, each with its fix and test (all in `final.diff`)

1. **The hub example now stops the start (Low, introduced by #760).** `examples/hub/cmapi-adoption-configmap.yaml` holds
   the old `skip` keys `serviceAccounts`, `roleBindings` and `annotationPrefixes`. examples/README calls it "Verbatim" from
   docs/02, and docs/02 itself holds `skip.keyPrefixes`. Base parsed the file and silently ignored the three keys
   (measured). #760's unknown-key check now refuses it: `ValueError: skip: unknown key 'serviceAccounts' …` (measured on
   head). A site that copies the example cannot start.
   **Fix:** the example's `skip` block is now docs/02's. **Test:**
   `test_the_shipped_skip_prefixes_and_the_hub_example_still_load` is red on head and green with the fix. It also checks
   that the default prefixes pass the new load check.
2. **Assertions that only silence an unused import (Low, in #760's tests).** These are `assert auth and OPAL`
   (`test_adoption_review_1130.py`) and `assert isinstance(Cluster(), Cluster)` (`test_read_plan_review_1130.py`). Both
   assert nothing about cmapi. **Fix:** removed. The import is dropped where unused, and `auth` and `OPAL` are now used by
   the M3 control.

**Retracted:** I first suspected that Codex's M1 fix covered only the Namespace. `snapshot()` applies skip prefixes to the
Namespace alone (`adoption.py:406-409`). I ran a ResourceQuota with a skipped `cmapi.net/beyond-tier` on Codex's tree, and
it was still found (`system-key-held`). Codex's fix is complete. I replace it only because it is the larger and less direct
fix.

## The changes in `final.diff` (6 files)

| File | Change |
|---|---|
| `cmapi/src/cmapi/core/config.py` | `load_instance` refuses a `skip.keyPrefixes` entry that covers a `system` or `operatorOnly` key, naming the prefix and the keys. It uses the same `startswith` test as `skipped_keys` |
| `cmapi/src/cmapi/core/adoption.py` | `held_owned_keys` reads membership of the two lists (M2), and its docstring says why |
| `cmapi/tests/service/test_adoption_review_1130.py` | 6 new test cases: the load refusal (3 prefixes), the hub example and the defaults, the reserved-prefix operator key on a real `metadata-keys.yaml`, and the M3 control as operator (base approval) and as requester (403). The filler assertion is gone |
| `cmapi/tests/core/test_read_plan_review_1130.py` | The filler assertion and the unused import are gone |
| `docs/18-configuration.md` | The `skip.keyPrefixes` row says the start stops for such a prefix |
| `examples/hub/cmapi-adoption-configmap.yaml` | The `skip` block is docs/02's |

## Backlog

- **B-760-1 (Low, pre-existing):** the confirmation read's scope. It accepts a planned Namespace with another name, has no
  one-segment name check, reads a cluster-scoped kind through a namespaced folder, and sends an unquoted GET name. The fix
  and tests are in `r2-outputs/backlog-scope.diff`, which is Codex's code on top of `final.diff`.
- **B3 (#751) remainder:** a `liveOnlyKeys` glob that covers a declared key is still not refused (Fable's note).
  `final.diff` closes B3 for skip prefixes over system and operator-only keys.

## Runs

| Run | Tree | Interpreter | Result | Log |
|---|---|---|---|---|
| 4 integration files Codex could not run | head | service venv | **39 passed** | `head-4files.log` |
| Same 4 plus Codex's `test_review_760.py` | head + Codex | service venv | **58 passed** | `codex-5files.log` |
| Codex's 19 tests | head | service venv | 6 failed, 13 passed (as reported) | `head-codextests.log` |
| My `test_adoption_review_1130.py` | head source | service venv | **5 failed** (3 load refusals, the hub example, M2), 9 passed | `head-newtests.log` |
| The same file | final | service venv | **14 passed** | `final-adoption1130.log` |
| Mutant: the load check ignores `operatorOnly` | final | service venv | `[do-not-delete]` **failed**: killed | `mut1.log` |
| Mutant: `classify` instead of membership (= head) | head | service venv | M2 test failed: killed | `head-newtests.log` |
| Backlog tests without and with the Backlog patch | final, backlog | core and service venvs | core: 5 failed / 32 passed (4 files); quote test: 1 failed / 1 passed | `quote-without.log`, `quote-with.log` |
| `final.diff` on a fresh copy of `head/`, `patch -p1 -F0` | fresh | — | 6 files, no fuzz; each matches the tested tree byte for byte (`cmp`) | inline |
| 20 service files: touched files, adoption (26, 733, 746, 739, 1130), apply (754 ×2, 255), gitops (751), watch_sync (402, delivery 1130), and the files that load configuration | fresh | service venv | **403 passed**, 0 failed | `fresh-service.log` |
| `tests/core` | fresh | core venv (`venv-ref`) | **1006 passed**, 117 skipped, 0 failed | `fresh-core.log` |

The whole service suite was not run (the owner's rule); CI gates it.
