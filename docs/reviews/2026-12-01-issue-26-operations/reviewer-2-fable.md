# PR #774 at `703da75d`: reviewer 2 (Fable) on reviewer 1's patch

Reviewer 2 did not write the step. `final.diff` is one unified diff against `head/`: reviewer 1's patch with finding 6 taken
out, four small amendments, one more fix, the tests that go with them, and the documents that the patch left behind. It
applies to a fresh copy of `head/` with `patch -p1 -F0` and the result was tested (the last section).

## What was measured, on PostgreSQL 16 at `127.0.0.1:55432`, fakes, no cluster

| File | PR head (`head/` plus the new test files only) | `head/` plus `final.diff` |
|---|---|---|
| `tests/service/test_operations_26.py` | 1 failed, 20 passed: `test_cancel_during_step_suppresses_its_successor`, `'Succeeded' == 'Stopped'` | 21 passed |
| `tests/service/test_operations_review_774.py` (reviewer 1's 13 tests) | 11 failed, 2 passed | see the next row |
| `tests/service/test_operations_review_774.py` (final: 12 of reviewer 1's, 8 of reviewer 2's) | 15 failed, 5 passed | 20 passed |
| `tests/service/test_api_standard.py` | 3 failed, 174 passed (S1, the verb `Start`) | 177 passed |
| `tests/service/test_usage_verdicts_310.py` | 1 failed, 11 passed (`test_a_database_at_0009_is_behind_this_code`) | 12 passed |
| `tests/service/test_review_c_authz.py` (the authz walk) | 13 passed | 13 passed |
| `tests/service/test_models_match_migrations.py` | not run | 15 passed |
| `tests/service/test_review_h_tools_migrate.py` | not run | 24 passed |
| `tests/service/test_pr40_convergence.py` | not run | 9 passed |
| `tests/service/test_api_docs.py` | not run | 26 passed |
| `tests/service/test_api_contract.py` (the committed contract) | not run | 7 passed |
| `tests/service/test_api_samples.py` | not run | 3 passed |
| `tests/core/test_approvals.py` (reference venv) | not run | 36 passed |
| `tests/core/test_identity_metadata.py` (reference venv) | not run | 21 passed |
| `scripts/doc-citations.py --check` | 0 problems | 0 problems (14 problems on reviewer 1's patch alone) |

What reviewer 1 could not run, now run on PostgreSQL:

- `test_0013_roundtrip_and_its_constraints` (up, down, up, and the constraints): passed on the PR head and on the final tree.
- `test_a_worker_that_dies_mid_step_leaves_the_step_to_the_next_worker_and_one_request_is_opened`: passed on both.
- `test_cancel_during_step_suppresses_its_successor` (two sessions): failed on the PR head (`Succeeded`), passed on the
  final tree (`Stopped`, one step row).
- Reviewer 1's first run of the patched tree as delivered (`codex-fix.diff` alone): `test_operations_26.py` 21 passed.

Not tested: nothing ran on kind or CRC. No run had two worker pods. Gitea's paging was read in its source, and tested
against a stub of the provider's HTTP call, not against a Gitea.

## Rulings on reviewer 1's 13 findings

| # | Ruling | Severity (reviewer 1, then reviewer 2) | The guarantee the kept change protects |
|---|---|---|---|
| 1 | Accept | High, High | A request opened for the starter passes the starter's identity rules (`resolve_requester`: `employee_id`, on-behalf-of) as the starter's own request does |
| 2 | Accept, amended (documented in the code and in D3; tests on the rules alone added) | High, High | An operation never gets an approval outcome that the starter's own request would not get; a rule about the sender can add approvers, never remove one |
| 3 | Accept | High, Medium | A replay is a read: it passes the stored scope's check, as `GET /operations/{id}` does (D9) |
| 4 | Accept, amended (the refusal names the cluster and the environments; comment) | High, Medium | A run acts, and its report is read, only in the environments recorded at its start (D9) |
| 5 | Accept, amended (comment) | High, Medium | D6: after a cancel no new step starts and the run ends Stopped |
| 6 | **Reject** | High, not a defect | None: D2 decides that a Waiting row holds no slot, and the fix adds the load the cap exists to limit |
| 7 | Accept; a PostgreSQL test added | Medium, Medium | Two starts with one key start one run and both answer with it (D13); no 500 |
| 8 | Accept, amended (comment corrected) | Medium, Medium | A step's Idempotency-Key always fits `change_requests.idempotency_key` (100), so a long cluster and namespace name cannot fail the step |
| 9 | Accept | High, Medium | reconcile and `git_reconcile` read every page of branches and open pull requests before they report that none lacks its request |
| 10 | Accept | Medium, Low | The report lists the steps in the template's order, whatever the clocks say |
| 11 | Accept | Medium, Low | A caller without `operations:run` gets 403 on the start, with or without the header, as on every other write |
| 12 | Accept | Low, Low | The API standard's S1 passes; its comment sanctions the new verb |
| 13 | Accept | Low, Low | The readiness test follows `REQUIRED_REVISION` |

### 1. The starter's identity checks: accept

`head/cmapi/src/cmapi/core/pipeline.py:296` was `requester = requester or self.requester_for(who, body.get("onBehalfOf"))`,
and the step passed its own `Requester` (`head/cmapi/src/cmapi/ops/__init__.py:130-132`), so `resolve_requester`
(`core/identity/checks.py:70-95`) never saw the starter. Reviewer 1's change plans as the starter
(`plan_namespace(sc.starter, ..., submitted_by=sc.actor)`), so the permission, `requester_for` and the role policy all read
the starter, and only then is the workflow client attached as the sender. The row that `submit` writes is unchanged:
`requester_kind` `service`, `requester_client` `svc-cmapi-workflows`, `requester_sub` the starter's (D3), which
`test_tiers_rerender_reports_progress_and_honours_the_approval_rules` still asserts.

Measured: `test_delegated_plan_preserves_starter_checks[None-identity-incomplete]`: `DID NOT RAISE` on the PR head, passes
on the final tree. The change is two lines and replaces a parameter (`requester`) by a simpler one (`submitted_by`).

### 2. Delegated auto-approval: accept reviewer 1's rule; it is the simplest rule that is correct

The question put: is "decide for the starter and for the workflow client, and require the larger quorum" the simplest
correct rule under D3?

The facts it rests on:

- RFC 8693, section 1.1 (<https://www.rfc-editor.org/rfc/rfc8693.txt>, lines 203-207, fetched 2026-12-01): "With delegation
  semantics, principal A still has its own identity separate from B, and it is explicitly understood that while B may have
  delegated some of its rights to A, any actions taken are being taken by A representing B." A, the workflow client, keeps
  its identity, and has B's rights, the starter's, and no more.
- docs/02 (`head/docs/02-technical-design-v2.md:506`): "Every request records automated, and approval rules get the facts
  automated and requesterClient, so agent requests can be routed differently". So a rule may read the sender.
- `core/expression.py:26-36`: a threshold's `when:` may read `automated`, `requesterClient` and `reason`, with `not`, `==` and
  `!=`. `core/approvals.py` `_matches`: a policy may name `requester.clients` and `match.reason`.

Two simpler rules were considered and each loses a guarantee:

1. **Decide once, with the starter's facts.** Three lines. It gives exactly the starter's outcome. But the request is then
   decided as if no automation sent it: a threshold `when: automated` or `when: requesterClient == "svc-cmapi-workflows"`,
   which an instance writes to put a person in front of bulk changes, no longer adds its approver, and the stored facts
   would say `automated: false` beside a requester record that says `automated: true`.
2. **Decide once, with the sender's facts** (the PR head). A policy that names `svc-cmapi-workflows` approves what the
   starter's own request needs a person for. Measured on the PR head:
   `Requirement(rule='dev-change', slots=(), ..., auto='auto:client-policy')`.

A threshold can be true for one identity and false for the other in either direction (`automated == False` is as valid a
line as `automated`), so no single evaluation is a bound for both. Deciding twice and taking every slot of each, with the
larger count in a shared group, is the smallest rule that keeps both. It is a dozen lines in `ApprovalRules.decide`, with no new
type, and the second set of facts is stored in the plan (`starterApprovalFacts`), so the decision that `submit` takes again
under the day's lock is the same one.

Amendments, none of which changes reviewer 1's logic:

- A docstring on `ApprovalRules.decide` and comments in `Pipeline._plan_namespace` that state the rule and its source.
- D3 of the design record states it, and its consequence for whoever writes approval-rules.yaml: a policy that names
  `svc-cmapi-workflows` in `requester.clients`, or the operation's reason in `match.reason`, cannot approve alone.
- `"reason": None` in the starter's facts is kept: docs/02, "Changing a tier", says "the approval rules apply as for any
  quota change", and a person's request has no reason.
- Tests on the rules alone, six cases (`test_a_delegated_request_needs_what_the_starter_and_the_sender_each_need`): a
  policy for the client alone; a policy on the operation's reason; a policy that covers both (auto-approved); a threshold on
  the sender (the larger count); a threshold that only the starter meets, with another group's slot; a policy stopped by a
  sender's threshold. On the PR head the first, second and fifth fail (`'auto:workflows'`, `'auto:rerenders'`).

### 3 and 4. The stored scope on replay and on dispatch: accept

3: the replay now checks `operations:run`, and the template's own permissions, in `held.environments` before it returns the
run or names its ID in the 409. Reviewer 1 also moved the validation of the body after the key's lookup. That is needed,
not a liberty: D13 says the same caller, key and body "get the run it started for as long as the run is kept", and on the PR
head `_environments` ran before the lookup, so by the code (not run) a replay for a cluster since removed answers 404. Severity is
Medium, not High: the run returned is the caller's own, started when the caller had the grant.

4: five lines in `run_step`, before the step's function, inside the savepoint, as a `StepRefused` (Failed, no retry). It
reads the cluster of the row (`cluster_id`) or of the run (`cluster-id`), as `routers/operations.py` `_environments` does at
the start. A run with no recorded environment (instance-wide, or a cluster that clusters.yaml did not name at the start) is
not checked, so cluster-onboard is unaffected. Severity is Medium: it needs an admin to move a cluster to another
environment while a run is open. Amended: the refusal reads
`CRC is not in the environments this run was started for (dev): start it again`.

### 5. Cancel against a worker that loaded the run earlier: accept

`advance` locks the runs with `SELECT ... FOR UPDATE`, but the job's session already holds its run, and SQLAlchemy keeps
the object it holds: "if they are matched up to the primary key in a subsequent result row, the row is not applied to the
object" (<https://docs.sqlalchemy.org/en/20/orm/queryguide/api.html>, "Populate Existing", fetched 2026-12-01).
`populate_existing` is the documented switch: "for all rows loaded, the corresponding instances in the Session will be fully
refreshed". The `s.flush()` on the line before means nothing unflushed is lost. One line; the same fix covers `job_gave_up`
and every other caller of `advance`.

Proven on PostgreSQL with two sessions (`test_cancel_during_step_suppresses_its_successor`): `Succeeded` on the PR head,
`Stopped` with the one step row after. Severity Medium: by the code (not run), a successor that the PR head starts is then
stopped by its own job, because `run_step` refreshes the run before it calls the step; the harm measured is a cancelled run
that reads Succeeded, with a step row that should not have been created.

### 6. Slot admission for Waiting rows: reject

What the design says: D2, "A row that waits on something outside the engine (a request, an import, a retry's backoff) is
`Waiting`, with its next job queued for later. `maxConcurrentSteps` [...] counts only the rows `Running`", and the module's
docstring, "Waiting: its next job is queued for later and holds no slot". Reviewer 1's test asserts the opposite of a
decision the design records, so the test is wrong against the design, not the code.

What the fix does (`codex-fix.diff`, `core/operations.py`, hunk `@@ -653,10 +653,26`), read line by line:

- Every poll becomes two jobs: the first takes the engine's lock, sets the row Running and queues a second job that runs the
  step. A run with `batchSize` 20 waiting on approvals goes from 20 to 40 jobs every 30 seconds.
- With every slot taken, each Waiting row queues itself again with `delay=1`: every Waiting row of the instance then runs one
  job a second, each under the engine's lock, until a slot frees. The cap exists so that "operations never starve" the
  request jobs (docs/02); this is the starvation.
- The worker "runs one job at a time" (`worker.py`, the module docstring), so "a retry executing while the slot is in use"
  needs a second worker pod, and is then one step function more than the cap for the length of one step.

Does deferring keep progress and retries correct? It keeps them correct: the timeout and the cancel are checked before the
deferral, the row's one pending job is kept by `uq_jobs_pending`, and a retry's attempt count is untouched. It is rejected
for its cost, not for a bug in it. `test_operations_26.py` passed 21 of 21 with it.

Kept instead: D2 now says in so many words that a poll and a retry's next attempt take no slot, and why. If the owner wants
retries counted, the smaller change is to send a failed row back to Pending with a not-before time; that is a design
change, not a fix, and it is not in `final.diff`.

### 7 to 13

- **7, accept.** `lock_engine` before the lookup; `advance` takes the same lock again in the same transaction, which
  PostgreSQL allows. Reviewer 1's test used a session double. Added on PostgreSQL:
  `test_two_starts_with_one_key_at_once_start_one_run` holds the lock on a third connection while two POSTs arrive. PR head:
  `[202, 500]`, `internal-error`. Final tree: `[202, 202]`, one operation ID, one row.
- **8, accept.** A cluster ID and a namespace are up to 63 characters each; measured 167 against `String(100)`. The comment
  "Keep keys already used by existing runs" was wrong (no run exists before this PR merges) and is corrected: a key that fits
  stays readable for whoever debugs it.
- **9, accept.** `gitea.py` is not in the PR, but reconcile is the PR's new caller and reports "every bot branch and pull
  request has its request" from one page. Gitea sets the header on both lists: `ctx.SetLinkHeader(int(totalNumOfBranches),
  listOptions.PageSize)` (<https://raw.githubusercontent.com/go-gitea/gitea/release/v1.25/routers/api/v1/repo/branch.go>) and
  `ctx.SetLinkHeader(int(maxResults), listOptions.PageSize)` (`.../repo/pull.go`), both fetched 2026-12-01. The loop follows
  `_tree_entries` in the same file and `_pages` in `github.py`.
- **10, accept**, with one correction to the report. Reviewer 1 wrote that the bug "invalidates the report index used by the
  PR's own cancel test". On this machine `test_batch_size_and_cancel` passes on the PR head. The reason is measured: the
  database's clock is 0.14 s ahead of the host's (`select clock_timestamp()` against `datetime.now(timezone.utc)`, three
  reads: 0.143, 0.138, 0.138), so `operations.started_at` (the database's `now()`) is later than a row's `started_at` (the
  host's). With equal clocks the order flips. The fix removes the clocks from the order.
- **11, accept**, with one correction. Reviewer 1 wrote "The authz walk expects 403 for that caller". The walk
  (`test_review_c_authz.py`) passes on the PR head, 13 of 13. The finding stands on its own test: a viewer's POST without the
  header is 400 on the PR head and 403 after, as on the namespace writes, whose key check comes after the permission.
- **12 and 13, accept.** Test-only, as measured in the table above.

## What reviewer 1 missed

### R2-1. Medium, approvals: a delegated change did not carry the held-key warning of the starter's own change

`cmapi/src/cmapi/core/pipeline.py` (PR head line 439, `if action == "update" and reason is None:`). A namespace that lacks
a required key (an adopted one, #234) gets the `missing_required_key` warning on every PATCH, and a warning keeps
auto-approval from applying (`_auto`, the `warnings` guard; docs/02, "The warning guard of auto-approval stays (#342)": "a
person approves it rather than a policy"). A plan
with a reason gets no such finding, and an operation's plan has a reason. So with reviewer 1's patch alone a policy that
covers namespace changes approves the operation's change of a namespace where it cannot approve the starter's own PATCH:
finding 2's guarantee, broken through `warnings` instead of `requesterClient`.

Scenario, as the test builds it: Git holds `payments-dev` without `cmapi.net/team-dl`; dev needs one approver; one policy,
`match: {plugin: namespaces, actions: [update]}`. The starter's PATCH: `auto None`, `auto_fallback "warnings"`, 1 approver.
The same change with `submitted_by`: on reviewer 1's patch
`('auto:dev-changes', None, 0)`, auto-approved with no approver (measured on `hc/`); on the final tree `(None, 'warnings', 1)`,
the same as the PATCH.

Fix (one condition; the comment says why):

```python
        if action == "update" and (reason is None or submitted_by is not None):
            # A PATCH, whose body can add a key: the expiry calls (reason expiration:...) cannot, so they get no finding. An
            # operation's request is decided as its starter's own PATCH would be, so it carries the finding, and the warning
            # keeps auto-approval from applying to it as it does to the PATCH.
            findings = [*findings, *self._held_key_findings(cluster_id, sources, labels, anns)]
```

Test: `test_a_delegated_change_carries_the_held_key_warning_of_the_starters_own_change` in
`tests/service/test_operations_review_774.py` (full code in `final.diff`). The reference rules have no policy for a
namespace update, so this bites only an instance that adds one; it is in lines the patch already edits, so it is fixed here.

### R2-2. Medium, CI: reviewer 1's patch breaks `scripts/doc-citations.py --check`

The patch moves lines in `core/pipeline.py` and `core/approvals.py`, which docs/14 and docs/21 cite by line (#178). On a
copy of the tree with `codex-fix.diff` applied, `python3 scripts/doc-citations.py --check` reports 14 problems and exits 1
(13 "moved", and `docs/14-authorization.md:316`, `pipeline.py:296`, "changed: the cited code is not in the file any more").
On the PR head it reports 0.

Fix, in `final.diff`: the citation at docs/14:316 now names the line of `direct = self.requester_for(who,
body.get("onBehalfOf"))` (`pipeline.py:298`), read and recorded with `--write`; `--relocate` moved the other 15 (docs/14,
docs/21, `docs/citations.lock.json`). The check is the test: 14 problems before, `0 problems` after, exit 0. The script
needs a Git work tree, so it ran in a scratch copy with `git init` and `git add -A`; nothing was pushed.

**The coordinator must run `--relocate` again if any other change lands in these two files before the merge.**

### R2-3. Low, documents: the design record and a docstring described code the patch removed

`design.md` D3 and the docstring of `core/operations.py` named `StepContext.requester`, which reviewer 1's patch deletes,
and nothing recorded the new rules. In `final.diff`: D3 (the starter's checks, the two decisions and the RFC sentence, the
held-key warning), D13 (a replay is a read; the key is read under the lock), D2 (a poll takes no slot), D14 (the recorded
environments at dispatch, the key's length, the report's order). No generated file changes: no route, model, description or
problem changed, and the contract tests in the table above pass on the final tree.

### R2-4. Tests reviewer 1 could not write without PostgreSQL

Covered above: finding 7 on three real connections, and finding 2 on the rules alone. Reviewer 1's test of finding 6 is
removed with the finding.

### Seen, Low, not security, not fixed here (for one batched Backlog issue)

Each is stated from the code; none was tested, and none is in `final.diff`.

- `ops/templates/tiers-rerender.yaml` names no `permissions`. A custom role with `operations:run` and no `namespaces:write`
  starts a run whose every item then fails 403. `permissions: [namespaces:write]` would refuse the start, as reconcile's
  `approvals:pause` does. The built-in roles always hold both (`core/authz.py:28`).
- `routers/operations.py` `list_operations` reads every operations row and every step row of the rows it may show, then
  pages in Python.
- `advance` gives slots to runs in the order they started, so a long rebuild-verify (no waiting steps) holds every slot
  until it ends.
- `GET /operations/{id}` answers 404 for no run and 403 for a run out of scope, which tells the two apart (reviewer 1 noted
  it); IDs carry 32 random bits a day.

## Commands

From `<tree>/cmapi/`, one file at a time, after `sysctl -n vm.loadavg` showed a 1-minute load under 16 (otherwise one
background wait until it did):

```sh
CMAPI_TEST_DATABASE_URL=postgresql://cmapi:cmapi@127.0.0.1:55432/<db> PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:tests/service \
  /Users/olasumbo/gitRepos/workbench/cmapi/wt-655-outputs/venv-merged/bin/python -m pytest <file> -q -W ignore -p no:cacheprovider
```

- Trees: `hb/` is `head/` plus the new test files only (the before-cases; database `cmapi_r774_head`). `hc/` is `head/` plus
  `codex-fix.diff` plus the final review test file (the before-case of R2-1). `fin/` is a fresh copy of `head/` with
  `final.diff` applied by `patch -p1 -F0` (database `cmapi_r774`); `r2/` is the working copy, identical to `fin/`
  (`diff -rq --no-dereference r2 fin`).
- tests/core: the same command with `/Users/olasumbo/gitRepos/workbench/cmapi/venv-ref/bin/python`.
- Every run's whole output, with its load before and its exit code, is in `r2-out/*.txt`; the scripts are `r2-out/run.sh`,
  `gate.sh`, `core.sh` and `mkdiff.sh`. `r2-out/superseded/` holds the runs of the final tree made before its last change (two
  comments in `routers/operations.py` and a blank line at the end of the review test file); every file was run again on the
  final tree, and those runs are the table's. The test runs left `fin/` byte-identical to `r2/`.
- `final.diff` also passes `git apply --check --whitespace=error` on a copy of `head/`.
- Both databases were created for this review (`create database cmapi_r774`, `cmapi_r774_head`).
- No command was refused. Nothing was pushed; GitHub was not written to.

## Who wrote what

The PR: Opus 5.5. `codex-fix.diff`: Codex (gpt-6.2-astra), reviewer 1. In `final.diff`, beyond reviewer 1's patch, by
reviewer 2 (Fable 5.2): the removal of finding 6's block and its test; the comments and the refusal text of findings 2, 4,
5 and 8; the fix of R2-1; eight tests in `test_operations_review_774.py`; `design.md`; the relocated citations.
