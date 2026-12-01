"""The third review of #750 (Fable, 2026-11-30): deviations that an adoption took with the base approval only.

    cd cmapi && PYTHONPATH=src:tests/service python -m pytest tests/service/test_adoption_review_1130.py -q -W ignore

The owner, 2026-11-26: "adopting a namespace is very easy and promote self services". A plain adoption needs the base
approval, and every real deviation adds the extra approver (the adoption design's D10 and "#746"). The namespace is run 46's
(tests/service/test_adoption_findings_746.py), which needs one approval.

1. A key that only cmapi's renderer writes (system) or only an operator may set (operatorOnly), which the namespace already
   holds and the adoption does not write, was kept in Git with no finding at all: cmapi.net/expires-at starts the expiry
   notices and the delete after grace, cmapi.net/protected protects without namespaces:protect, cmapi.net/beyond-tier reads
   as an approval.
2. Under Flux, a skip-prefix key that `kubectl label` wrote was left out of Git as "stays on the cluster", and Flux removes it.
"""
from __future__ import annotations

import shutil

import pytest
import yaml

from test_adoption_findings_746 import NS, SUPPLIED, _fields, needed, plan, run46_namespace
from test_flow import OPAL, auth

PATH = f"clusters/CRC/namespaces/{NS}/"
BASE_ONLY = [{"group": "approver-platform", "count": 1, "reason": "Adoption of an existing namespace"}]
WITH_FINDINGS = [{"group": "approver-platform", "count": 2,
                  "reason": "Adoption of an existing namespace; Adoption with findings"}]


def judged(p):
    """The findings of a plan but run 46's own, which are on every OpenShift namespace."""
    return sorted(f["rule"] for f in p["findings"] if f["rule"] not in ("skipped-key", "not-adopted"))


def namespace_of(p):
    return yaml.safe_load(p["files"][PATH + "namespace.yaml"])["metadata"]


# --------------------------------------------------------------------------- 1. a key that is cmapi's or an operator's

def test_an_expiry_that_the_namespace_already_carries_adds_the_findings_approver(world):
    """cmapi.net/expires-at is a system key: only Extend and Set expiry write it. Kept by D3, it makes the adopted namespace
    one that expire_check gives notice on and then deletes ("reads each managed Namespace that carries cmapi.net/expires-at",
    jobs/expire_check.py). A person judges that before it is Git's."""
    client, ctx, git, kube, validator, keys = world
    run46_namespace(kube, extra_labels={"cmapi.net/expiry": "managed"})
    kube.objects[("Namespace", "", NS)]["metadata"]["annotations"]["cmapi.net/expires-at"] = "2025-01-01"
    p = plan(client, keys, **SUPPLIED)
    meta = namespace_of(p)
    assert meta["annotations"]["cmapi.net/expires-at"] == "2025-01-01" and meta["labels"]["cmapi.net/expiry"] == "managed", \
        "D3: kept as it is"
    assert judged(p) == ["system-key-held", "system-key-held"], judged(p)
    held = [f["message"] for f in p["findings"] if f["rule"] == "system-key-held"]
    assert any("cmapi.net/expires-at=2025-01-01" in m for m in held) and any("cmapi.net/expiry=managed" in m for m in held), held
    assert p["approval"]["slots"] == WITH_FINDINGS


@pytest.mark.parametrize("label", ["cmapi.net/protected", "do-not-delete"])
def test_a_protection_label_that_the_namespace_already_carries_adds_the_findings_approver(world, label):
    """Only an operator protects (#366; D20: "an operator-only key needs namespaces:protect, as on any change"). A requester
    who labelled the namespace first had it adopted protected, with the base approval."""
    client, ctx, git, kube, validator, keys = world
    run46_namespace(kube, extra_labels={label: "true"})
    p = plan(client, keys, **SUPPLIED)                   # ola: cmapi-requester, no namespaces:protect
    assert namespace_of(p)["labels"][label] == "true", "D3: kept as it is"
    assert judged(p) == ["operator-only-key-held"], judged(p)
    assert label in next(f["message"] for f in p["findings"] if f["rule"] == "operator-only-key-held")
    assert p["approval"]["slots"] == WITH_FINDINGS


def test_an_approval_mark_that_a_quota_already_carries_adds_the_findings_approver(world):
    """D4: "an adopted object gains no annotation that reads as an approval it never had". One that it already has reads the
    same way to the next change (tiers.rendered_overrides)."""
    client, ctx, git, kube, validator, keys = world
    run46_namespace(kube)
    kube.objects[("ResourceQuota", NS, f"{NS}-quota")]["metadata"]["annotations"] = {"cmapi.net/beyond-tier": "requests.cpu"}
    p = plan(client, keys, **SUPPLIED)
    assert judged(p) == ["system-key-held"], judged(p)
    [held] = [f for f in p["findings"] if f["rule"] == "system-key-held"]
    assert held["path"] == PATH + f"resourcequota-{NS}-quota.yaml" and "cmapi.net/beyond-tier" in held["message"], held
    assert p["approval"]["slots"] == WITH_FINDINGS


def test_the_keys_that_the_adoption_writes_itself_are_no_such_finding(world):
    """A namespace that already holds cmapi's own keys with the values the adoption writes has nothing held: D4 writes them."""
    client, ctx, git, kube, validator, keys = world
    run46_namespace(kube, extra_labels={"cmapi.net/cluster-id": "CRC", "cmapi.net/env": "dev", "cmapi.net/tier": "custom"})
    p = plan(client, keys, **SUPPLIED)
    assert judged(p) == [], judged(p)
    assert p["approval"]["slots"] == BASE_ONLY


# --------------------------------------------------------------------------- 2. a deliverer that takes kubectl's fields over

@pytest.fixture
def flux_world(test_config, fresh_db, keys, monkeypatch, tmp_path):
    """The test instance of a site whose deliverer is Flux: adoption.yaml names the managers that kustomize-controller takes
    over before each apply."""
    from conftest import build_world
    d = tmp_path / "config"
    shutil.copytree(test_config, d)
    (d / "adoption.yaml").write_text('skip: {takenOverManagers: ["kubectl*", before-first-apply, kustomize-controller]}\n')
    with build_world(d, keys, monkeypatch) as w:
        yield w


def _enforce_by(kube, manager):
    key = "pod-security.kubernetes.io/enforce"
    meta = kube.objects[("Namespace", "", NS)]["metadata"]
    meta["labels"][key] = "privileged"
    meta["managedFields"].append({"manager": manager, "operation": "Update", "fieldsV1": _fields([key])})
    return key


def test_under_flux_a_key_that_kubectl_label_wrote_stays_in_git_and_is_judged(flux_world):
    """kustomize-controller takes over the fields of every manager whose name starts with "kubectl", Apply or Update, before
    it applies (fluxcd/kustomize-controller internal/controller/kustomization_controller.go: `Name: "kubectl"`; fluxcd/pkg
    ssa/patch.go matchFieldManager: `strings.HasPrefix(entry.Manager, manager.Name)`), and its server-side apply then removes
    what Git leaves out. `oc label namespace x pod-security.kubernetes.io/enforce=privileged` is such a key."""
    client, ctx, git, kube, validator, keys = flux_world
    run46_namespace(kube)
    key = _enforce_by(kube, "kubectl-label")
    p = plan(client, keys, **SUPPLIED)
    assert namespace_of(p)["labels"][key] == "privileged", "kept in Git, so Flux's apply keeps it on the cluster"
    kept = [f["message"] for f in p["findings"] if f["rule"] == "skipped-key-kept"]
    assert any(key in m and "kubectl-label" in m and "stays on the cluster" not in m for m in kept), kept
    assert needed(p) == 2


def test_under_argo_cd_the_same_key_is_left_out_as_before(world):
    """The default: Argo CD's migration takes over kubectl-client-side-apply only, so a kubectl-label key keeps its owner."""
    client, ctx, git, kube, validator, keys = world
    run46_namespace(kube)
    key = _enforce_by(kube, "kubectl-label")
    p = plan(client, keys, **SUPPLIED)
    assert key not in namespace_of(p)["labels"]
    assert judged(p) == [] and p["approval"]["slots"] == BASE_ONLY


def test_a_manager_list_that_is_not_one_stops_the_start():
    from cmapi.core.adoption import AdoptionSettings
    with pytest.raises(ValueError, match="skip.takenOverManagers"):
        AdoptionSettings.parse({"skip": {"takenOverManagers": "kubectl*"}}, {"dev"})
    assert AdoptionSettings.parse({"skip": {"takenOverManagers": ["kubectl*"]}}, {"dev"}).taken_over == ("kubectl*",)
    assert AdoptionSettings.parse({}, {"dev"}).taken_over == ()
    assert auth and OPAL
