"""#781, the review of PR #788: what the config reader (core/configfile.py) shows of a file it refuses, and the local app.

Nothing catches a ConfigError at the start: cmapi.worker.run calls build_context bare, and uvicorn 0.32.1 catches only a
TypeError of the app factory (uvicorn/config.py, Config.load). So Python prints the error with every error chained to it.
PyYAML's own error prints the line of the file where it stopped (PyYAML 6.0.2, yaml/error.py, Mark.__str__), and its message
for an alias or a tag that it does not know ends with that name (composer.py "found undefined alias %r", constructor.py
"could not determine a constructor for the tag %r"). YAML 1.2.2, 5.3: "*" denotes an alias node and "!" a node tag
(https://yaml.org/spec/1.2.2/#53-indicator-characters, read 2026-12-01), so a value written without quotes that starts
with one of them is read as that name.
"""
import runpy
import shutil
import subprocess
import sys
import traceback

import pytest

from cmapi.core.config import load_instance
from cmapi.core.configfile import ConfigError, parse_config, read_config

SECRET = "hunter2-marker"


@pytest.mark.parametrize("line, why", [
    (f"auth: {{clientSecret: {SECRET}, scopes: [}}", "expected the node content, but found '}'"),     # a bracket left open
    (f"auth: {{clientSecret: {SECRET}, made: 2026-13-45}}", "a value that is not a valid timestamp"),
    (f"auth: {{enabled: !!bool {SECRET}}}", "a value that is not a valid bool"),      # the KeyError's text is the value
])
def test_the_traceback_of_a_refused_file_shows_none_of_its_text(tmp_path, line, why):
    (tmp_path / "instance.yaml").write_text(f"instance:\n  {line}\n")
    with pytest.raises(ConfigError) as err:
        load_instance(tmp_path, tmp_path / "metadata-keys.yaml")
    assert err.value.problems == [f"instance.yaml: line 2: not YAML that can be read: {why}"]
    assert SECRET not in "".join(traceback.format_exception(err.value))


def test_a_process_that_stops_on_a_refused_file_prints_none_of_its_text(tmp_path):
    """What the pod's log gets: Python's own report of the error that stopped the process."""
    (tmp_path / "instance.yaml").write_text(f"instance:\n  auth: {{clientSecret: {SECRET}, scopes: [}}\n")
    code = "import sys; from cmapi.core.configfile import read_config; read_config(sys.argv[1])"
    r = subprocess.run([sys.executable, "-c", code, str(tmp_path / "instance.yaml")], capture_output=True, text=True)
    assert r.returncode == 1 and "instance.yaml: line 2: not YAML that can be read" in r.stderr, r.stderr[-400:]
    assert SECRET not in r.stderr + r.stdout


@pytest.mark.parametrize("value, why", [
    (f"*{SECRET}", "found undefined alias"),
    (f"!{SECRET}", "could not determine a constructor for the tag"),
    (f"!{SECRET}!x", "found undefined tag handle"),
])
def test_a_value_read_as_an_alias_or_a_tag_is_not_named(value, why):
    with pytest.raises(ConfigError) as err:
        parse_config(f"smtp:\n  password: {value}\n", "integrations.yaml")
    assert err.value.problems == [f"integrations.yaml: line 2: not YAML that can be read: {why}"]
    assert SECRET not in "".join(traceback.format_exception(err.value))


@pytest.mark.parametrize("source, problem", [
    ("limit: !!int ''", "line 2: not YAML that can be read: a value that is not a valid int"),               # IndexError
    ("!!seq scalar: value", "line 2: not YAML that can be read: found unhashable key"),      # TypeError, from the walk
    # ValueError from chr() in PyYAML's scanner: no line. clusters.yaml had this as a ConfigError before #781 (#772).
    (r'name: "\U00110000"', r"not YAML that can be read: an escape such as \U00110000 that is no character"),
])
def test_a_file_that_python_refuses_is_a_config_error(source, problem):
    with pytest.raises(ConfigError) as err:
        parse_config("other: ok\n" + source, "sample.yaml")
    assert err.value.problems == [f"sample.yaml: {problem}"]


def test_a_file_that_is_not_utf8_is_a_config_error_with_its_line(tmp_path):
    """A file saved as Latin-1: before, a UnicodeDecodeError that named no file left the loader."""
    path = tmp_path / "instance.yaml"
    path.write_bytes("instance:\n  name: nonprod   # caf\u00e9\n".encode("latin-1"))
    for load in (lambda: load_instance(tmp_path, tmp_path / "metadata-keys.yaml"), lambda: read_config(path)):
        with pytest.raises(ConfigError) as err:
            load()
        assert err.value.problems == ["instance.yaml: line 2: not UTF-8 text"]


# ---- examples/local, the reference app, reads its clusters.yaml and capacity.yaml through the reader too

@pytest.mark.parametrize("name, source, key", [
    ("clusters.yaml", "clusters: {}\nclusters: {}", "clusters"),
    ("capacity.yaml", "overcommit: {}\novercommit: {}", "overcommit"),
])
def test_the_local_capacity_adapter_refuses_a_key_written_twice(ex, monkeypatch, tmp_path, name, source, key):
    monkeypatch.syspath_prepend(str(ex / "local"))
    from adapters import SimulatedCapacity

    clusters = tmp_path / "clusters.yaml"
    clusters.write_text("clusters: {}")
    (tmp_path / "capacity.yaml").write_text("{}")
    (tmp_path / name).write_text(source)
    with pytest.raises(ConfigError) as err:
        SimulatedCapacity(str(clusters), None)
    assert err.value.problems == [f"{name}: line 2: the key {key!r} is written twice in one mapping"]


def test_the_local_app_refuses_a_cluster_key_written_twice(ex, monkeypatch, tmp_path):
    local = ex / "local"
    shutil.copy(local / "app.py", tmp_path)
    shutil.copytree(local / "config", tmp_path / "config")
    (tmp_path / "config/clusters.yaml").write_text("clusters: {}\nclusters: {}")
    monkeypatch.syspath_prepend(str(local))
    import adapters

    # The app builds its Git folder right after it reads clusters.yaml: without the refusal it stops here, and builds none.
    monkeypatch.setattr(adapters, "LocalGit", lambda *args: pytest.fail("the app went on with clusters.yaml read by safe_load"))
    with pytest.raises(ConfigError) as err:
        runpy.run_path(str(tmp_path / "app.py"))
    assert err.value.problems == ["clusters.yaml: line 2: the key 'clusters' is written twice in one mapping"]
