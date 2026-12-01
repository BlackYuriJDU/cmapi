# Review of cmapi PR #784 at d7f6c605

The delivery test exercises both production state guards and detects their wholesale removal. The audit test verifies the contents and timing of the two successful decisions it makes. Three coverage gaps weaken the broader story claims. All findings below concern the added test file. Line numbers refer to the pristine PR head.

## Findings

1. **Medium — extra writes can escape the audit assertions.** `cmapi/tests/service/test_decisions_story_18.py:37` filters on the very action being tested. At lines 66, 74, 90 and 106, a stray event named `decision.denied` or `decision.extra` is invisible. A refused call could also enqueue a notification or append a requester-visible event while preserving the status at line 67. The fix takes a baseline after submission (submission legitimately writes `namespace.create`), checks that each successful call appends exactly one audit row and preserves the previous rows, and compares the request, request-event, approval, audit and job rows across the refusal batches.
2. **Medium — an accepted approval that leaves a request pending has no audit coverage.** `cmapi/tests/service/test_decisions_story_18.py:48` creates a one-approval request. Moving the audit write at `cmapi/src/cmapi/routers/requests.py:162` inside the following `if met` would preserve every result checked at lines 73–83 while losing the first review of a two-approval request. The fix submits a namespace matching the existing `critical-*` rule, casts the first vote, and inspects its audit row while the request is still pending.
3. **Medium — setup can conceal a premature push for a rejected request.** `cmapi/tests/service/test_decisions_story_18.py:147` runs the rejected push job. Line 148 then creates **or adopts** the same branch. If the rejected job pushed before marking itself done, without queuing a PR, the hand push would adopt its work. The completed-job counts at line 155 and the push baseline at line 158 would both look correct. The fix checks the worker ran exactly the queued job and that the only recorded push still belongs to the pending-request setup, before touching the rejected branch.

## What the PR head establishes

**Audit fields.** Lines 69–83 and 85–98 check subject, username, client, action, comment and exact request ID. Two reads of the PostgreSQL clock bracket each call, and the request ID resolves to the expected environment. The approval has exactly one ledger row with its group, comment and timestamp. The rejection has a requester-visible event. Lines 50–67 cover missing role, ineligible approver, blank rejection comment and wrong environment. Lines 102–106 cover repeated decisions on terminal requests. The original no-write checks have the limits in finding 1.

**Handoff for #779 and #780.** Neither bug is asserted as required behavior. Line 52 tries the wrong group only on `:approve`. The successful rejections at lines 87 and 142 use Amy, whose platform group is eligible. The wrong-environment reject at line 59 also carries the platform group. For #779, the missing case belongs beside line 52: Opal rejecting a pending request with a valid comment, followed by a refusal and unchanged stored state. For #780, lines 78–83 query only the approved request's ledger. The reject block at lines 89–98 checks audit, environment and request history and makes no assertion about a reject ledger row. Add the new ledger contract there. The current reject handler at `cmapi/src/cmapi/routers/requests.py:188` checks the environment, transitions the request and records the audit event without checking the approving group or recording a ledger entry.

**Delivery.** `cmapi/tests/service/test_flow.py:24` claims real job rows and dispatches through the worker's `HANDLERS` mapping. Both `cmapi/src/cmapi/jobs/push_branch.py:26` and `cmapi/src/cmapi/jobs/open_pr.py:26` read persisted request state. The host double at `cmapi/tests/service/conftest.py:212` implements branch creation and adoption. Its PR method at line 240 accepts a matching head. The hand push at test line 135 supplies that head, so the fallback at `open_pr.py:37` cannot explain the empty PR list. Removing the state check permits a PR to be created before the lifecycle transition is attempted at line 50. Even a subsequently closed PR remains visible in the fake host's PR dictionary. Test lines 157–165 demonstrate successful delivery through the same handlers, with one new control branch push, one merged PR and a synced request.

**Isolation and timing.** Neither story test sleeps or polls for an assertion. The queue runs synchronously. The function-scoped `fresh_db` fixture truncates and resets the relevant tables before each test (`cmapi/tests/service/conftest.py:495`), and `build_world` creates fresh host, cluster and validator doubles (line 516). The fixture waits for initial cache readiness and stops the registry on teardown. Imported identities and namespace defaults are read as inputs, and the temporary role policy is restored in a `finally` block. I found no dependency on another test's execution or durable mutation of another file's fixture state in the prescribed serial runs.

## Verification

The sandbox denied TCP access to the specified PostgreSQL server at 127.0.0.1 port 55432. The patched file collected three tests. With the migration retry wait set to zero, pytest reported three fixture setup errors, all with `Operation not permitted`. No service test reached its assertions, so an end-to-end before/after pass is unverified. The following checks ran locally with isolated inputs.

| Check | Observed outcome |
| --- | --- |
| Author's push-guard mutant, independently exercised | Ran the production handler with its real branch rendering and the suite's FakeGit, supplying the request through a session double and recording enqueues. For a pending request, the stock guard produced zero pushes and zero follow-ups. Disabling just the guard produced one push and one follow-up. The original assertion at line 133 rejects that push. The supplied `mutants2.out` independently records the same failure in pytest. |
| Rejected early push | Added a rejected-only push inside the skip path in an in-memory copy of the handler. The stock and mutated handlers both finished the job with zero follow-ups. Stock left zero pushes and the hand push returned `created`. The mutation left one early push and the hand push returned `adopted`. The eventual push lists have the same contents. The patched assertion distinguishes them before setup can adopt. |
| Audit rows with unexpected actions | Exercised the head and patched SQLAlchemy queries against an isolated SQLite audit table. After a submission baseline, an extra `decision.denied` row left the head query empty but changed the patched snapshot. A single correct approval passed both checks. Adding `decision.extra` still yielded exactly one match on head and raised an assertion in the patched cardinality check. |
| First approval of two | Ran the approve handler and real audit writer with a controlled ledger result and a session recording inserts. Stock added one audit row for either ledger outcome. Moving the writer inside `if met` produced zero rows for a partial approval and one for the final approval. The patched partial-approval case requires one new row for the former outcome. |

The Tokensave server reported a different checkout, a default-branch fallback and 30 stale files. Source references above were verified against the supplied snapshots. The patch applies cleanly to the pristine head, and the only changed file under `export/` is the story test.

## Full test fix

The same unified diff is supplied separately in [codex-fix.diff](codex-fix.diff).

```diff
--- a/cmapi/tests/service/test_decisions_story_18.py
+++ b/cmapi/tests/service/test_decisions_story_18.py
@@ -11,7 +11,7 @@
 from sqlalchemy import select, text
 
 from cmapi.core.authz import RolePolicy
-from cmapi.core.db.models import ApprovalRow, AuditEventRow, ChangeRequestRow
+from cmapi.core.db.models import ApprovalRow, AuditEventRow, ChangeRequestRow, JobRow, RequestEventRow
 from cmapi.core.db.repo import JobRepo, RequestRepo
 from cmapi.core.git.workspace import request_branch
 from cmapi.jobs.delivery import branch_request
@@ -32,13 +32,25 @@
         return s.execute(text("SELECT clock_timestamp()")).scalar_one()
 
 
-def decisions(ctx) -> list[AuditEventRow]:
+def stored_rows(ctx, model):
+    table = model.__table__
     with ctx.db.session() as s:
-        rows = list(s.scalars(select(AuditEventRow).where(AuditEventRow.action.like("request.%")).order_by(AuditEventRow.id)))
-        s.expunge_all()
-        return rows
+        return s.execute(select(table).order_by(*table.primary_key.columns)).all()
 
 
+def decision_state(ctx):
+    # A refusal must leave the request, both histories, the ledger and the queue as they were.
+    return {model.__tablename__: stored_rows(ctx, model) for model in
+            (ChangeRequestRow, RequestEventRow, ApprovalRow, AuditEventRow, JobRow)}
+
+
+def next_audit_event(ctx, previous):
+    current = stored_rows(ctx, AuditEventRow)
+    assert len(current) == len(previous) + 1
+    assert current[:-1] == previous
+    return current[-1]
+
+
 def status(client, keys, rid: str) -> str:
     return client.get(f"/api/v1/requests/{rid}", headers=auth(keys, "ola", **OLA)).json()["status"]
 
@@ -48,6 +60,7 @@
     approved, rejected = pending(client, keys, "payments-batch"), pending(client, keys, "payments-batch-2")
 
     # Refused decisions first: none of them may leave an audit event or change the request.
+    initial = decision_state(ctx)
     no_role = client.post(f"/api/v1/requests/{approved}:approve", json={}, headers=auth(keys, "ola", **OLA))
     not_eligible = client.post(f"/api/v1/requests/{approved}:approve", json={}, headers=auth(keys, "opal", **OPAL))
     no_comment = client.post(f"/api/v1/requests/{rejected}:reject", json={"comment": " "}, headers=auth(keys, "amy", **AMY))
@@ -63,7 +76,7 @@
         (no_role.text, not_eligible.text)
     assert no_comment.status_code == 422, no_comment.text
     assert [(r.status_code, r.json()["code"]) for r in other_env] == [(403, "environment-forbidden")] * 2, [r.text for r in other_env]
-    assert decisions(ctx) == []
+    assert decision_state(ctx) == initial
     assert (status(client, keys, approved), status(client, keys, rejected)) == ("pending_approval", "pending_approval")
 
     # The approval: one audit event, inside the call's time, and the approvals row with the group it counted for.
@@ -71,7 +84,7 @@
     r = client.post(f"/api/v1/requests/{approved}:approve", json={"comment": "sizing reviewed"}, headers=auth(keys, "amy", **AMY))
     after = db_clock(ctx)
     assert r.status_code == 200 and r.json()["status"] == "approved", r.text
-    [a] = decisions(ctx)
+    a = next_audit_event(ctx, initial["audit_events"])
     assert (a.actor_sub, a.actor_username, a.actor_client, a.action, a.target, a.detail) == \
         ("sub-amy", "amy", "cmapi-portal", "request.approve", approved, {"comment": "sizing reviewed"})
     assert before <= a.at <= after, (before, a.at, after)
@@ -87,7 +100,7 @@
     r = client.post(f"/api/v1/requests/{rejected}:reject", json={"comment": "Use the medium tier"}, headers=auth(keys, "amy", **AMY))
     after = db_clock(ctx)
     assert r.status_code == 200 and r.json()["status"] == "rejected", r.text
-    [_, b] = decisions(ctx)
+    b = next_audit_event(ctx, [*initial["audit_events"], a])
     assert (b.actor_sub, b.actor_username, b.actor_client, b.action, b.target, b.detail) == \
         ("sub-amy", "amy", "cmapi-portal", "request.reject", rejected, {"comment": "Use the medium tier"})
     assert before <= b.at <= after, (before, b.at, after)
@@ -100,12 +113,27 @@
     assert [(e["event"], e["by"]) for e in events][1:3] == [("approval", "amy"), ("approved", "amy")], events
 
     # A decision on a request that is no longer pending is refused, and is not recorded either.
+    decided = decision_state(ctx)
     again = [client.post(f"/api/v1/requests/{approved}:approve", json={}, headers=auth(keys, "amy", **AMY)),
              client.post(f"/api/v1/requests/{rejected}:reject", json={"comment": "again"}, headers=auth(keys, "amy", **AMY))]
     assert [(r.status_code, r.json()["code"]) for r in again] == [(409, "not-pending")] * 2, [r.text for r in again]
-    assert len(decisions(ctx)) == 2
+    assert decision_state(ctx) == decided
 
 
+def test_an_approval_is_audited_while_another_approval_is_still_needed(world):
+    client, ctx, _, _, _, keys = world
+    rid = pending(client, keys, "critical-payments")
+    previous = stored_rows(ctx, AuditEventRow)
+    before = db_clock(ctx)
+    r = client.post(f"/api/v1/requests/{rid}:approve", json={"comment": "first review"}, headers=auth(keys, "pat", **AMY))
+    after = db_clock(ctx)
+    assert r.status_code == 200 and r.json()["status"] == "pending_approval", r.text
+    event = next_audit_event(ctx, previous)
+    assert (event.actor_sub, event.actor_username, event.actor_client, event.action, event.target, event.detail) == (
+        "sub-pat", "pat", "cmapi-portal", "request.approve", rid, {"comment": "first review"})
+    assert before <= event.at <= after
+
+
 def queue(ctx, kind: str, rid: str, payload: dict | None = None) -> None:
     with ctx.db.session() as s:
         assert JobRepo(s).enqueue(kind, request_id=rid, cluster_id="CRC", payload=payload) is not None
@@ -144,7 +172,8 @@
     ran = run_jobs(ctx)
     assert "push_branch" not in ran and "open_pr" not in ran, ran
     queue(ctx, "push_branch", refused)
-    run_jobs(ctx)
+    assert run_jobs(ctx) == ["push_branch"]
+    assert git.pushes == [request_branch("CRC", waiting)]
     head = push_by_hand(ctx, git, refused)
     queue(ctx, "open_pr", refused, head)
     run_jobs(ctx)
```
