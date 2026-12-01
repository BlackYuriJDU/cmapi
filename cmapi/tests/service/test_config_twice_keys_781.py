"""#781: a key written twice in one mapping of any config file stops the start, with the file and the line.

YAML 1.2.2, 3.2.1.1, requires that "each of the keys is unique" (https://yaml.org/spec/1.2.2/#3211-nodes), and PyYAML 6.0.2's
`construct_mapping` runs `mapping[key] = value` for each pair (https://github.com/yaml/pyyaml/blob/6.0.2/lib/yaml/constructor.py
#L132-L145, both read 2026-12-01). So before #781 every config file but clusters.yaml loaded a key written twice with its last
value and said nothing: an auto-approval policy written `enabled: false` and then `enabled: true` loaded as enabled.

Each loader of a config file is tried with a key written twice, and every config file that the repository ships is loaded
unchanged. A merge key (`<<: *base`) still overrides.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from cmapi.core.approvals import ApprovalRules
from cmapi.core.config import ConfigError, load_instance
from cmapi.core.configfile import parse_config, read_config
from cmapi.core.context import _yaml as optional_config
from cmapi.core.metadata import MetadataKeys
from cmapi.core.tiers import CatalogError, TierCatalog
from cmapi.plugins.expiration.rules import ExpirationRules
from cmapi.tools.git_bootstrap import _repo_from_config
from conftest import EXAMPLES

ROOT = EXAMPLES.parent
NONPROD = EXAMPLES / "instances" / "nonprod"
METADATA_KEYS = EXAMPLES / "cluster-configs" / "policies" / "metadata-keys.yaml"
SERVED = {"rnd", "dev"}


def twice(text: str, old: str, new: str) -> tuple[str, int]:
    """The text with `old` (found once) replaced by `new`, and the line of the replacement's last line: where the key
    written the second time is, when `new` ends with it."""
    assert text.count(old) == 1, old
    edited = text.replace(old, new)
    return edited, text[:text.index(old)].count("\n") + new.rstrip("\n").count("\n") + 1


def message(name: str, line: int, key: str) -> str:
    return f"{name}: line {line}: the key {key!r} is written twice in one mapping"


def folder(tmp_path: Path, **files: str) -> Path:
    """The nonprod sample instance with metadata-keys.yaml, and each file of `files` (its name with _ for - and .) in place."""
    d = tmp_path / "config"
    shutil.copytree(NONPROD, d)
    shutil.copy(METADATA_KEYS, d / "metadata-keys.yaml")
    for key, text in files.items():
        (d / key.replace("__", ".").replace("_", "-")).write_text(text)
    return d


def load(d: Path):
    return load_instance(d, d / "metadata-keys.yaml")


def refused_with(d: Path, *messages: str) -> None:
    with pytest.raises(ConfigError) as e:
        load(d)
    for m in messages:
        assert m in e.value.problems, e.value.problems


# ---- the weakening that #781 is about: each was loaded, silently, with the second value

def test_an_auto_approval_policy_written_off_then_on_is_refused(tmp_path):
    text = (NONPROD / "approval-rules.yaml").read_text()
    edited, line = twice(text, "  - name: baseline-sa-grants\n    enabled: false\n",
                         "  - name: baseline-sa-grants\n    enabled: false\n    enabled: true\n")
    # What plain safe_load made of it: the policy that the file turns off, on.
    policy = next(p for p in yaml.safe_load(edited)["autoApproval"]["policies"] if p["name"] == "baseline-sa-grants")
    assert policy["enabled"] is True
    refused_with(folder(tmp_path, approval_rules__yaml=edited), message("approval-rules.yaml", line, "enabled"))


def test_an_approval_count_written_twice_is_refused(tmp_path):
    text = (NONPROD / "approval-rules.yaml").read_text()
    edited, line = twice(text, "  dev:\n    create: 1\n", "  dev:\n    create: 1\n    create: 0\n")
    refused_with(folder(tmp_path, approval_rules__yaml=edited), message("approval-rules.yaml", line, "create"))


def test_a_role_written_twice_is_refused(tmp_path):
    text = (NONPROD / "authz-roles.yaml").read_text()
    edited, line = twice(text, "    environments: [rnd]\n", "    environments: [rnd]\n    environments: [rnd, dev]\n")
    refused_with(folder(tmp_path, authz_roles__yaml=edited), message("authz-roles.yaml", line, "environments"))
    edited, line = twice(text, "  cmapi-quota-editor:         # may change quotas but not create namespaces\n",
                         "  cmapi-quota-editor:\n    permissions: [quotas:write]\n"
                         "  cmapi-quota-editor:         # may change quotas but not create namespaces\n")
    refused_with(folder(tmp_path / "2", authz_roles__yaml=edited), message("authz-roles.yaml", line, "cmapi-quota-editor"))


def test_a_tier_bound_written_twice_is_refused(tmp_path):
    text = (NONPROD / "tiers.yaml").read_text()
    edited, line = twice(text, '    pods: "500"\n', '    pods: "500"\n    pods: "5000"\n')
    refused_with(folder(tmp_path, tiers__yaml=edited), message("tiers.yaml", line, "pods"))


# ---- each file that load_instance reads

@pytest.mark.parametrize("name, text, line, key", [
    ("instance.yaml", None, None, "instance"),
    ("approval-rules.yaml", None, None, "defaults"),
    ("authz-roles.yaml", None, None, "roles"),
    ("tiers.yaml", None, None, "apiVersion"),
    ("expiration.yaml", None, None, "defaults"),
    ("metadata-keys.yaml", None, None, None),
    ("plugins.yaml", "enabled: [namespaces]\nenabled: [namespaces, tiers, directory]\n", 2, "enabled"),
    ("adoption.yaml", "exclusions: {}\nexclusions: {}\n", 2, "exclusions"),
])
def test_each_file_of_the_instance_refuses_a_key_written_twice(tmp_path, name, text, line, key):
    d = folder(tmp_path)
    if text is None:
        # The file's first top-level key, written again at its end.
        source = (d / name).read_text()
        key = key or next(iter(yaml.safe_load(source)))
        text = source.rstrip("\n") + "\n" + yaml.safe_dump({key: yaml.safe_load(source)[key]})
        line = source.rstrip("\n").count("\n") + 2
    (d / name).write_text(text)
    refused_with(d, message(name, line, key))


def test_metadata_keys_at_another_path_is_named_as_metadata_keys(tmp_path):
    d = folder(tmp_path)
    elsewhere = tmp_path / "site-keys.yaml"
    source = METADATA_KEYS.read_text()
    key = next(iter(yaml.safe_load(source)))
    elsewhere.write_text(source.rstrip("\n") + "\n" + yaml.safe_dump({key: yaml.safe_load(source)[key]}))
    with pytest.raises(ConfigError) as e:
        load_instance(d, elsewhere)
    assert e.value.problems == [message("metadata-keys.yaml", source.rstrip("\n").count("\n") + 2, key)]


def test_a_file_that_is_not_yaml_is_a_config_error_with_its_line(tmp_path):
    """Before, PyYAML's own error left load_instance, naming no file of the instance."""
    refused_with(folder(tmp_path, approval_rules__yaml="defaults:\n  required: [\n"),
                 "approval-rules.yaml: line 3: not YAML that can be read: expected the node content, but found '<stream end>'")
    refused_with(folder(tmp_path / "2", tiers__yaml="apiVersion: cmapi.net/v1\nkind: TierCatalog\ndefaults: {made: 2026-13-45}\n"),
                 "tiers.yaml: line 3: not YAML that can be read: a value that is not a valid timestamp")


# ---- each file's own loader

def written_twice(path: Path, tmp_path: Path) -> tuple[Path, int, str]:
    """A copy of the file whose first top-level key is written again at its end, the line of it, and the key."""
    source = path.read_text()
    key = next(iter(yaml.safe_load(source)))
    out = tmp_path / path.name
    out.write_text(source.rstrip("\n") + "\n" + yaml.safe_dump({key: yaml.safe_load(source)[key]}))
    return out, source.rstrip("\n").count("\n") + 2, key


@pytest.mark.parametrize("name, loader", [
    ("approval-rules.yaml", lambda p: ApprovalRules.load(p, SERVED)),
    ("expiration.yaml", lambda p: ExpirationRules.load(p, SERVED)),
    ("metadata-keys.yaml", MetadataKeys.load),
])
def test_each_file_modules_load_refuses_a_key_written_twice(tmp_path, name, loader):
    path, line, key = written_twice(METADATA_KEYS if name == "metadata-keys.yaml" else NONPROD / name, tmp_path)
    with pytest.raises(ConfigError) as e:
        loader(path)
    assert e.value.problems == [message(name, line, key)]


def test_the_tier_catalogs_load_raises_its_own_error(tmp_path):
    """TierCatalog.load's callers catch CatalogError, the catalog's error for each problem of its content."""
    path, line, key = written_twice(NONPROD / "tiers.yaml", tmp_path)
    with pytest.raises(CatalogError) as e:
        TierCatalog.load(path, SERVED)
    assert e.value.problems == [message("tiers.yaml", line, key)]


@pytest.mark.parametrize("name, text, line, key", [
    ("capacity.yaml", "overcommit:\n  dev: {cpu: 2.0}\n  dev: {cpu: 8.0}\n", 3, "dev"),
    ("analysis.yaml", "requestToPeak: {warn: 3}\nrequestToPeak: {warn: 30}\n", 2, "requestToPeak"),
    ("placement.yaml", "weights: {fit: 1, fit: 2}\n", 1, "fit"),
    ("integrations.yaml", "delivery:\n  mode: apply\n  mode: argocd\n", 3, "mode"),
])
def test_each_optional_file_of_the_context_refuses_a_key_written_twice(tmp_path, name, text, line, key):
    (tmp_path / name).write_text(text)
    with pytest.raises(ConfigError) as e:
        optional_config(tmp_path / name)
    assert e.value.problems == [message(name, line, key)]


def test_an_optional_file_that_is_absent_or_empty_is_empty(tmp_path):
    (tmp_path / "capacity.yaml").write_text("# nothing yet\n")
    assert optional_config(tmp_path / "capacity.yaml") == {} and optional_config(tmp_path / "absent.yaml") == {}


def test_the_git_bootstrap_reads_instance_yaml_through_the_reader(tmp_path):
    (tmp_path / "instance.yaml").write_text("instance:\n  git: {repository: caas/real}\n  git: {repository: caas/other}\n")
    with pytest.raises(ConfigError) as e:
        _repo_from_config(SimpleNamespace(config_dir=tmp_path))
    assert e.value.problems == [message("instance.yaml", 3, "git")]
    (tmp_path / "instance.yaml").write_text("instance:\n  git: {repository: caas/real}\n")
    assert _repo_from_config(SimpleNamespace(config_dir=tmp_path)) == ["caas", "real"]


# ---- what is one key, and what is not a duplicate

@pytest.mark.parametrize("source, key", [
    ('roles: {cmapi-viewer: {}, "cmapi-viewer": {permissions: [config:write]}}', "cmapi-viewer"),   # quoted or not
    ("limits: {1: a, 01: b}", "01"),                    # one int: the dict that safe_load returns keeps one of them
    ("flags: {true: a, yes: b}", "yes"),                # one bool in YAML 1.1, as PyYAML reads it
])
def test_keys_that_load_as_one_key_are_one_key(source, key):
    assert len(next(iter(yaml.safe_load(source).values()))) == 1        # what safe_load keeps: one entry
    with pytest.raises(ConfigError) as e:
        parse_config(source, "f.yaml")
    assert e.value.problems == [message("f.yaml", 1, key)]


@pytest.mark.parametrize("source, loaded", [
    # A merge brings `create`, and the mapping writes it again: it overrides, as it always did.
    ("environments:\n  rnd: &base {create: 1, delete: 1}\n  dev: {<<: *base, create: 2}\n",
     {"environments": {"rnd": {"create": 1, "delete": 1}, "dev": {"create": 2, "delete": 1}}}),
    # Two merges in one mapping: SafeLoader applies both, and loses nothing.
    ("a: &a {x: 1}\nb: &b {y: 2}\nc: {<<: *a, <<: *b}\n", {"a": {"x": 1}, "b": {"y": 2}, "c": {"x": 1, "y": 2}}),
    # The same key in two mappings, and an alias read twice.
    ("x: &x {k: 1}\ny: {k: 2}\nz: [*x, *x]\n", {"x": {"k": 1}, "y": {"k": 2}, "z": [{"k": 1}, {"k": 1}]}),
])
def test_what_is_not_a_key_written_twice_still_loads(source, loaded):
    assert parse_config(source, "f.yaml") == loaded == yaml.safe_load(source)


def test_a_merge_override_loads_through_load_instance(tmp_path):
    text = (NONPROD / "approval-rules.yaml").read_text()
    edited, _ = twice(text, "  rnd:\n    create: 1\n", "  rnd: &rnd\n    create: 1\n")
    edited, _ = twice(edited, "  dev:\n    create: 1\n    change: 0\n    delete: 1\n    selfApproval: true\n    timeoutHours: 8\n",
                      "  dev:\n    <<: *rnd\n    create: 2\n")
    cfg = load(folder(tmp_path, approval_rules__yaml=edited))
    assert cfg.approvals.environments["dev"]["create"] == 2 and cfg.approvals.environments["dev"]["delete"] == 1


# ---- every config file that the repository ships loads unchanged

SHIPPED = sorted(p for d in (EXAMPLES / "config", EXAMPLES / "config" / "operations", *(EXAMPLES / "instances").iterdir(),
                             EXAMPLES / "local" / "config", EXAMPLES / "cluster-configs" / "policies",
                             ROOT / "deploy" / "helm" / "cmapi" / "config",
                             ROOT / "cmapi" / "src" / "cmapi" / "tools" / "reference_instance")
                 for p in d.glob("*.yaml"))


@pytest.mark.parametrize("path", SHIPPED, ids=lambda p: str(p.relative_to(ROOT)))
def test_each_shipped_config_file_loads_as_before(path):
    text = path.read_text()
    assert read_config(path) == yaml.safe_load(text)


@pytest.mark.parametrize("instance", ["nonprod", "staging", "prod"])
def test_each_sample_instance_loads(instance):
    assert load_instance(EXAMPLES / "instances" / instance, METADATA_KEYS).name == instance


@pytest.mark.skipif(shutil.which("helm") is None, reason="helm is not installed")
def test_the_charts_rendered_config_files_have_no_key_written_twice(tmp_path):
    """The chart writes each key of instance.yaml, clusters.yaml, integrations.yaml and capacity.yaml once, and the policy
    files are the chart's config/ (above). Rendered with the CRC site file, as deploy/render.sh does."""
    dig = "sha256:" + "a" * 64
    r = subprocess.run(["helm", "template", "cmapi", str(ROOT / "deploy/helm/cmapi"), "-n", "cmapi",
                        "-f", str(ROOT / "deploy/environments/crc.yaml"), "--set", f"cmapi.digest={dig}",
                        "--set", f"cmapi_portal.digest={dig}", "--set", "trustedCA.certificates=x"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-600:]
    data = next(d for d in yaml.safe_load_all(r.stdout)
                if d and d["kind"] == "ConfigMap" and d["metadata"]["name"] == "cmapi-config")["data"]
    assert {"instance.yaml", "clusters.yaml", "integrations.yaml", "capacity.yaml", "approval-rules.yaml"} <= set(data)
    for name, text in data.items():
        assert parse_config(text, name) == yaml.safe_load(text), name
