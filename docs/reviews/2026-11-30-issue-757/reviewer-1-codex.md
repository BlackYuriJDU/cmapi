# Reviewer 1 · cmapi PR #760

**PostgreSQL was unreachable.** The sandbox denied the connection to `127.0.0.1:55432/cmapi_r1_760` with `Operation not permitted`. The approval results below come from the production planner, role checks and shipped approval rules with in-memory Git and Kubernetes fixtures. The clock tests use the production job handlers with repository doubles. The HTTP-to-database lifecycle remains for reviewer 2 on PostgreSQL.

**Request changes.** Under the shipped configuration, head fixes the original held-key approval gap for both requesters and operators. Two site configurations still let a namespace carry restricted metadata with one approval. I also found a pre-existing difference between carrying a protection label and supplying that same label at adoption. The attached patch covers all three and preserves the one-approval plain adoption. [Patch against head](r1-outputs/fix.diff)

## Approval findings

| Severity and origin | Evidence on stock head | Correction |
|---|---|---|
| Medium · F1 incomplete when a skip prefix covers a restricted key | With a site skip prefix matching `do-not-delete`, the plan leaves the controller/client-owned label on the live namespace. F1 inspects the cleaned snapshot, where the key has disappeared. The plan requires one approval. A skip prefix covering a D4 stamp also hides the old value from replacement accounting. | Inspect original Namespace metadata for held values, look at the snapshot to say whether Git carries each key, and count a differing stamp once. A skipped, equal stamp still needs only one approval. |
| Medium · F1 incomplete for overlapping declarations | A key listed in `operatorOnly` under a reserved prefix classifies as `reserved` for writes. Head uses that single classification for adoption and omits the held-key finding. The planner test with a site declaration returns one approval. | Check membership in the privileged declarations for findings. Keep the existing stricter write precedence. |
| Medium · predates #760, supplied metadata under #739 | For the same plain namespace an operator can supply `cmapi.net/protected: "true"` or `do-not-delete: "true"`. The shipped rule gives one slot if supplied, two if already held. The operator has permission to set it. The missing control is the second approval. Both base and head fail the supplied-key test. | Emit a counted `operator-only-key-added` after the existing permission check. Ordinary required metadata can still be supplied with one approval. |

**F1 under the shipped policy.** The three standalone `metadata-keys.yaml` files and CRC's embedded policy list twelve system keys and two operator-only keys. I tested each on the Namespace, as requester and operator. The test chooses the opposite stanza for D4-owned spellings so each key is genuinely held. Each produced its own finding and two platform approvals on head. A ResourceQuota and a LimitRange carrying `cmapi.net/beyond-tier` also each required two. A differing D4 stamp follows the separate `system-key-replaced` path. The `cmapi.net/` prefix alone does not denote ownership: it also contains settable keys such as `cmapi.net/team` and the adoption selector. Operator-only protection is a Namespace policy. [Metadata declarations](head/deploy/helm/cmapi/config/metadata-keys.yaml) · [Authorization](head/docs/14-authorization.md) · [D3, D3a, D4, D5, D7, D10 and D20](head/docs/reviews/2026-11-14-issue-26-adoption/README.md)

**Write permissions and self-service.** On base, head and the patch, the requester received 403 for each supplied operator-only key and 422 for each system key. The later update planner also refused explicit sets and null removals of both classes. These checks cover labels and annotations. A plain run-46 adoption with ordinary metadata supplied needed exactly one platform approval for either role. The operator could adopt existing restricted metadata under the same two-approval rule as the requester on head. Authority to carry an existing key through approval and authority to set a key directly are distinct decisions. [Adoption and update planners](head/cmapi/src/cmapi/core/pipeline.py) · [Policy thresholds](head/deploy/helm/cmapi/config/approval-rules.yaml)

## Delivery and configuration

| Claim | Verdict and evidence |
|---|---|
| F2 · Flux and Argo CD | Confirmed for configuration and planning. An omitted list and an explicit empty list both left the `kubectl-label` key out and kept one approval. With `kubectl*` configured, the key stayed in Git and the plan required two approvals. A misspelt `takenOverManager` failed `load_instance` with `ConfigError` on head and loaded on base. Flux requires the site setting. No live controller was run. |
| F3 · apply retry clock | Confirmed. With a 100-second timeout, start/retry ages of 300/5 and 5/300 seconds each waited. Ages of 110/120 stopped. The route creates an aware timestamp; requeue changes `run_after` and preserves both the payload and creation time. Resetting the attempt counter cannot renew the deadline. |
| F4 · every planned object | Head reads a named, in-scope object outside the five rendered kinds. Missing, unreadable and terminating objects differ. For another readable kind, confirmation establishes presence only. A `.yaml` mapping without a kind or name is outside the folder's object iterator. |
| F5 · namespace and #755 | Confirmed for an explicit foreign `metadata.namespace`, both planned and removed. Head reports a difference before lookup. A foreign removal never becomes an operator prune wait. Both paths use `removed_objects` for file renames, deduplication, multi-document removals and Namespace exclusion. Other #755 identity guards were missing from confirmation, as described below. |
| F6 · Argo CD wait | Confirmed within the requested mode. An unreadable Application response before the deadline resets attempts and schedules a poll. After the deadline it terminates the job and times out a merged request. Base raises on both reads. Head also catches the same exception from the apply deliverer. |

**Medium · F4/F5 confirmation scope.** The new catch-all read can consult a registered cluster-scoped kind through a namespaced folder. The client drops the namespace for that collection. For a removal this can also produce a prune wait for an object #755 expressly refuses to delete. The existing read accepted a foreign Namespace by its name and lacked #755's one-segment name check. Object GETs also lacked the quoting already used for DELETE. The patch shares the resource scope table and name predicate, checks identity before calling the getter for planned and removed objects, and quotes GET names. Regression tests require a non-removal difference and zero lookups for an invalid reference. Legal, readable namespaced kinds outside the renderer remain eligible for a presence check. Base already skipped planned non-rendered kinds. The explicit cluster-wide lookup for those kinds is new on head; the Namespace, removal and URL issues predate it. [Read loop](head/cmapi/src/cmapi/core/plan_read.py) · [Prune preflight](head/cmapi/src/cmapi/core/sync.py) · [Kubernetes paths](head/cmapi/src/cmapi/core/clients/kube.py)

**Low · F6 changes another mode.** The exception handler on head wraps the post-merge apply path as well as the Argo Application read. A malformed reply from the apply deliverer therefore changes from a bounded worker error to a poll that resets attempts and can repeat the apply until the sync deadline. A handler test distinguishes this change from base. The patch converts `BadResponse` to a wait at the Application read itself. GitOps retains its existing handling. I found no new infinite poll under the normal persisted timestamps. [Worker branches](head/cmapi/src/cmapi/jobs/watch_sync.py) · [Apply clock](head/cmapi/src/cmapi/jobs/apply.py) · [Retry route](head/cmapi/src/cmapi/routers/requests.py)

**Previously tracked scope.** F5 is a confirmation check after delivery. The separate write preflight for apply is #755 backlog B8, and identifying a resource by API group as well as kind is B9. Kind-only lookup still cannot establish identity for a hand-written resource that reuses a registered kind in another API group. A kind absent from the production resource table yields an unreadable difference; #755's prune can fail lookup for such a kind. The earlier B3 configuration issue also concerns comparisons that ignore configured prefixes. This patch fixes the adoption approval consequence of overlapping keys. F7 was dropped. [#755 review decisions](head/docs/reviews/2026-11-30-issue-754/README.md) · [#751 backlog](head/docs/reviews/2026-11-27-issue-751/README.md)

## Test evidence

The PR tests were copied onto a base export. Reviewer tests ran against separate base, stock-head and patched-head copies. Each mutation below was made independently to stock head. There was no cluster, repository or GitHub change. The review export had no TokenSave index, so source inspection used the exported files and supplied diff.

| Selected suite | Base + matching tests | Stock head | Patched head |
|---|---:|---:|---:|
| Reviewer planner, metadata, config, clock and client tests (service venv, database-free) | 5 passed, 14 failed | 13 passed, 6 failed | 19 passed |
| Reviewer scope tests, PR's read-plan tests, #755 removed-object tests (core venv) | 7 passed, 8 failed | 10 passed, 5 failed | 15 passed |

| Independent stock-head mutant | Test that detected the change | Result |
|---|---|---:|
| F1 · report an operator-only key as a system key | Every held declaration, requester and operator | 2 failed |
| F2 · substitute exact manager equality for glob matching | Default and configured manager planning | 1 failed |
| F3 · use the retry timestamp unconditionally | Later apply-start case | 1 failed, 2 controls passed |
| F4 · refuse all other kinds even when present | Readable non-rendered kind | 1 failed |
| F5 · compare a cluster-scoped Namespace's empty namespace to the request | Valid rendered-folder control | 1 failed |
| F6 · remove `BadResponse` from the wait handler | Application response before and after deadline | 2 failed |

The service integration selection was `test_adoption_review_1130.py`, `test_delivery_review_1130.py`, `test_self_service_adoption_739.py` and `test_apply_prune_scope_754.py`. Base had 11 passes, one expected configuration-test failure and 27 database setup errors. Head had 12 passes and the same 27 setup errors. A clean patched copy with the 19 reviewer service tests added had 31 passes and the same 27 setup errors. No database setup error was counted as a detected regression.

**Reproduction.** From a fresh head export, apply `patch -p1 -F0 < ../r1-outputs/fix.diff`. From its `cmapi/` directory, use the brief's service interpreter and `PYTHONPATH=src:tests/service` for `pytest tests/service/test_review_760.py -q -p no:cacheprovider`. Use the core interpreter and `PYTHONPATH=src` for `pytest tests/core -q -p no:cacheprovider`. A writable `GOCACHE` was needed for the Go YAML reader. The first base and head runs failed five unrelated YAML checks against the sandbox's read-only default cache. They passed after redirecting the cache. The nine-file patch applied with zero fuzz to a fresh head copy, and a recursive comparison matched the patched source and tests.

Full core reruns with the writable Go cache finished on all three trees. Base plus the four PR read-plan tests had **1,001 passed, 119 skipped, 3 failed**. All three failures were the intended F4/F5 cases. Stock head had **1,004 passed, 119 skipped**. The fresh head copy with the patch had **1,009 passed, 119 skipped**.

## Five-line summary

1. Request changes. Shipped F1 works for held keys, but two site configurations still missed restricted metadata.
2. The patch also closes the older operator-supplied protection gap. A plain adoption keeps one approval, and a restricted one requires two.
3. F2 and F3 passed. The patch aligns F4/F5 reads with prune scope and limits F6's new wait to the Argo CD Application read.
4. All six mutants were detected. The clean patched export passed 1,009 core tests and 19 database-free reviewer service tests.
5. PostgreSQL setup was blocked for 27 integration tests. Reviewer 2 still needs to verify the database-backed lifecycle.
