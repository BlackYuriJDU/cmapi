"""The third review of #752 (Fable, 2026-11-30): two waits of the delivery jobs that ended as failures.

    cd cmapi && PYTHONPATH=src:tests/service python -m pytest tests/service/test_delivery_review_1130.py -q -W ignore

1. apply mode, a `:retry` of an apply that had not finished. The route sends the job a new clock (`payload.since`,
   routers/requests.py), as it does to watch_sync, and jobs/apply.py never read it: the wait was measured from the first
   apply_started, so a retry made after syncTimeout had one read, and "refused" the first time that read was not yet the plan.
2. argocd mode, an answer of the cluster that is not JSON (BadResponse, #419) on the read of the Application. watch_sync
   waited on a cluster that does not answer (ClusterUnreachable) and on an error answer (KubeError), and let this one raise:
   five failed attempts (200 s of backoff), then sync_failed, where the other two wait for syncTimeout.
"""
from __future__ import annotations

import importlib
from dataclasses import replace

from sqlalchemy import text

from cmapi.core.clients.kube import BadResponse
from cmapi.core.db.repo import JobRepo
from cmapi.jobs import HANDLERS
from test_flow import NS, OLA, auth
from test_git_layer import drive, layer  # noqa: F401  (the fixture: a real repository and the stub platform)
from test_review_d_delivery import run_until_merged, status


def test_a_retried_apply_waits_on_its_own_clock(layer, monkeypatch):  # noqa: F811
    w = layer
    apply_mod = importlib.import_module("cmapi.jobs.apply")
    real = apply_mod.confirmed_by_read
    monkeypatch.setattr(apply_mod, "confirmed_by_read", lambda *a, **k: (False, "the reader has not seen the apply yet"))
    kept = w.ctx.delivery
    w.ctx.delivery = replace(kept, sync_timeout_seconds=0)        # the first apply is never confirmed, and times out
    rid = w.create()
    drive(w.ctx)
    assert w.view(rid)["status"] == "sync_failed" and "apply_started" in w.events(rid)
    # The operator comes back two hours later, with the usual 30 minutes to wait.
    w.ctx.delivery = replace(kept, sync_timeout_seconds=1800)
    with w.ctx.db.session() as s:
        s.execute(text("update request_events set at = at - interval '2 hours' where request_id = :r"), {"r": rid})
    answers = []

    def once_not_yet(*a, **k):
        answers.append(1)
        return (False, "the reader has not seen the apply yet") if len(answers) == 1 else real(*a, **k)

    monkeypatch.setattr(apply_mod, "confirmed_by_read", once_not_yet)
    assert w.retry(rid).status_code == 200
    ran = drive(w.ctx)
    v = w.view(rid)
    assert v["status"] == "synced", (v["status"], ran, [(e["event"], e["note"]) for e in v["events"]][-4:])
    assert len(answers) >= 2, "the retry read again after its first read was not the plan yet"
    assert "refused" not in w.events(rid)


class NotJson:
    """A reader whose answer for the Application is a proxy's page, not JSON."""

    cluster_id = "CRC"

    def get(self, path, params=None):
        raise BadResponse(path, 200, "not JSON (text/html)")


def test_argocd_an_answer_that_is_not_json_is_a_wait(world):
    client, ctx, git, kube, validator, keys = world
    rid = client.post("/api/v1/clusters/CRC/namespaces", json=NS, headers=auth(keys, "ola", **OLA)).json()["requestId"]
    assert run_until_merged(ctx) == "watch_sync"
    ctx.delivery = type(ctx.delivery)(**{**ctx.delivery.__dict__, "mode": "argocd"})
    ctx.registry.clusters["CRC"].client = NotJson()
    with ctx.db.session() as s:
        job = JobRepo(s).claim("t")
        assert job.kind == "watch_sync"
        jid = job.job_id
    with ctx.db.session() as s:
        job = s.get(type(job), jid)
        HANDLERS["watch_sync"](ctx, s, job)           # a wait, as for a cluster that does not answer: never a raise
        assert job.done_at is None and "not JSON" in (job.last_error or ""), job.last_error
        assert job.attempts == 0, "waiting is not a failure"
    assert status(client, keys, rid)["status"] == "merged"
