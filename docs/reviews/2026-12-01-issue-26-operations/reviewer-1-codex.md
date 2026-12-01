# PR #774 review at `703da75d`

**Request changes.** The built-in engine can approve a delegated change that requires a person on the ordinary request path. A worker can also finish a cancelled run as Succeeded, and a replay can return a run outside the caller’s current grant. These have separate regression tests. The three API-standard failures share one cause. Migration 0013’s compiled PostgreSQL DDL matches the ORM.

The [complete patch](codex-fix.diff) contains the production changes and regression tests, applies at the root of `export/`, and passed `git apply --check --whitespace=error`. Tests ran against separate copies of the supplied head and the patched tree. Source locations below refer to the **original head**.

## Findings

Each row gives the regression test and its measured outcome. For rows 1–11, the test name is relative to `tests/service/test_operations_review_774.py`. Run the service command below with `tests/service/test_operations_review_774.py::<test name>`. The full implementations are in the patch appendix.

| # | Severity and original location | Failure scenario and fix | Regression test and observed change |
|---|---|---|---|
| 1 | High · `cmapi/src/cmapi/core/pipeline.py:296`, `ops/__init__.py:130` | The rerender step constructs a requester before calling the ordinary pipeline. This skips the starter’s identity checks, including required employee ID and the instance’s on-behalf-of policy. Resolve the starter through the ordinary path before attaching the workflow sender to the audit record. | `test_delegated_plan_preserves_starter_checks[None-identity-incomplete]` reached submission on the head. The patch returns `identity-incomplete` and never submits. |
| 2 | High · `cmapi/src/cmapi/core/pipeline.py:472`, `core/approvals.py:274` | A configured client-only auto-approval can match the shared workflow client even when the same change from the starter requires a human. Evaluate both identities against the same capacity, switch and daily-allowance facts, at planning and again whenever submit recalculates approval. Require the larger quorum for each approving group. Keep the workflow client and starter in the audit record. | `test_delegated_plan_preserves_starter_checks[123-approval]` observed `auto:client-policy` on the head. After the fix both decisions require one approver. The reference policies need no change. |
| 3 | High · `cmapi/src/cmapi/routers/operations.py:232` | A caller originally had an unrestricted grant for onboarding an unregistered cluster. After registration and a role restriction, its current environment can pass the start check although the stored run still requires unrestricted access. Replay returned the entire historical run. Check the stored scope before returning the run or disclosing its ID in a conflict. | `test_replay_uses_the_stored_visibility_scope` returned a held row on the head. It now raises 403. |
| 4 | High · `cmapi/src/cmapi/core/operations.py:662` | A queued cluster verification survives a rollout that moves the cluster to another environment. The worker reads the cluster under its new assignment, while the old environment still governs access to the report. Check the cluster against the run’s recorded environments before dispatch, including persisted fan-out items. | `test_worker_holds_cluster_steps_to_recorded_scope` called the step on the head. It now ends Failed before the handler is called. |
| 5 | High · `cmapi/src/cmapi/core/operations.py:368` | A worker loads the run, cancellation commits while the step is in progress, and the worker later takes the engine lock. Its locking query reuses the already-loaded run. It can schedule a successor or mark the run Succeeded. Flush local work and refresh the run from the locking query. | `test_advance_observes_a_cancel_recorded_after_worker_loaded_run` produced Succeeded on the head, then Stopped with no successor after the fix. The patch also adds a two-session service test. Its PostgreSQL fixture was blocked here. |
| 6 | High · `cmapi/src/cmapi/core/operations.py:636` | With one slot occupied, a due Waiting row goes straight into its step handler. A retry can execute a full change while the configured slot is already in use. Under the scheduler lock, admit a due row into Running only when a slot is free. Execute it in a subsequent job so the lock stays out of the external call. | `test_waiting_poll_reserves_a_global_slot_before_execution` observed a handler call with the only slot occupied. It now defers, reserves the freed slot, then calls the handler once. |
| 7 | Medium · `cmapi/src/cmapi/routers/operations.py:232` | Two simultaneous starts by one subject can both miss the same key before either inserts it. The unique index prevents a second run, but the losing flush can raise an unhandled integrity error. Take the transaction-scoped engine lock before the lookup. The second transaction then reads the winner and uses the existing replay/conflict logic. | `test_start_reads_the_key_after_acquiring_the_scheduler_lock` observed an unlocked lookup on the head and a locked replay after the fix. This test checks ordering with a session double. A live simultaneous POST was unavailable. |
| 8 | Medium · `cmapi/src/cmapi/core/operations.py:615`, `core/db/models.py:56` | A valid 63-character cluster ID and 63-character namespace produce a 167-character request key. The request column accepts 100. Retrying repeats the same oversized key. Preserve existing short keys and deterministically hash long ones. | `test_step_keys_fit_the_request_column_and_preserve_existing_short_keys` measured 167 against 100 before. The patched long key fits, is stable, and differs for distinct items. |
| 9 | High · `cmapi/src/cmapi/ops/__init__.py:238`, `core/git/gitea.py:208` | The new recovery operation treats Gitea’s first page of branches and open PRs as the entire repository. A missing request on page two can yield a successful clean report. Read all indicated pages for both endpoints and propagate page errors. | `test_reconcile_reads_later_gitea_result_pages` got an empty branch result on the head. After the fix both the branch and PR on page two are returned. |
| 10 | Medium · `cmapi/src/cmapi/core/operations.py:511` | Cancel a fan-out with a Pending item. The report substitutes the run start time for the never-started row and sorts its step before its prerequisite. This also invalidates the report index used by the PR’s own cancel test. Order the report by template step, then item. | `test_cancel_report_preserves_template_order_for_unstarted_items` listed verification before folder discovery. The patch lists discovery first. |
| 11 | Medium · `cmapi/src/cmapi/routers/operations.py:214` | A signed-in viewer sending a start without a key gets 400 before the route evaluates the missing permission. The authz walk expects 403 for that caller. Check the route permission before validating the key. | `test_start_checks_permission_before_the_key` called the actual HTTP route with a fake identity provider. The response changed from 400 to 403. |
| 12 | Low · `cmapi/tests/service/test_api_standard.py:46`, `routers/operations.py:209` | The documented summary “Start an operation” uses a verb absent from the standard’s permitted set. Add Start to that set, as the test’s S1 comment directs for a new kind of operation. | `tests/service/test_api_standard.py` produced **3 failed, 174 passed** before and **177 passed** after. All three were `test_every_operation_meets_the_standard`, S1, for `metadata-keys.yaml`, `metadata-keys.company.yaml`, and `design`. These account for three measured failures. The stopped run’s node IDs are unavailable. |
| 13 | Low · `cmapi/tests/service/test_usage_verdicts_310.py:327` | The readiness regression pins the diagnostic to 0012. Raising the actual required revision to 0013 breaks the assertion for a correctly rejected 0009 database. Keep the 0009 case and compare the reported target with `REQUIRED_REVISION`. | `tests/service/test_usage_verdicts_310.py::test_a_database_at_0009_is_behind_this_code` failed with “needs 0013” before and passed after. |

## Checks that held

- **Migration.** Compared the PostgreSQL DDL emitted by Alembic for upgrade with SQLAlchemy’s compiled `CreateTable` and `CreateIndex` for both models, normalizing whitespace and definition order. They agree on both PKs, the FK, defaults, nullability, seven CHECKs, and all four indexes including predicates and uniqueness. Upgrade creates only the two new tables and their indexes. The FK refers to the new parent. Downgrade emits `DROP TABLE operation_steps` followed by `DROP TABLE operations`. Revision chain is `0012 → 0013`. Alembic head and `REQUIRED_REVISION` both equal 0013. The repository’s head-revision test passed. This verifies the DDL and table targets. Real lock acquisition, constraint enforcement and the up/down/up round trip still require PostgreSQL.
- **Ordinary authorization.** Start checks every requested environment and reconcile adds `approvals:pause`. A null run scope checks an unrestricted grant, including when onboarding an unknown cluster. List filters by stored scope. GET and cancel recheck that scope after lookup by ID. Knowing an ID does not grant access to the report or permit cancellation. A missing ID gives 404 and a known out-of-scope ID gives 403, so those results distinguish existence. `RolePolicy` grants permissions by environment. Two clusters in one environment share that grant. A template’s selector narrows the work and does not establish a separate cluster-level grant.
- **Attribution and self-approval.** Start snapshots the token’s roles and groups. The request records the starter’s subject and the workflow client separately. The ledger compares the approver’s subject with `requester_sub` and enforces `selfApproval` from the stored requirement. Core tests cover both a delegated requester refused as their own approver and an environment explicitly allowing it. Revocation of a token role during a run has the snapshot behavior documented in D3.
- **Scheduling, retries and crash handling.** Initial admission counts Running rows across runs under the engine lock. Per-template batch and per-cluster counts include Running and Waiting items within each run. Cancel takes the engine lock before the run row. The offline cancel test confirmed the order on both trees. The lease-generation fence precedes worker commit. Request creation and step outputs share a transaction. Polls use the recorded request ID, and a rerender also checks its own key under the workflow subject. The retry block allows four total failed attempts with 30, 60 and 120 seconds of backoff. A permanent refusal ends the step. The live worker-death and concurrent-cancel scenarios remain unverified here.
- **API and generated files.** The offline check verified 503 `operations-engine-unavailable` for an unavailable adapter and 422 `operation-template-unknown` for an unknown template on the built-in engine. All four operation IDs agree across OpenAPI, samples and generated portal types. All four portal permission entries name `operations:run`, and the paths appear in docs/04. The reference contract rendered byte-for-byte in the offline suite. The original committed-contract HTTP assertion also passed on both trees when invoked with the service’s existing fake application fixture, bypassing only the unused database setup.

## Primary sources

Read on **2026-12-01**. The application-specific permissions, row transitions and test outcomes above come from the supplied head and the local runs.

- PostgreSQL describes transaction advisory locks as “automatically released at the end of the transaction.” This is the lifetime needed to serialize admission and key lookup through commit. [PostgreSQL, Explicit Locking §13.3.5](https://www.postgresql.org/docs/current/explicit-locking.html#ADVISORY-LOCKS)
- PostgreSQL states that “Read Committed is the default isolation level in PostgreSQL.” A lookup begun after acquiring the lock sees the preceding transaction’s committed start under that isolation level. [PostgreSQL, Transaction Isolation §13.2.1](https://www.postgresql.org/docs/current/transaction-iso.html#XACT-READ-COMMITTED)
- SQLAlchemy explains that when an already-loaded primary key appears in another result, “the row is not applied to the object.” The cancellation regression exercises that behavior with a real ORM session. [SQLAlchemy, Populate Existing](https://docs.sqlalchemy.org/en/20/orm/queryguide/api.html#populate-existing)
- Gitea documents that “The API supports pagination.” Its branch and PR handlers both set the link header for the result set. [Gitea 1.25 API pagination](https://docs.gitea.com/1.25/development/api-usage/#pagination) · [Branch handler](https://github.com/go-gitea/gitea/blob/release/v1.25/routers/api/v1/repo/branch.go) · [Pull request handler](https://github.com/go-gitea/gitea/blob/release/v1.25/routers/api/v1/repo/pull.go)

## Test record

Commands ran from `cmapi/` in each tree, one file at a time, using the review database URL from BRIEF.md. The first operations run was interrupted during the migrator’s default 540-second database wait. After a direct socket check returned `PermissionError: [Errno 1] Operation not permitted` for loopback port 55432, the serial rerun used `CMAPI_MIGRATE_WAIT_SECONDS=0`. Database existence and creation could not be checked. No cluster or remote service was contacted by the tests.

```sh
# CMAPI_TEST_DATABASE_URL is the review database URL in BRIEF.md.
export CMAPI_TEST_DATABASE_URL PYTHONDONTWRITEBYTECODE=1 CMAPI_MIGRATE_WAIT_SECONDS=0
export PYTHONPATH=src:tests/service
svc=/Users/olasumbo/gitRepos/workbench/cmapi/wt-655-outputs/venv-merged/bin/python
core=/Users/olasumbo/gitRepos/workbench/cmapi/venv-ref/bin/python
"$svc" -m pytest tests/service/test_operations_review_774.py -q -W ignore -p no:cacheprovider
"$svc" -m pytest tests/service/test_api_standard.py -q -W ignore -p no:cacheprovider
"$svc" -m pytest tests/service/test_usage_verdicts_310.py::test_a_database_at_0009_is_behind_this_code -q -W ignore -p no:cacheprovider
"$core" -m pytest tests/core/test_approvals.py -q -W ignore -p no:cacheprovider
```

For the focused before-run, copy only `test_operations_review_774.py` from the patch into the original tests directory. Running that identical file against the head gave **11 failed, 2 passed**. The patch gave **13 passed**. The two positive controls are the cancel lock order and the distinction between 503 and 422. These tests use the actual planner, rules, ORM or HTTP route as applicable, with SQLite or test doubles where PostgreSQL would otherwise be required.

| Test file or node | PR head | Patched tree |
|---|---|---|
| `tests/service/test_operations_26.py` | 1 passed, 19 database setup errors, including the migration round trip | 1 passed, 20 database setup errors including the added two-session cancel test |
| `tests/service/test_review_h_tools_migrate.py` | 18 passed, 6 database setup errors | — |
| `tests/service/test_models_match_migrations.py` | 15 database setup errors | — |
| `tests/service/test_api_docs.py` | 7 passed, 19 setup errors. 18 required the database and the fake npm registry could not bind a loopback socket. | Committed-contract HTTP assertion passed separately |
| `tests/service/test_api_standard.py` | 174 passed, 3 failed | 177 passed |
| `tests/service/test_review_c_authz.py` | 13 database setup errors including the route walk | Operations permission/key ordering verified separately over HTTP |
| `tests/service/test_openapi_render_337.py` | 8 passed | 8 passed |
| `tests/service/test_api_contract.py` | 3 passed, 4 database setup errors | — |
| `tests/core/test_approvals.py` | 36 passed | 36 passed |
| `tests/core/test_identity_metadata.py` | 21 passed | 21 passed |
| `test_pr40_convergence.py::test_required_revision_is_the_newest_migration` | — | 1 passed |
| `test_usage_verdicts_310.py::test_a_database_at_0009_is_behind_this_code` | 1 failed | 1 passed |

## Full fixes and regression tests

The appendix reproduces [codex-fix.diff](codex-fix.diff). The patch includes the complete changes for every finding. Finding 12 uses the existing API-standard test that failed in all three configurations.

<details>
<summary>Unified diff against the supplied export</summary>

```diff
diff --git a/cmapi/src/cmapi/core/approvals.py b/cmapi/src/cmapi/core/approvals.py
--- a/cmapi/src/cmapi/core/approvals.py
+++ b/cmapi/src/cmapi/core/approvals.py
@@ -17,7 +17,7 @@
 """
 from __future__ import annotations
 
-from dataclasses import dataclass, field
+from dataclasses import dataclass, field, replace
 from fnmatch import fnmatchcase
 from pathlib import Path
 from typing import Any, Mapping
@@ -168,6 +168,22 @@
     # ---- decide
     def decide(self, facts: Mapping[str, Any], *, paused: bool = False,
                team_auto_today: int = 0) -> Requirement:
+        req = self._requirement(facts, paused, team_auto_today)
+        if "starterApprovalFacts" not in facts:
+            return req
+        direct = self._requirement({**facts, **facts["starterApprovalFacts"]}, paused, team_auto_today)
+        if direct.approved_at_plan:
+            return req
+        if req.approved_at_plan:
+            return replace(direct, reasons=(*direct.reasons, "delegated change requires the starter's approvals"))
+        # Satisfy both sets of slots. In a shared group the larger quorum covers both.
+        slots = {slot.group: slot for slot in req.slots}
+        for slot in direct.slots:
+            if slot.group not in slots or slot.count > slots[slot.group].count:
+                slots[slot.group] = slot
+        return replace(direct, slots=tuple(slots.values()), reasons=tuple(dict.fromkeys((*direct.reasons, *req.reasons))))
+
+    def _requirement(self, facts: Mapping[str, Any], paused: bool, team_auto_today: int) -> Requirement:
         env = facts["environment"]
         if env not in self.environments:     # Pipeline._decide refuses first, with the serving instance's URLs (#671)
             raise Problem.unprocessable("environment-not-served", f"No approval rules for {env}")
diff --git a/cmapi/src/cmapi/core/git/gitea.py b/cmapi/src/cmapi/core/git/gitea.py
--- a/cmapi/src/cmapi/core/git/gitea.py
+++ b/cmapi/src/cmapi/core/git/gitea.py
@@ -204,13 +204,23 @@
         r = self._call("delete_branch", "DELETE", f"{self._repo()}/branches/{quote(branch)}", ok=(204, 404))
         return r.status_code in (204, 404)
 
+    def _list_pages(self, operation: str, resource: str, **filters: str) -> Iterator[dict[str, Any]]:
+        path = f"{self._repo()}/{resource}"
+        for page in count(1):
+            response = self._call(operation, "GET", path, params={**filters, "limit": 50, "page": page})
+            if response.status_code != 200:
+                raise GitUnavailable(f"{operation}: GET {path} page {page}: HTTP {response.status_code}")
+            yield from response.json()
+            if "next" not in response.links:
+                return
+
     def list_open(self, prefix: str) -> list[PrRef]:
-        r = self._call("find_pr", "GET", f"{self._repo()}/pulls", params={"state": "open", "limit": 50})
-        return [self._pr_ref(p) for p in r.json() if p["head"]["ref"].startswith(prefix)]
+        return [self._pr_ref(p) for p in self._list_pages("find_pr", "pulls", state="open")
+                if p["head"]["ref"].startswith(prefix)]
 
     def list_branches(self, prefix: str) -> dict[str, str]:
-        r = self._call("branches", "GET", f"{self._repo()}/branches", params={"limit": 50})
-        return {b["name"]: b["commit"]["id"] for b in r.json() if b["name"].startswith(prefix)}
+        return {b["name"]: b["commit"]["id"] for b in self._list_pages("branches", "branches")
+                if b["name"].startswith(prefix)}
 
     def branch_time(self, sha: str) -> int:
         from datetime import datetime
diff --git a/cmapi/src/cmapi/core/operations.py b/cmapi/src/cmapi/core/operations.py
--- a/cmapi/src/cmapi/core/operations.py
+++ b/cmapi/src/cmapi/core/operations.py
@@ -45,7 +45,6 @@
 from cmapi.core.db.models import JobRow, OperationRow, OperationStepRow
 from cmapi.core.db.repo import JobRepo, utcnow
 from cmapi.core.errors import Problem
-from cmapi.core.identity.checks import Requester
 from cmapi.core.identity.claims import Identity
 from cmapi.core.observability import OPERATION_RUNS, log
 
@@ -366,7 +365,8 @@
     lock_engine(s)
     s.flush()
     runs = list(s.scalars(select(OperationRow).where(OperationRow.finished_at.is_(None))
-                          .order_by(OperationRow.started_at, OperationRow.operation_id).with_for_update()))
+                          .order_by(OperationRow.started_at, OperationRow.operation_id).with_for_update()
+                          .execution_options(populate_existing=True)))
     for op in runs:
         template = engine.templates.get(op.template)
         if template is None:
@@ -482,13 +482,14 @@
         phase = "Failed"           # a step failed, so the steps after it never ran
     else:
         phase = "Succeeded"
-    _finish(s, op, phase, None)
-
-
-def _finish(s: Session, op: OperationRow, phase: str, error: str | None) -> None:
+    _finish(s, op, phase, None, template)
+
+
+def _finish(s: Session, op: OperationRow, phase: str, error: str | None,
+            template: OperationTemplate | None = None) -> None:
     now = utcnow()
     op.phase, op.finished_at, op.updated_at = phase, now, now
-    op.report = build_report(op, _rows(s, op.operation_id), error)
+    op.report = build_report(_rows(s, op.operation_id), error, template)
     log.info("operation_finished", operation_id=op.operation_id, template=op.template, phase=phase)
     OPERATION_RUNS.labels(op.template, op.engine, phase).inc()
 
@@ -505,10 +506,11 @@
         row.last_error = error[:2000]
 
 
-def build_report(op: OperationRow, rows: list[OperationStepRow], error: str | None) -> dict[str, Any]:
+def build_report(rows: list[OperationStepRow], error: str | None, template: OperationTemplate | None) -> dict[str, Any]:
     """What the run did, by step: how many rows ended in each phase, and each item that did not succeed with why."""
     steps: dict[str, dict[str, Any]] = {}
-    for r in sorted(rows, key=lambda r: (r.started_at or op.started_at, r.step, r.item)):
+    order = {step.name: i for i, step in enumerate(template.steps)} if template else {}
+    for r in sorted(rows, key=lambda r: (order.get(r.step, len(order)), r.step, r.item)):
         st = steps.setdefault(r.step, {"step": r.step, "phases": {}, "items": []})
         st["phases"][r.phase] = st["phases"].get(r.phase, 0) + 1
         # An item that did not succeed, and one that succeeded with something to read (rebuild-verify's drift).
@@ -604,15 +606,13 @@
                         roles=st.roles)
 
     @property
-    def requester(self) -> Requester:
-        """The person who started the run, sent by svc-cmapi-workflows: both are recorded (docs/02, rule 4), and the ledger
-        refuses the starter as an approver (docs/01, "Approval of record")."""
-        return Requester(person=self.starter, caller=self.actor, automated=True)
-
-    @property
     def key(self) -> str:
         """The Idempotency-Key of the request this row opens: one per row, so a step that runs again finds its request."""
-        return f"{self.operation.operation_id}/{self.row.step}/{self.row.item}"
+        raw = f"{self.operation.operation_id}/{self.row.step}/{self.row.item}"
+        # Keep keys already used by existing runs. Longer keys never fit change_requests.
+        if len(raw) <= 100:
+            return raw
+        return "op-step:" + hashlib.sha256(raw.encode()).hexdigest()
 
 
 def starter_identity(record: Mapping[str, Any]) -> Identity:
@@ -653,10 +653,26 @@
         _final(row, "Failed", error=f"{row.step} did not finish within {step.timeout_seconds} seconds")
         advance(s, engine)
         return
+    if row.phase == "Waiting":
+        # A due poll reserves a slot in a short transaction. Its next job runs the
+        # step without holding the scheduler lock during external reads.
+        lock_engine(s)
+        active = s.scalar(select(func.count()).select_from(OperationStepRow).where(OperationStepRow.phase == "Running"))
+        if active < engine.settings.max_concurrent_steps:
+            row.phase = "Running"
+            queue_step(jobs, row)
+        else:
+            queue_step(jobs, row, delay=1)
+        return
     sc = StepContext(ctx, s, op, template, row)
     job_transaction = s.get_transaction()
     try:
         with s.begin_nested():                          # a step that raises leaves nothing it wrote
+            cluster = row.cluster_id or op.parameters.get("cluster-id")
+            if cluster and op.environments is not None:
+                current = ctx.registry.clusters.get(cluster)
+                if current is None or current.environment not in op.environments:
+                    raise StepRefused("cluster is outside the environments authorized at start")
             if step.not_built:
                 raise StepRefused(f"{row.step} is not built yet ({step.not_built}); the steps before it ran")
             result = STEPS[(template.name, row.step)](sc)
diff --git a/cmapi/src/cmapi/core/pipeline.py b/cmapi/src/cmapi/core/pipeline.py
--- a/cmapi/src/cmapi/core/pipeline.py
+++ b/cmapi/src/cmapi/core/pipeline.py
@@ -271,18 +271,17 @@
 
     # ---- plan a create or update
     def plan_namespace(self, who: Identity, cluster_id: str, body: Mapping[str, Any], *, action: str,
-                       if_match: str | None = None, reason: str | None = None, requester: Requester | None = None) -> Plan:
-        """`requester`: who the request is for, when the caller already knows it (an operation's step: the person who started
-        the run, sent by svc-cmapi-workflows, docs/02 rule 4). Otherwise it is resolved from `who` and `onBehalfOf`."""
+                       if_match: str | None = None, reason: str | None = None, submitted_by: Identity | None = None) -> Plan:
+        """Plan as the starter. A delegated submission also evaluates the workflow client's approval rules."""
         try:
             return self._plan_namespace(who, cluster_id, body, action=action, if_match=if_match, reason=reason,
-                                        requester=requester)
+                                        submitted_by=submitted_by)
         except Problem as exc:
             count_refusal(exc)
             raise
 
     def _plan_namespace(self, who: Identity, cluster_id: str, body: Mapping[str, Any], *, action: str,
-                        if_match: str | None = None, reason: str | None = None, requester: Requester | None = None) -> Plan:
+                        if_match: str | None = None, reason: str | None = None, submitted_by: Identity | None = None) -> Plan:
         st = self.registry.writable(cluster_id)
         env = st.policy.environment
         self.check_env_served(env)
@@ -293,7 +292,8 @@
         if action == "create":
             check_name(ns, self.reserved)
             check_not_unmanaged(ns, cache.namespace(ns))
-        requester = requester or self.requester_for(who, body.get("onBehalfOf"))
+        direct = self.requester_for(who, body.get("onBehalfOf"))
+        requester = Requester(direct.person, submitted_by, automated=True) if submitted_by else direct
         if action == "create":
             # The label is only written at create; refuse here, not as a 422 from the API server at apply. The refusal is
             # explicit: a ValueError that escapes a route is the service's fault, 500 internal-error (#648).
@@ -488,6 +488,10 @@
         # tier gives). It does not depend on the beyond-tier keys: a change to a tier with a higher value raises it too.
         exposure_base = hard if quotas_held else resolved.quota if action == "create" else old_hard
         raised = exposure_raised(exposure_base, hard)
+        if submitted_by:
+            facts["starterApprovalFacts"] = {"automated": direct.automated, "requesterClient": facts["requesterClient"],
+                                             "reason": None}
+            facts["requesterClient"] = submitted_by.client_id
         facts.update({"beyondTier": bool(beyond), "beyondTierKeys": sorted(beyond), "networkExposure": bool(raised)})
         requirement = self._decide(facts)
         beyond_view = self.beyond_view(facts, beyond)
diff --git a/cmapi/src/cmapi/ops/__init__.py b/cmapi/src/cmapi/ops/__init__.py
--- a/cmapi/src/cmapi/ops/__init__.py
+++ b/cmapi/src/cmapi/ops/__init__.py
@@ -127,9 +127,9 @@
     files, _ = ctx.pipeline.read_folder(cid, ns)
     from cmapi.core.pipeline import folder_etag
     try:
-        plan = ctx.pipeline.plan_namespace(sc.actor, cid, {"namespace": ns}, action="update",
+        plan = ctx.pipeline.plan_namespace(sc.starter, cid, {"namespace": ns}, action="update",
                                            if_match=f'"{folder_etag(files)}"', reason=RERENDER_REASON,
-                                           requester=sc.requester)
+                                           submitted_by=sc.actor)
     except Problem as exc:
         if exc.code == "no-change":
             return StepResult.skipped("Git already holds it rendered from the current catalog", outcome="current")
diff --git a/cmapi/src/cmapi/routers/operations.py b/cmapi/src/cmapi/routers/operations.py
--- a/cmapi/src/cmapi/routers/operations.py
+++ b/cmapi/src/cmapi/routers/operations.py
@@ -211,7 +211,7 @@
               problems=["operation-template-unknown", "validation-failed", "environment-forbidden", "environment-not-served",
                         "cluster-not-found", "policy-violation", "idempotency-key-required",
                         "idempotency-replay", "operations-engine-unavailable"])
-def start(body: OperationStart, key: str = Depends(start_key), who: Identity = Depends(require(PERMISSION)),
+def start(body: OperationStart, who: Identity = Depends(require(PERMISSION)), key: str = Depends(start_key),
           c: AppContext = Depends(ctx)) -> dict:
     """Starts a run of a template on the engine that integrations.yaml names. The answer comes before any step runs; read
     `GET /api/v1/operations/{id}` for its progress. A step that changes a namespace opens an ordinary request, which the
@@ -220,22 +220,26 @@
     from cmapi.ops import START_CHECKS
 
     c.operations.check_available()
-    template = c.operations.template(body.template)
-    params = template.validate(body.parameters)
-    environments = _environments(c, template, params)
-    for permission in (PERMISSION, *template.permissions):
-        _require(c, who, permission, environments)
-    if template.name in START_CHECKS:
-        START_CHECKS[template.name](c, params)
     sent = fingerprint({"template": body.template, "parameters": body.parameters})
     with c.db.session() as s:
+        lock_engine(s)
         held = s.scalars(select(OperationRow).where(OperationRow.started_by_sub == who.sub,
                                                     OperationRow.idempotency_key == key)).first()
         if held is not None:
+            _require(c, who, PERMISSION, held.environments)
             if held.idempotency_fingerprint != sent:
                 raise Problem.conflict("idempotency-replay", "Idempotency-Key was used for a different operation",
                                        operationId=held.operation_id)
+            for permission in c.operations.template(held.template).permissions:
+                _require(c, who, permission, held.environments)
             return _full(c, s, held)
+        template = c.operations.template(body.template)
+        params = template.validate(body.parameters)
+        environments = _environments(c, template, params)
+        for permission in (PERMISSION, *template.permissions):
+            _require(c, who, permission, environments)
+        if template.name in START_CHECKS:
+            START_CHECKS[template.name](c, params)
         op_id = new_operation_id()
         row = OperationRow(operation_id=op_id, template=template.name, parameters=params, engine=c.operations.engine.name,
                            run_name=op_id, phase="Pending", environments=environments, started_by_sub=who.sub,
diff --git a/cmapi/tests/service/test_api_standard.py b/cmapi/tests/service/test_api_standard.py
--- a/cmapi/tests/service/test_api_standard.py
+++ b/cmapi/tests/service/test_api_standard.py
@@ -44,7 +44,7 @@
 SCALARS = ("string", "integer", "number", "boolean")
 # S1: a summary starts with what the caller does. A new kind of operation adds its verb here.
 VERBS = {"Adopt", "Approve", "Cancel", "Change", "Confirm", "Create", "Delete", "Export", "Extend", "Get", "Give", "List", "Pause",
-         "Place", "Probe", "Reject", "Remove", "Resume", "Retry", "Revert", "Run", "Search"}         # Place, Run: #21
+         "Place", "Probe", "Reject", "Remove", "Resume", "Retry", "Revert", "Run", "Search", "Start"}         # Place, Run: #21
 # S3: the operations that need a token and no permission (GET /me is how a caller finds out what it may do).
 TOKEN_ONLY = {("get", "/api/v1/me")}
 # S7: the reads that answer 304 to a matching If-None-Match (routers/me.py, plugins/capacity/router.py).
diff --git a/cmapi/tests/service/test_operations_26.py b/cmapi/tests/service/test_operations_26.py
--- a/cmapi/tests/service/test_operations_26.py
+++ b/cmapi/tests/service/test_operations_26.py
@@ -490,3 +490,34 @@
         assert conn.execute("SELECT to_regclass('capacity_snapshots')").fetchone() != (None,)
         run("head")
         assert conn.execute("SELECT count(*) FROM operations").fetchone() == (0,)
+
+
+def test_cancel_during_step_suppresses_its_successor(world, monkeypatch):
+    """Two DB sessions. Cancel commits while the worker holds the step row and has already read the run."""
+    from concurrent.futures import ThreadPoolExecutor
+    from threading import Event
+
+    from cmapi.core.operations import StepResult
+    from cmapi.ops import STEPS
+
+    client, ctx, _, _, _, keys = world
+    op_id = start(world, "rebuild-verify", {"cluster-id": "CRC"}).json()["operationId"]
+    entered, resume = Event(), Event()
+
+    def hold_first_step(sc):
+        entered.set()
+        assert resume.wait(10)
+        return StepResult.done(items=[])
+
+    monkeypatch.setitem(STEPS, ("rebuild-verify", "list-folders"), hold_first_step)
+    with ThreadPoolExecutor(max_workers=1) as pool:
+        worker = pool.submit(run_jobs, ctx, 1)
+        try:
+            assert entered.wait(10)
+            cancelled = client.post(f"{URL}/{op_id}:cancel", headers=auth(keys, "opal", **OPAL))
+            assert cancelled.status_code == 200, cancelled.text
+        finally:
+            resume.set()
+        assert worker.result(timeout=10) == ["operation_step"]
+    view = get(world, op_id)
+    assert view["phase"] == "Stopped" and [row["step"] for row in view["steps"]] == ["list-folders"]
diff --git a/cmapi/tests/service/test_operations_review_774.py b/cmapi/tests/service/test_operations_review_774.py
new file mode 100644
--- /dev/null
+++ b/cmapi/tests/service/test_operations_review_774.py
@@ -0,0 +1,281 @@
+"""Focused operation regressions. Exercise the ORM identity map locally and stub only scheduler I/O."""
+from contextlib import nullcontext
+from datetime import timedelta
+from types import SimpleNamespace
+from unittest.mock import Mock
+
+import pytest
+from sqlalchemy import JSON, MetaData, create_engine, select, update
+from sqlalchemy.dialects.postgresql import JSONB
+from sqlalchemy.orm import Session
+
+from cmapi import ops
+from cmapi.core import operations as engine
+from cmapi.core.approvals import ApprovalRules
+from cmapi.core.authz import RolePolicy
+from cmapi.core.db.models import ChangeRequestRow, JobRow, OperationRow, OperationStepRow
+from cmapi.core.db.repo import fingerprint, utcnow
+from cmapi.core.errors import Problem
+from cmapi.core.identity.claims import Identity
+from cmapi.core.ports import CapacityResult
+from cmapi.routers import operations as api
+from conftest import build_world
+from test_flow import NS, OPAL
+
+STARTER = Identity("sub-opal", "opal", "user", "portal", employee_id="123", roles=frozenset(OPAL["roles"]))
+
+
+@pytest.fixture
+def runtime(monkeypatch):
+    db = create_engine("sqlite://")
+    schema = MetaData()
+    for model in (OperationRow, OperationStepRow):
+        table = model.__table__.to_metadata(schema)
+        for col in table.columns:
+            if isinstance(col.type, JSONB):
+                col.type = JSON()
+    schema.create_all(db)
+    monkeypatch.setattr(engine, "lock_engine", lambda session: None)
+    ctx = SimpleNamespace(operations=engine.Operations.from_integrations({"operations": {"builtin": {"maxConcurrentSteps": 1}}}),
+                          registry=SimpleNamespace(clusters={"CRC": SimpleNamespace(environment="dev")}))
+    with Session(db) as session:
+        yield session, ctx
+    db.dispose()
+
+
+def run_row(op_id="op-one", template="rebuild-verify"):
+    return OperationRow(operation_id=op_id, run_name=op_id, template=template, engine="builtin", phase="Running",
+                        environments=["dev"], parameters={"cluster-id": "CRC", "parallelism": 2},
+                        started_by_sub=STARTER.sub, started_by=STARTER.record())
+
+
+def step_row(op_id, step, phase, item=""):
+    return OperationStepRow(operation_id=op_id, step=step, phase=phase, item=item, cluster_id="", attempts=0,
+                            finished_at=utcnow() if phase == "Succeeded" else None)
+
+
+def job_for(row):
+    return JobRow(kind=engine.STEP_JOB, payload={"operationId": row.operation_id, "step": row.step, "item": row.item})
+
+
+def test_advance_observes_a_cancel_recorded_after_worker_loaded_run(runtime):
+    session, ctx = runtime
+    run = run_row()
+    session.add_all([run, step_row(run.operation_id, "list-folders", "Succeeded")])
+    session.commit()
+    session.refresh(run)  # the worker loaded every column before entering its step function
+    # Database state of the cancel transaction at the instant the worker acquires the lock.
+    session.execute(update(OperationRow).values(cancel_requested_at=utcnow(), cancel_requested_by="opal")
+                    .execution_options(synchronize_session=False))
+    assert run.cancel_requested_at is None
+    engine.advance(session, ctx.operations.builtin)
+    assert run.phase == "Stopped"
+    assert list(session.scalars(select(OperationStepRow.step))) == ["list-folders"]
+
+
+def test_waiting_poll_reserves_a_global_slot_before_execution(runtime, monkeypatch):
+    session, ctx = runtime
+    first, second = run_row(), run_row("op-two")
+    running = step_row(first.operation_id, "list-folders", "Running")
+    waiting = step_row(second.operation_id, "list-folders", "Waiting")
+    session.add_all([first, second, running, waiting])
+    session.flush()
+    handler = Mock(return_value=engine.StepResult.done(items=[]))
+    monkeypatch.setitem(ops.STEPS, (second.template, waiting.step), handler)
+    enqueue = Mock()
+    monkeypatch.setattr(engine, "queue_step", enqueue)
+    engine.run_step(ctx, session, job_for(waiting))
+    handler.assert_not_called()
+    assert waiting.phase == "Waiting" and enqueue.call_args.kwargs["delay"] > 0
+    running.phase, running.finished_at = "Succeeded", utcnow()
+    engine.run_step(ctx, session, job_for(waiting))
+    assert waiting.phase == "Running"
+    handler.assert_not_called()
+    engine.run_step(ctx, session, job_for(waiting))
+    handler.assert_called_once()
+
+
+def test_worker_holds_cluster_steps_to_recorded_scope(runtime, monkeypatch):
+    session, ctx = runtime
+    run = run_row()
+    row = step_row(run.operation_id, "list-folders", "Running")
+    session.add_all([run, row])
+    session.flush()
+    ctx.registry.clusters["CRC"].environment = "rnd"
+    handler = Mock(return_value=engine.StepResult.done(items=[]))
+    monkeypatch.setitem(ops.STEPS, (run.template, row.step), handler)
+    engine.run_step(ctx, session, job_for(row))
+    handler.assert_not_called()
+    assert row.phase == "Failed" and run.phase == "Failed"
+
+
+def test_cancel_report_preserves_template_order_for_unstarted_items(runtime):
+    session, ctx = runtime
+    run = run_row()
+    first = step_row(run.operation_id, "list-folders", "Succeeded")
+    pending = step_row(run.operation_id, "verify-namespace", "Pending", "example")
+    run.started_at = utcnow() - timedelta(minutes=2)
+    first.started_at = run.started_at + timedelta(seconds=1)
+    run.cancel_requested_at, run.cancel_requested_by = utcnow(), "opal"
+    session.add_all([run, first, pending])
+    engine.advance(session, ctx.operations.builtin)
+    assert [entry["step"] for entry in run.report["steps"]] == ["list-folders", "verify-namespace"]
+
+
+def test_step_keys_fit_the_request_column_and_preserve_existing_short_keys():
+    op = run_row("op-20261201-01234567")
+    row = step_row(op.operation_id, "rerender-namespace", "Pending", "CRC/example")
+    sc = engine.StepContext(None, None, op, None, row)
+    assert sc.key == f"{op.operation_id}/{row.step}/{row.item}"
+    row.item = "c" * 63 + "/" + "n" * 63
+    original = sc.key
+    assert len(original) <= ChangeRequestRow.idempotency_key.type.length
+    assert original == sc.key
+    row.item = row.item[:-1] + "x"
+    assert sc.key != original
+
+
+def replay_context(held, monkeypatch):
+    session = Mock()
+    ctx = SimpleNamespace(db=SimpleNamespace(session=lambda: nullcontext(session)),
+                          operations=engine.Operations.from_integrations({}), cfg=SimpleNamespace(roles=RolePolicy()),
+                          registry=SimpleNamespace(clusters={"CRC": SimpleNamespace(environment="dev")}, get=Mock()))
+    monkeypatch.setattr(api, "_full", lambda c, s, row: row)
+    session.scalars.return_value.first.return_value = held
+    return session, ctx
+
+
+def replay_input():
+    body = api.OperationStart(template="rebuild-verify", parameters={"cluster-id": "CRC"})
+    held = run_row()
+    held.idempotency_fingerprint = fingerprint(body.model_dump())
+    return body, held
+
+
+def test_start_reads_the_key_after_acquiring_the_scheduler_lock(monkeypatch):
+    body, held = replay_input()
+    session, ctx = replay_context(held, monkeypatch)
+    locked = Mock()
+    monkeypatch.setattr(api, "lock_engine", locked)
+
+    def lookup(query):
+        locked.assert_called_once_with(session)
+        return SimpleNamespace(first=lambda: held)
+    session.scalars.side_effect = lookup
+    assert api.start(body, key="key", who=STARTER, c=ctx) is held
+
+
+def test_replay_uses_the_stored_visibility_scope(monkeypatch):
+    body, held = replay_input()
+    held.environments = None
+    _, ctx = replay_context(held, monkeypatch)
+    monkeypatch.setattr(api, "lock_engine", lambda session: None)
+    ctx.cfg.roles = RolePolicy({"roles": {"cmapi-operator": {"environments": ["dev"]}}})
+    with pytest.raises(Problem) as denied:
+        api.start(body, key="key", who=STARTER, c=ctx)
+    assert denied.value.status == 403
+
+
+def test_start_checks_permission_before_the_key(test_config, keys, monkeypatch):
+    with build_world(test_config, keys, monkeypatch) as (client, *_):
+        response = client.post("/api/v1/operations", json={"template": "reconcile"},
+                               headers={"Authorization": "Bearer " + keys.token("viewer", roles=["cmapi-viewer"])})
+        assert response.status_code == 403
+
+
+@pytest.mark.parametrize("employee, expected", [(None, "identity-incomplete"), ("123", "approval")])
+def test_delegated_plan_preserves_starter_checks(employee, expected, test_config, keys, monkeypatch):
+    from dataclasses import replace
+    import yaml
+
+    with build_world(test_config, keys, monkeypatch) as (_, ctx, git, *_):
+        monkeypatch.setattr(ctx.pipeline, "auto_paused", lambda session: False)
+        monkeypatch.setattr(ctx.pipeline.capacity, "check", lambda *args, **kwargs: CapacityResult("fits", True, None, {}))
+        files = ctx.pipeline.plan_namespace(STARTER, "CRC", NS, action="create").files
+        path = next(p for p in files if yaml.safe_load(files[p])["kind"] == "ResourceQuota")
+        quota = yaml.safe_load(files[path])
+        quota["spec"]["hard"]["requests.cpu"] = "6"
+        files[path] = yaml.safe_dump(quota)
+        git.branches["main"].update(files)
+        raw = {"environments": {"dev": {"required": 1}}, "autoApproval": {"enabled": True, "policies": [
+            {"name": "client-policy", "requester": {"clients": [engine.WORKFLOWS_CLIENT]}}]}}
+        monkeypatch.setattr(ctx.cfg, "approvals", ApprovalRules(raw))
+        run = run_row(template="tiers-rerender")
+        run.started_by = {**replace(STARTER, employee_id=employee).record(), "roles": list(STARTER.roles)}
+        run.parameters = {"tier": "small", "environments": ["dev"]}
+        row = step_row(run.operation_id, "rerender-namespace", "Running", "CRC/payments-dev")
+        row.inputs = {"clusterId": "CRC", "namespace": NS["namespace"]}
+        sc = engine.StepContext(ctx, Mock(), run, None, row)
+        repo = Mock()
+        repo.open_for.return_value = repo.by_idempotency.return_value = None
+        monkeypatch.setattr(ops, "RequestRepo", lambda session: repo)
+        submit = Mock(return_value=SimpleNamespace(request_id="req-example", status="pending_approval"))
+        monkeypatch.setattr(ctx.pipeline, "submit", submit)
+        if expected == "identity-incomplete":
+            with pytest.raises(Problem) as refused:
+                ops.rerender_namespace(sc)
+            assert refused.value.code == expected
+            submit.assert_not_called()
+        else:
+            ops.rerender_namespace(sc)
+            actor, plan = submit.call_args.args[:2]
+            assert actor.client_id == engine.WORKFLOWS_CLIENT and plan.requester.sub == STARTER.sub
+            assert plan.requester.record()["submittedByClient"] == actor.client_id
+            for decision in (plan.requirement, ctx.pipeline._decide(plan.facts, team_auto_today=1)):
+                assert decision.auto is None and decision.total == 1
+
+
+def test_cancel_takes_the_engine_lock_before_locking_the_run(runtime, monkeypatch):
+    session, ctx = runtime
+    ctx.db = SimpleNamespace(session=lambda: nullcontext(session))
+    ctx.cfg = SimpleNamespace(roles=RolePolicy())
+    run = run_row()
+    session.add_all([run, step_row(run.operation_id, "list-folders", "Running")])
+    session.flush()
+    locks = []
+    monkeypatch.setattr(api, "lock_engine", lambda s: locks.append("engine"))
+    get_row = api._get
+
+    def observe_get(s, operation_id, *, lock=False):
+        if lock:
+            locks.append("row")
+        return get_row(s, operation_id, lock=lock)
+    monkeypatch.setattr(api, "_get", observe_get)
+    monkeypatch.setattr(api, "AuditRepo", Mock())
+    view = api.cancel(run.operation_id, who=STARTER, c=ctx)
+    assert view["cancelRequestedBy"] == STARTER.username
+    assert locks == ["engine", "row"]
+
+
+def test_unavailable_engine_and_unknown_template_remain_distinct(monkeypatch):
+    _, ctx = replay_context(None, monkeypatch)
+    monkeypatch.setattr(api, "lock_engine", lambda s: None)
+    body = api.OperationStart(template="missing")
+    for backend, status, code in (("builtin", 422, "operation-template-unknown"),
+                                  ("tekton", 503, "operations-engine-unavailable")):
+        ctx.operations = engine.Operations.from_integrations({"operations": {"engine": backend}})
+        with pytest.raises(Problem) as refused:
+            api.start(body, key="unused", who=STARTER, c=ctx)
+        assert (refused.value.status, refused.value.code) == (status, code)
+
+
+def test_reconcile_reads_later_gitea_result_pages(monkeypatch):
+    import httpx
+    from cmapi.core.git.gitea import GiteaProvider
+
+    git = GiteaProvider("https://example.test", "org/repo", "")
+    name = "cmapi/CRC/req-later"
+
+    def page(operation, method, path, *, params):
+        number = params.get("page", 1)
+        branch = "main" if number == 1 else name
+        row = ({"name": branch, "commit": {"id": "sha"}} if path.endswith("/branches") else
+               {"number": 5, "head": {"ref": branch, "sha": "sha"}})
+        return httpx.Response(200, headers={"Link": '</more>; rel="next"'} if number == 1 else {}, json=[row])
+
+    monkeypatch.setattr(git, "_call", page)
+    try:
+        assert git.list_branches("cmapi/CRC/") == {name: "sha"}
+        assert [pr.branch for pr in git.list_open("cmapi/CRC/")] == [name]
+    finally:
+        git._client.close()
diff --git a/cmapi/tests/service/test_usage_verdicts_310.py b/cmapi/tests/service/test_usage_verdicts_310.py
--- a/cmapi/tests/service/test_usage_verdicts_310.py
+++ b/cmapi/tests/service/test_usage_verdicts_310.py
@@ -18,7 +18,7 @@
 import conftest                                                           # noqa: E402
 from cmapi.capacity.sweep import VerdictRepo, run_sweep                     # noqa: E402
 from cmapi.capacity.usage import EXPECTED_STEPS, PromUsage                # noqa: E402
-from cmapi.core.db import Database                                         # noqa: E402
+from cmapi.core.db import Database, REQUIRED_REVISION                      # noqa: E402
 from cmapi.core.db.models import AnalysisSweepRow, NamespaceVerdictRow    # noqa: E402
 from cmapi.core.db.repo import JobRepo                                    # noqa: E402
 from test_flow import NS, OLA, auth, run_jobs                             # noqa: E402
@@ -323,7 +323,6 @@
     db = Database(conftest.DB_URL)
     monkeypatch.setattr(db, "schema_version", lambda: "0009")
     try:
-        # Since #21 the code needs 0012 (capacity_snapshots, placement holds); a 0009 schema is still behind, now by three.
-        assert db.schema_status() == "behind: at 0009, needs 0012"
+        assert db.schema_status() == f"behind: at 0009, needs {REQUIRED_REVISION}"
     finally:
         db.engine.dispose()
```

</details>
