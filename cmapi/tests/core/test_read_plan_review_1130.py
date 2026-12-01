"""The third review of #752 (Fable, 2026-11-30): what the full-plan read confirmed without reading it.

    cd cmapi && PYTHONPATH=src:tests/core python -m pytest tests/core/test_read_plan_review_1130.py -q

The renderer writes five kinds, each in the request's namespace. A plan can still hold more: a `:revert` restores the folder
that Git held before the reverted request (jobs/open_pr.py `open_revert`), and a change keeps each ResourceQuota and
LimitRange that it does not own "as Git holds it" (core/render/manifests.py). Both are whatever a person committed.
"""
from __future__ import annotations

from cmapi.core.plan_read import Unreadable, read_plan
from test_read_plan_751 import NAMESPACE, NS, QUOTA, Cluster, folder, served

POLICY = {"apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy", "metadata": {"name": "deny-all", "namespace": NS},
          "spec": {"podSelector": {}}}
OTHER = "payments-prod"
ELSEWHERE = {"apiVersion": "v1", "kind": "ResourceQuota", "metadata": {"name": "team-quota", "namespace": OTHER},
             "spec": {"hard": {"pods": "20"}}}


def no_path(cluster):
    """The reader as jobs/watch_sync.py `_live` gives it: a kind with no path (clients/kube.py RESOURCES) is Unreadable."""
    def get(kind, ns, name):
        if kind == "NetworkPolicy":
            raise Unreadable("'NetworkPolicy'")
        return cluster.get(kind, ns, name)
    return get


def test_a_planned_object_of_a_kind_the_read_cannot_read_is_not_confirmed():
    """A revert's plan restores a NetworkPolicy that a person had committed. Nothing reads it, so the read must not say the
    cluster holds the plan: the same object, removed by a plan, is already a difference (the #752 review's B5)."""
    files = folder(NAMESPACE, QUOTA, POLICY)
    found = read_plan(no_path(served(NAMESPACE, QUOTA)), NS, files)
    assert not found.ok, found.summary()
    assert [(d.object, d.removal) for d in found.differences] == [("NetworkPolicy/deny-all", False)]
    assert "cannot read" in str(found.differences[0])
    # The removal of it was a difference before, and stays one.
    assert not read_plan(no_path(served(NAMESPACE, QUOTA)), NS, folder(NAMESPACE, QUOTA), folder(NAMESPACE, QUOTA, POLICY)).ok


def test_a_planned_object_of_another_kind_that_the_reader_can_read_must_be_there():
    files = folder(NAMESPACE, QUOTA, POLICY)
    missing = read_plan(served(NAMESPACE, QUOTA).get, NS, files)
    assert [str(d) for d in missing.differences] == ["NetworkPolicy/deny-all: plan 'present', live absent"]
    there = read_plan(served(NAMESPACE, QUOTA, POLICY).get, NS, files)
    assert there.ok, there.summary()
    # The note of a confirmation says what was compared and what was only seen.
    assert there.summary() == ("1 Namespace, 1 ResourceQuota and 0 LimitRanges match the plan, "
                               "and 1 object of another kind is present, not compared")


def test_an_object_that_names_another_namespace_is_not_this_requests():
    """A kept ResourceQuota whose file says `namespace: payments-prod` sits in payments-dev's folder. The deliverer applies
    it there, and the read found it there: payments-dev was synced with "1 ResourceQuota" that it does not have."""
    files = folder(NAMESPACE, ELSEWHERE)
    cluster = served(NAMESPACE)
    cluster.put(dict(ELSEWHERE))
    found = read_plan(cluster.get, NS, files)
    assert not found.ok, found.summary()
    assert [str(d) for d in found.differences] == [
        f"ResourceQuota/team-quota metadata.namespace: plan {OTHER!r}, live {NS!r}"]
    # A removal is read in the request's namespace too: the object of the other namespace is not this plan's to wait for.
    gone = read_plan(cluster.get, NS, folder(NAMESPACE), files)
    assert [str(d) for d in gone.differences] == [f"ResourceQuota/team-quota metadata.namespace: plan {OTHER!r}, live {NS!r}"]


def test_the_five_rendered_kinds_in_the_requests_namespace_confirm_as_before():
    files = folder(NAMESPACE, QUOTA)
    found = read_plan(served(NAMESPACE, QUOTA).get, NS, files)
    assert found.ok and found.summary() == "1 Namespace, 1 ResourceQuota and 0 LimitRanges match the plan"
    assert isinstance(Cluster(), Cluster)
