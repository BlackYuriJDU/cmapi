"""#754: the objects a plan removes, per object (kind, namespace and name) across the previous and the new folder, not per
file. Apply mode's prune deletes these (core/sync.py ApplyDelivery.prune_objects) and the full-plan read requires them
absent (read_plan), so both take them from one function.

    cd examples && PYTHONPATH=src python -m pytest tests/test_removed_objects_754.py -q
"""
from __future__ import annotations

import yaml

from cmapi.core.plan_read import read_plan, removed_objects

NS = "payments-dev"
BASE = f"clusters/CRC/namespaces/{NS}/"
NAMESPACE = {"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": NS}}
TOKEN_ISSUER = {"apiVersion": "rbac.authorization.k8s.io/v1", "kind": "RoleBinding",
                "metadata": {"name": "cmapi-token-issuer", "namespace": NS}}
LEGACY = {"apiVersion": "rbac.authorization.k8s.io/v1", "kind": "RoleBinding", "metadata": {"name": "legacy-view", "namespace": NS}}
KEPT_SA = {"apiVersion": "v1", "kind": "ServiceAccount", "metadata": {"name": "kept", "namespace": NS}}
GONE_SA = {"apiVersion": "v1", "kind": "ServiceAccount", "metadata": {"name": "gone"}}       # no namespace: the request's


def dump(*docs):
    return yaml.safe_dump_all(list(docs), sort_keys=False)


def test_an_object_dropped_from_a_file_that_stays_is_removed_and_the_one_it_keeps_is_not():
    previous = {BASE + "namespace.yaml": dump(NAMESPACE), BASE + "token-issuer-rolebinding.yaml": dump(TOKEN_ISSUER, LEGACY),
                BASE + "serviceaccounts.yaml": dump(GONE_SA, KEPT_SA)}
    files = {BASE + "namespace.yaml": dump(NAMESPACE), BASE + "token-issuer-rolebinding.yaml": dump(TOKEN_ISSUER),
             BASE + "serviceaccounts.yaml": dump(KEPT_SA)}
    assert removed_objects(NS, files, previous) == [("ServiceAccount", NS, "gone"), ("RoleBinding", NS, "legacy-view")]


def test_an_object_moved_to_another_file_is_not_removed_and_a_removed_file_still_is():
    previous = {BASE + "resourcequota.yaml": dump({"kind": "ResourceQuota", "metadata": {"name": f"{NS}-quota", "namespace": NS}}),
                BASE + "legacy.yaml": dump(LEGACY)}
    files = {BASE + "resourcequota.yaml": None, BASE + "legacy.yaml": None,
             BASE + f"resourcequota-{NS}-quota.yaml": dump({"kind": "ResourceQuota", "metadata": {"name": f"{NS}-quota"}})}
    assert removed_objects(NS, files, previous) == [("RoleBinding", NS, "legacy-view")]


def test_the_namespace_an_unnamed_document_and_a_file_that_is_not_yaml_are_never_removed():
    previous = {BASE + "namespace.yaml": dump(NAMESPACE, LEGACY), BASE + "kustomization.yaml": "resources: [namespace.yaml]\n",
                BASE + "notes.txt": dump(KEPT_SA)}
    assert removed_objects(NS, {}, previous) == [("RoleBinding", NS, "legacy-view")]
    assert removed_objects(NS, {}, None) == []


def test_the_read_requires_absent_exactly_the_objects_the_prune_deletes():
    previous = {BASE + "namespace.yaml": dump(NAMESPACE), BASE + "token-issuer-rolebinding.yaml": dump(TOKEN_ISSUER, LEGACY),
                BASE + "serviceaccounts.yaml": dump(GONE_SA, KEPT_SA)}
    files = {BASE + "namespace.yaml": dump(NAMESPACE), BASE + "token-issuer-rolebinding.yaml": dump(TOKEN_ISSUER),
             BASE + "serviceaccounts.yaml": dump(KEPT_SA)}
    everything = {("Namespace", None, NS): NAMESPACE, ("RoleBinding", NS, "cmapi-token-issuer"): TOKEN_ISSUER,
                  ("RoleBinding", NS, "legacy-view"): LEGACY, ("ServiceAccount", NS, "kept"): KEPT_SA,
                  ("ServiceAccount", NS, "gone"): GONE_SA}
    found = read_plan(lambda kind, ns, name: everything.get((kind, ns, name)), NS, files, previous)
    assert [d.object for d in found.differences if d.removal] == ["ServiceAccount/gone", "RoleBinding/legacy-view"]
    pruned = {k: v for k, v in everything.items() if k not in removed_objects(NS, files, previous)}
    assert read_plan(lambda kind, ns, name: pruned.get((kind, ns, name)), NS, files, previous).ok


def test_removals_distinguish_kind_and_namespace_and_deduplicate_across_files():
    other_ns = {**KEPT_SA, "metadata": {"name": "kept", "namespace": "other-team"}}
    other_kind = {**TOKEN_ISSUER, "metadata": KEPT_SA["metadata"]}
    previous = {"one.yaml": dump(KEPT_SA, other_ns, other_kind), "two.yaml": dump(other_ns, other_kind)}
    files = {"three.yaml": dump(KEPT_SA)}
    assert removed_objects(NS, files, previous) == [("ServiceAccount", "other-team", "kept"), ("RoleBinding", NS, "kept")]


def test_removals_use_exact_case_and_preserve_objects_across_versions_of_the_same_group():
    renamed = {**LEGACY, "metadata": {**LEGACY["metadata"], "name": "Legacy-view"}}
    new_version = {**TOKEN_ISSUER, "apiVersion": "rbac.authorization.k8s.io/v1beta1"}
    previous = {"one.yaml": dump(LEGACY, TOKEN_ISSUER, GONE_SA)}
    files = {"two.yaml": dump(renamed, new_version, {**GONE_SA, "kind": "serviceaccount"})}
    assert removed_objects(NS, files, previous) == [("RoleBinding", NS, "legacy-view"), ("ServiceAccount", NS, "gone")]
