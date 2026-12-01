"""#753 B4: the read that confirms a delivery reads every object live, from the API server, and never from the watch cache.

The owner's decision, 2026-12-01: "always read live". Before it, jobs/watch_sync.py `_live` took a watch-cache hit as the
live object (D2: "The read goes to the watch cache first, then to the reader directly"). A watch that has missed an event
keeps serving the old object until its next relist (WatchCache.RELIST_SECONDS, 30 minutes), so a cache that still held the
plan confirmed a cluster that no longer matched it. A GET with no resourceVersion is "Most Recent": "The returned data must
be consistent" (Kubernetes, API concepts, "Semantics for get and list").

Each test lists the cache once the plan is delivered, then changes the cluster with the fake's watch silent, as a watch that
missed the event leaves it: the cache holds the plan and the cluster does not.

    cd cmapi && PYTHONPATH=src:tests/service python -m pytest tests/service/test_live_confirming_read_753.py -q -W ignore
"""
from __future__ import annotations

import json
from importlib import import_module
from typing import Callable

import pytest
import yaml
from sqlalchemy import text

from cmapi.core.clients.kube import BadResponse, ClusterUnreachable, KubeError
from test_flow import NS, OLA, auth, run_jobs
from test_gitops_delivery_751 import PATH, deliver, merged, notes
from test_review_d_delivery import status
from test_second_pass import _merged_with_app, app

watch_sync = import_module("cmapi.jobs.watch_sync")   # cmapi.jobs.watch_sync is also the handler's name

QUOTA = ("ResourceQuota", "payments-dev", "payments-dev-quota")
CPU = ("LimitRange", "payments-dev", "payments-dev-limits-cpu")
NAMESPACE = ("Namespace", "", "payments-dev")
LEGACY = {"apiVersion": "v1", "kind": "LimitRange", "metadata": {"name": "payments-dev-legacy", "namespace": "payments-dev"},
          "spec": {"limits": [{"type": "Container", "max": {"cpu": "1"}}]}}


def stale_cache(monkeypatch, ctx, drift: Callable[[], None]) -> None:
    """At the confirming read: the first time, the cache lists the cluster as delivered, then `drift` changes the cluster and
    the silent watch tells the cache nothing. `drift` runs before every later read too, so a deliverer that writes again (apply
    mode's next attempt) does not end the difference. Every confirming read, in every mode, takes the cluster's reader through
    watch_sync._reader_cache."""
    real, listed = watch_sync._reader_cache, []

    def stale(ctx_, cluster_id):
        cache = real(ctx_, cluster_id)
        if not listed:
            for kind in cache.kinds:
                cache._list(kind)
            listed.append(cluster_id)
        drift()
        return cache

    monkeypatch.setattr(watch_sync, "_reader_cache", stale)


def relabelled(kube, key: str, value: str) -> Callable[[], None]:
    """The Namespace with one label changed, as a new object: the fake's list hands the cache the same dicts it keeps, so a
    change in place would reach the cache too."""
    def drift():
        live = kube.objects[NAMESPACE]
        labels = {**live["metadata"]["labels"], key: value}
        kube.objects[NAMESPACE] = {**live, "metadata": {**live["metadata"], "labels": labels}}
    return drift


def cached(ctx, kind: str, ns: str, name: str):
    return ctx.registry.cache("CRC").get(kind, ns or None, name)


# --------------------------------------------------------------------------- a stale hit confirms nothing, in each mode

def test_gitops_a_cached_limitrange_that_is_gone_live_does_not_confirm(world, monkeypatch):
    client, ctx, git, kube, validator, keys = world
    rid = merged(client, ctx, keys)
    deliver(git, kube)
    stale_cache(monkeypatch, ctx, lambda: kube.objects.pop(CPU, None))
    run_jobs(ctx, limit=3)
    assert cached(ctx, *CPU) is not None, "the cache must still hold the LimitRange, or the test proves nothing"
    v = status(client, keys, rid)
    assert v["status"] == "merged", notes(v)[-2:]
    assert "LimitRange/payments-dev-limits-cpu: plan 'present', live absent" in notes(v, "sync_wait")[-1], notes(v)[-1]


def test_argocd_a_cached_namespace_label_that_changed_live_does_not_confirm(world, monkeypatch):
    client, ctx, git, kube, validator, keys = world
    rid, res = _merged_with_app(client, ctx, git, kube, keys)
    kube.get = lambda path, params=None: app(git.heads["main"], resources=res)
    stale_cache(monkeypatch, ctx, relabelled(kube, "cmapi.net/team", "someone-else"))
    run_jobs(ctx, limit=3)
    assert cached(ctx, *NAMESPACE)["metadata"]["labels"]["cmapi.net/team"] == "payments", "the cache must hold the plan's label"
    v = status(client, keys, rid)
    assert v["status"] == "merged", notes(v)[-2:]
    want = "Namespace/payments-dev label cmapi.net/team: plan 'payments', live 'someone-else'"
    assert want in notes(v, "sync_wait")[-1], notes(v)[-1]


def test_apply_a_cached_quota_that_is_gone_live_does_not_confirm(world, monkeypatch):
    client, ctx, git, kube, validator, keys = world
    stale_cache(monkeypatch, ctx, lambda: kube.objects.pop(QUOTA, None))
    rid = client.post("/api/v1/clusters/CRC/namespaces", json=NS, headers=auth(keys, "ola", **OLA)).json()["requestId"]
    run_jobs(ctx, limit=6)
    assert cached(ctx, *QUOTA) is not None, "the cache must still hold the quota, or the test proves nothing"
    v = status(client, keys, rid)
    assert v["status"] == "pr_open", notes(v)[-2:]
    assert "ResourceQuota/payments-dev-quota: plan 'present', live absent" in notes(v, "sync_wait")[-1], notes(v)[-1]
    assert "applied" not in [e["event"] for e in v["events"]]


def test_gitops_a_removed_object_still_cached_is_confirmed_gone_by_the_live_read(world, monkeypatch):
    """The other direction: an object the plan removes, gone from the cluster, is absent though the cache still holds it.
    Before, a stale hit kept the request waiting until the next relist, and in awaiting_prune past syncTimeout."""
    client, ctx, git, kube, validator, keys = world
    rid = merged(client, ctx, keys)
    with ctx.db.session() as s:
        s.execute(text("update change_requests set plan = jsonb_set(plan, '{prev}', cast(:prev as jsonb)) where request_id = :r"),
                  {"prev": json.dumps({PATH + "limitrange-payments-dev-legacy.yaml": yaml.safe_dump(LEGACY)}), "r": rid})
    kube.apply(json.loads(json.dumps(LEGACY)))
    deliver(git, kube)
    stale_cache(monkeypatch, ctx, lambda: kube.objects.pop(("LimitRange", "payments-dev", "payments-dev-legacy"), None))
    run_jobs(ctx)
    assert cached(ctx, "LimitRange", "payments-dev", "payments-dev-legacy") is not None, "the cache must still hold it"
    v = status(client, keys, rid)
    assert v["status"] == "synced", notes(v)[-2:]


def test_the_cache_is_not_consulted_by_the_confirming_read(world, monkeypatch):
    """The cache stays for the drift view, the lists and capacity; the confirming read alone goes around it."""
    client, ctx, git, kube, validator, keys = world
    rid = merged(client, ctx, keys)
    deliver(git, kube)
    cache = ctx.registry.cache("CRC")
    monkeypatch.setattr(cache, "get", lambda *a: pytest.fail(f"the confirming read consulted the watch cache for {a}"))
    run_jobs(ctx)
    v = status(client, keys, rid)
    assert v["status"] == "synced", notes(v)[-2:]


# --------------------------------------------------------------------------- one object that cannot be read

@pytest.mark.parametrize("error", [KubeError(403, "/api/v1/namespaces/payments-dev/limitranges/payments-dev-limits-cpu", "forbidden"),
                                   KubeError(500, "/api/v1/namespaces/payments-dev/limitranges/payments-dev-limits-cpu", "etcd"),
                                   BadResponse("/api/v1/namespaces/payments-dev/limitranges/payments-dev-limits-cpu", 200,
                                               "not JSON (text/html)")],
                         ids=["forbidden", "server-error", "not-json"])
def test_one_object_that_cannot_be_read_is_a_named_difference_though_the_cache_holds_it(world, monkeypatch, error):
    """Unreadable (core/plan_read.py): a difference that names the object and the error, never an absence and never a match,
    and the request waits. Before, the cache's copy answered and the error was never seen."""
    client, ctx, git, kube, validator, keys = world
    rid = merged(client, ctx, keys)
    deliver(git, kube)
    real = kube.get_object

    def cpu_fails(kind, namespace, name):
        if (kind, namespace, name) == CPU:
            raise error
        return real(kind, namespace, name)

    stale_cache(monkeypatch, ctx, lambda: setattr(kube, "get_object", cpu_fails))
    run_jobs(ctx, limit=3)
    assert cached(ctx, *CPU) is not None
    v = status(client, keys, rid)
    assert v["status"] == "merged", notes(v)[-2:]
    assert "LimitRange/payments-dev-limits-cpu: plan 'readable', live 'cannot read: " in notes(v, "sync_wait")[-1], notes(v)[-1]


def test_a_cluster_that_cannot_be_read_is_a_wait_though_the_cache_holds_the_plan(world, monkeypatch):
    """ClusterUnreachable is not one object's error: it propagates out of read_plan and watch_sync waits on it."""
    client, ctx, git, kube, validator, keys = world
    rid = merged(client, ctx, keys)
    deliver(git, kube)

    def down(kind, namespace, name):
        raise ClusterUnreachable("CRC: ConnectError: connection refused")

    stale_cache(monkeypatch, ctx, lambda: setattr(kube, "get_object", down))
    run_jobs(ctx, limit=3)
    v = status(client, keys, rid)
    assert v["status"] == "merged", notes(v)[-2:]
    assert "connection refused" in notes(v, "sync_wait")[-1], notes(v)[-1]
