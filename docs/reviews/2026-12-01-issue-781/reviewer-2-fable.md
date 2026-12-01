# Reviewer 2 (Fable 5.2) on cmapi PR #788, `Closes #781`, and on reviewer 1's fix

Head `53f4365b`. I did not write the PR or reviewer 1's fix. Everything below was run on the local Mac (PyYAML 6.0.2,
Python 3.12.14); no cluster was touched, nothing was pushed.

## What is in this folder

| File | What it is |
|---|---|
| `final.diff` | One unified diff against `head/` (235 lines, 5 files). Applied with `patch -p1 -F0` to a fresh copy (`r2-final/`), which is byte-identical to my working copy `r2/`; every test below ran in `r2-final/` |
| `r2-low-nonutf8.diff` | Optional, on top of `final.diff` (112 lines, 5 files): the Low finding M2 below. Applied with `patch -p1 -F0` over `final.diff`; the result is `r2-low/` |
| `r2-outputs/` | The probes, the fuzz script and its output, the test runner, the entrypoint runs |
| `r2-before/` | `head/` plus only the new test file (the before-case) |

## Rulings on reviewer 1's six findings

The rule applied: keep what protects (a) no silent change from a key written twice in a file an operator writes, (b) no
value of a config file in a log, (c) a malformed file is a ConfigError, never another exception. Cut what guards only
YAML that no operator writes.

| # | Reviewer 1 | Ruling | What `final.diff` does | Guarantee |
|---|---|---|---|---|
| 1 | High: the chained exceptions print the file's text | **Accept, simplified.** Confirmed with the real entrypoints (below). Severity as I measure it: Medium, see "How it reaches a log" | `from None` on the three raises (the wrapper in `construct_object`, and both raises of `document`). Reviewer 1's special case for `!!binary` is cut | (b) |
| 2 | High: a tagged mapping key (`? !!str {=: dev}`) or a mapping inside a `!!pairs` key escapes the check | **Reject as over-build.** True as measured (`probe3.py`: both load with one value, no error), but neither is YAML an operator writes by hand or gets from merging two blocks. The fix replaced the walk that #772 reviewed with a `compose_node` hook, PyYAML's private `constructed_objects` cache and `peek_event` (138 lines against head's 111) | Nothing. The walk of head stays, unchanged | (a) holds for scalar keys, which is every key cmapi's files have |
| 3 | Medium: a plain `=` key is refused although SafeLoader loads it | **Reject.** True as measured: `=: value` is refused with "line 1: not YAML that can be read: could not determine a constructor for the tag". It is a refusal with the file and line, not a silent change and not a crash, and no cmapi file has a key `=` | Nothing | none lost |
| 4 | Low: a duplicate written as an alias key (`*name: second`) reports the anchor's line | **Reject.** The duplicate is still refused (measured: line 1 instead of 3). An alias as a key is not hand-written config | Nothing | (a) holds; only the line is off |
| 5 | Medium: `!!int ''` (IndexError), `!!seq scalar: v` (TypeError), `"\U00110000"` (ValueError) leave as other exceptions | **Accept, simplified.** All three confirmed on head. The third is a regression of this PR for clusters.yaml: #772's `_document` caught `(yaml.YAMLError, ValueError)` and head catches `yaml.YAMLError` alone | `KeyError` becomes `LookupError` (1 word); the load runs before the walk (2 lines swapped), so the walk builds only keys of a file SafeLoader loaded; one `except ValueError` clause with a fixed text and no line, as #772 had. Reviewer 1's `read_document` and its ScannerError with a line are cut | (c) |
| 6 | Medium: `examples/local` reads its clusters.yaml and capacity.yaml with `safe_load` | **Accept as written** (3 lines, 2 imports). `yaml` is still used in both files | Reviewer 1's change, unchanged. Its tests kept, renamed for what they prove | (a) for the reference app |

What is knowingly not covered after `final.diff`, each measured in `r2-outputs/probe3.py` on `r2-final/`:

- A duplicate through a tagged mapping key or inside a `!!pairs`/`!!omap` key: loads, last value stays.
- A plain `=` key: refused with a message that does not say why.
- A duplicate through an alias key: refused, with the anchor's line.
- `!!binary` with a character that is not ASCII: PyYAML's message shows that one character
  (`failed to convert base64 data into ascii: 'ascii' codec can't encode character '\xe9' in position 7`). One character
  of a value an operator tagged `!!binary`; not a value.

### How it reaches a log (finding 1)

- Nothing catches a ConfigError at the start. `cmapi/src/cmapi/worker.py:212` calls `build_context(s)` bare.
  `cmapi/src/cmapi/main.py:235` calls it inside the app factory, and uvicorn 0.32.1 (the locked version,
  `cmapi/requirements.txt:982`) catches only `TypeError` around the factory call (`uvicorn/config.py`, `Config.load`:
  `except TypeError as exc: if self.factory: logger.error("Error loading ASGI app factory: %s", exc)`). So Python's own
  report prints the error and every error chained to it. structlog is not involved: `configure_logging` runs first but
  no `log.exception` wraps the start.
- PyYAML's error prints the line of the file. `yaml/error.py`, `Mark.__str__` (installed 6.0.2):
  `snippet = self.get_snippet()` ... `if snippet is not None: where += ":\n"+snippet`.
- Python: "Exception chaining can be explicitly suppressed by specifying None in the from clause"
  (https://docs.python.org/3/reference/simple_stmts.html#the-raise-statement, read 2026-12-01).
- Measured, with `CMAPI_CONFIG_DIR` at a folder whose instance.yaml is
  `auth: {clientSecret: <marker>, scopes: [}` (a bracket left open, the realistic case):

| Entrypoint | head: lines printed / lines with the marker | final: lines printed / lines with the marker |
|---|---|---|
| `cmapi.worker.run()` | 80 / 1 (`... ecret: <marker>, scopes: [}`) | 21 / 0 |
| `cmapi.main.run()` (uvicorn) | 101 / 1 | 42 / 0 |

  Both still exit 1 and end with `instance.yaml: line 2: not YAML that can be read: expected the node content, but found '}'`.
- Severity: `cmapi/src/cmapi/settings.py:1-6` says the config files come from ConfigMaps and the secrets from the
  environment, and I found no secret value in the shipped files (`hmacSecretRef` in integrations.yaml is a reference). So
  this prints config text, which holds a secret only where an operator put one. Not run on main: its loaders called bare
  `safe_load`, so I infer the same print there (not measured).

## What reviewer 1 missed

### M1. Medium (security, guarantee b): a value written without quotes that starts with `*` or `!` is printed in the problem itself

- **Where:** `cmapi/src/cmapi/core/configfile.py:92` on head (`why = getattr(exc, "problem", None) or exc`); the same line
  survives in reviewer 1's fix.
- **Scenario:** an operator writes `password: *hunter2` or `token: !s3cr3t` in a config file and forgets the quotes. YAML
  1.2.2, 5.3: "`*` (x2A, asterisk) denotes an alias node" and "The `!` (x21, exclamation) is used for specifying node
  tags" (https://yaml.org/spec/1.2.2/#53-indicator-characters, read 2026-12-01). PyYAML 6.0.2 names what it read:
  `composer.py:68` `"found undefined alias %r" % anchor`, `constructor.py:428`
  `"could not determine a constructor for the tag %r" % node.tag`, `parser.py:306` `"found undefined tag handle %r" % handle`
  (line numbers of the installed 6.0.2). This is the ConfigError's own message, so `from None` does not remove it.
- **Measured** (`r2-outputs/probe2.py`), head and reviewer 1's `export/` alike:
  `integrations.yaml: line 2: not YAML that can be read: found undefined alias 'hunter2-marker'`, and the same for the tag
  and the tag handle.
- **Earlier record:** #250's review measured the same two messages for manifests and accepted them because a namespace
  folder holds no Secret (`docs/reviews/2026-11-25-issue-250/review/reviewer-1-opus.md:135-139`). The coordinator's
  guarantee (b) for config files is stricter, so here it is fixed.
- **Fix** (in `final.diff`): the three messages are cut before the name; the line stays.
  `_NAMES_FILE_TEXT` and one line in `document`.
- **Test:** `test_a_value_read_as_an_alias_or_a_tag_is_not_named` (3 rows): fails on head, passes on final.
- Not done, said so it is not assumed: `core/kube_yaml.py` (manifests) keeps `from exc` and PyYAML's names. It is not a
  config reader and #250 ruled on it.

### M2. Low (guarantee c): a config file that is not UTF-8 is a UnicodeDecodeError that names no file

- **Where:** `cmapi/src/cmapi/core/configfile.py:111`, `cmapi/src/cmapi/core/config.py:91`,
  `cmapi/src/cmapi/core/registry.py:325` on head: each calls `path.read_text()`.
- **Scenario:** a file saved as Latin-1 with one accented letter, even in a comment. Measured on head:
  `UnicodeDecodeError: 'utf-8' codec can't decode byte 0xe9 in position 21: invalid continuation byte`. It leaks no text
  but names no file and is not a ConfigError. It was so before this PR (main read the same way), so it is not a
  regression.
- **Fix** (`r2-low-nonutf8.diff`, optional, not in `final.diff`): `read_text(path, name)` in configfile.py reads with
  `encoding="utf-8"` and raises `ConfigError(["<name>: line N: not UTF-8 text"])`; the three sites call it. YAML 1.2.2,
  5.2: "On input, a YAML processor must support the UTF-8 and UTF-16 character encodings"
  (https://yaml.org/spec/1.2.2/#52-character-encodings, read 2026-12-01). cmapi read UTF-8 only before (the locale's
  encoding, UTF-8 in the image), so UTF-16 stays unsupported and now says so. The text returned is the same, so the
  config hashes do not change.
- **Tests:** `test_a_file_that_is_not_utf8_is_a_config_error_with_its_line` (core: `load_instance`, `read_config`) and
  `test_a_file_that_is_not_utf8_is_a_config_error` (service: `load_policies`). Each fails on final without the fix and
  passes with it.
- By the owner's rule a Low that is not security goes to Backlog as `sev:low` unless it sits in lines the change edits.
  `read_config` is new in this PR, so the coordinator may take it now; I kept it apart so that is a choice.

### Checked and found sound (nothing to fix)

- `from None` and the callers: `TierCatalog.load` re-raises `CatalogError(exc.problems) from exc`; the chain stops at the
  ConfigError, whose own cause is suppressed. `tools/openapi.py:58-61` catches ValueError and still gets the ConfigError.
- Other PyYAML messages: I read every `%r`/`%s` in scanner.py, parser.py, composer.py and constructor.py of 6.0.2. Apart
  from the three of M1 and `!!binary`, each interpolates one character, a token's kind (`'<stream end>'`) or a node's kind.
- Loader coverage: reviewer 1's table of the remaining `safe_load` sites matches what I grepped in `head/`
  (`cmapi/src`, `examples`, `deploy`, `scripts`). `cmapi/contract/report.py:92` reads `helm template` output (Kubernetes
  objects); `deploy/release-crc.sh:143` reads a lock file.
- A fuzz of 150,000 generated texts (`r2-outputs/fuzz.py`, seed 788; tags, aliases, escapes, merges, flow and block
  pieces): on head 3,868 left as another exception (ValueError 3,355, IndexError 489, TypeError 24) and 7,272 tracebacks
  held the marker text; on final 0 and 0. On both, each of the 56,400 texts that loaded was equal to `safe_load`'s result.
  The fuzz does not test the reverse (a text `safe_load` loads and the reader refuses for another reason than a key
  written twice): the `=` key of finding 3 is one.

## Tests

One file per run, the 1-minute load read before each (two waits, at 17.65 and 19.29). Core env `venv-ref`, service env
`venv-merged` with PostgreSQL 16 on `127.0.0.1:55432`, database `cmapi_t1819`.

| File | head + new tests only (`r2-before/`) | `final.diff` on a fresh copy (`r2-final/`) |
|---|---|---|
| core `test_configfile_review_781.py` (new, 13 cases) | 13 failed | 13 passed |
| service `test_config_twice_keys_781.py` | not run | 84 passed |
| service `test_clusters_review_772.py` | not run | 38 passed |
| service `test_clusters_keys_264.py` | not run | 26 passed |
| service `test_plugins_switch.py` | not run | 42 passed |
| service `test_git_trust.py` | not run | 5 passed |
| service `test_branch_name_in_url_path.py` | not run | 17 passed |
| service `test_openapi_render_337.py` | not run | 8 passed |
| core `test_tiers.py` | not run | 66 passed |
| core `test_metadata_loader_shape_338.py` | not run | 50 passed |
| core `test_render_listquery_config.py` | not run | 30 passed |
| core `test_lifecycle_expiration.py` | not run | 25 passed |
| core `test_policygen.py` | not run | 9 passed, 26 skipped (no Kyverno CLI) |
| core `test_config_import_693.py` | not run | 9 passed |
| core `test_local_dry_run_613.py` (it loads `examples/local`) | not run | 16 passed |

The 13 new cases: 3 tracebacks of a refused instance.yaml through `load_instance`, 1 real process (`python -c`, its
stderr), 3 of M1, 3 of finding 5, 2 of the local capacity adapter, 1 of the local app.

Optional `r2-low-nonutf8.diff` (`r2-low/`; before = `r2-final/` plus its two tests, `r2-low-before/`):

| File | before | after |
|---|---|---|
| core `test_configfile_review_781.py` | 1 failed, 13 passed | 14 passed |
| service `test_clusters_review_772.py` | 1 failed, 38 passed | 39 passed |
| service `test_config_twice_keys_781.py` | not run | 84 passed |

`scripts/doc-citations.py --check`, each in a scratch `git init` copy: head, `r2-final/` and `r2-low/` all
"doc-citations: 0 problems".

**Not run:** the full suites, kind, CRC. The PR's chart-render case ran: helm is at `/usr/local/bin/helm` and the file
reported 84 passed, none skipped. Reviewer 1's own 14 cases were not re-run against `final.diff`: 6 of them assert what I
cut or changed (the four duplicate-line rows and the single `=` of findings 2, 3 and 4, and the `!!binary` row), and its
`\U00110000` row expects a line that the simpler fix does not give.

## For the PR record

- `docs/18-configuration.md` (in `final.diff`): one sentence added to "A file that is not YAML": the error carries no
  line of the file's text, and an unknown alias or tag is not named.
- Who wrote what: `final.diff` configfile.py, the test file and the docs sentence: Fable 5.2 (reviewer 2), built on head's
  walk. `examples/local/app.py` and `adapters.py`: Codex gpt-6.2-astra (reviewer 1), unchanged; its two adapter tests and
  the app test kept with new names and one comment.

## `final.diff`

```diff
diff -u a/cmapi/src/cmapi/core/configfile.py b/cmapi/src/cmapi/core/configfile.py
--- a/cmapi/src/cmapi/core/configfile.py
+++ b/cmapi/src/cmapi/core/configfile.py
@@ -23,6 +23,10 @@
 import yaml
 
 _MERGE = "tag:yaml.org,2002:merge"
+# PyYAML's messages that end with a name it took from the file: an alias, a tag or a tag handle. A value written without
+# quotes that starts with * or ! is read as one (YAML 1.2.2, 5.3: "*" denotes an alias node, "!" a node tag), so the name
+# can be a password: `password: *hunter2` gave "found undefined alias 'hunter2'". Only these words of them are shown.
+_NAMES_FILE_TEXT = ("found undefined alias", "found undefined tag handle", "could not determine a constructor for the tag")
 
 
 class ConfigError(ValueError):
@@ -37,18 +41,20 @@
     """SafeLoader whose value that a standard tag cannot build fails as a YAMLError at that value's line.
 
     SafeConstructor builds a scalar with Python's own types, which raise their own errors: a plain 2026-13-45 raises
-    ValueError from datetime.date, `!!bool maybe` KeyError (PyYAML 6.0.2, lib/yaml/constructor.py). They carry no line, and a
-    KeyError's text is the value itself. core/kube_yaml.py's reader of manifests does the same (#680)."""
+    ValueError from datetime.date, `!!bool maybe` KeyError, `!!int ''` IndexError (PyYAML 6.0.2, lib/yaml/constructor.py).
+    They carry no line, and a KeyError's text is the value itself. core/kube_yaml.py's reader of manifests does the same
+    (#680)."""
 
     def construct_object(self, node: yaml.Node, deep: bool = False) -> Any:
         try:
             return super().construct_object(node, deep=deep)
         except yaml.YAMLError:
             raise
-        except (ValueError, TypeError, KeyError, AttributeError) as exc:
-            # The tag's short name and the node's place only: never the value, which is the file's text.
+        except (ValueError, TypeError, LookupError, AttributeError):
+            # The tag's short name and the node's place only: never the value, which is the file's text. `from None`: a
+            # traceback prints each chained error, and the KeyError's text is the value.
             raise yaml.constructor.ConstructorError(None, None, f"a value that is not a valid {node.tag.rsplit(':', 1)[-1]}",
-                                                    node.start_mark) from exc
+                                                    node.start_mark) from None
 
 
 def _twice_written_keys(node: yaml.Node | None, done: set[int], keys: _ConfigLoader) -> Iterator[str]:
@@ -82,18 +88,27 @@
     """The content of the config file `name` and each key it writes twice ("line N: the key 'k' is written twice in one
     mapping"), for a loader that names them with the file's other problems (clusters.yaml). A text that is not YAML, or
     that holds a value its tag cannot build (a date such as 2026-13-45), is a ConfigError that names the file and the line,
-    instead of PyYAML's own error."""
+    instead of PyYAML's own error.
+
+    The ConfigError is raised `from None`. PyYAML's error prints the line of the file where it stopped (yaml/error.py,
+    Mark.__str__), and nothing catches a ConfigError at the start, so Python would print that line, with the values next to
+    the mistake, into the pod's log as the cause of the ConfigError."""
     try:
-        twice = list(_twice_written_keys(yaml.compose(text, Loader=yaml.SafeLoader), set(), _ConfigLoader("")))
-        return yaml.load(text, Loader=_ConfigLoader), twice
+        # The load first: the walk then builds only the keys of a file that SafeLoader could load.
+        content = yaml.load(text, Loader=_ConfigLoader)
+        return content, list(_twice_written_keys(yaml.compose(text, Loader=yaml.SafeLoader), set(), _ConfigLoader("")))
     except yaml.YAMLError as exc:
         mark = getattr(exc, "problem_mark", None)
         where = f"line {mark.line + 1}: " if mark else ""
-        why = getattr(exc, "problem", None) or exc
-        raise ConfigError([f"{name}: {where}not YAML that can be read: {why}"]) from exc
-    except RecursionError as exc:
+        why = str(getattr(exc, "problem", None) or exc)
+        why = next((words for words in _NAMES_FILE_TEXT if why.startswith(words)), why)
+        raise ConfigError([f"{name}: {where}not YAML that can be read: {why}"]) from None
+    except ValueError:
+        # No YAMLError and no line: PyYAML's scanner builds a \U escape with chr(), which refuses a number above 10FFFF.
+        raise ConfigError([f"{name}: not YAML that can be read: an escape such as \\U00110000 that is no character"]) from None
+    except RecursionError:
         # PyYAML's composer recurses once for each level of nesting, and so does the walk above.
-        raise ConfigError([f"{name}: not YAML that can be read: nested deeper than cmapi reads"]) from exc
+        raise ConfigError([f"{name}: not YAML that can be read: nested deeper than cmapi reads"]) from None
 
 
 def parse_config(text: str, name: str) -> Any:
diff -u a/cmapi/tests/core/test_configfile_review_781.py b/cmapi/tests/core/test_configfile_review_781.py
--- /dev/null
+++ b/cmapi/tests/core/test_configfile_review_781.py
@@ -0,0 +1,102 @@
+"""#781, the review of PR #788: what the config reader (core/configfile.py) shows of a file it refuses, and the local app.
+
+Nothing catches a ConfigError at the start: cmapi.worker.run calls build_context bare, and uvicorn 0.32.1 catches only a
+TypeError of the app factory (uvicorn/config.py, Config.load). So Python prints the error with every error chained to it.
+PyYAML's own error prints the line of the file where it stopped (PyYAML 6.0.2, yaml/error.py, Mark.__str__), and its message
+for an alias or a tag that it does not know ends with that name (composer.py "found undefined alias %r", constructor.py
+"could not determine a constructor for the tag %r"). YAML 1.2.2, 5.3: "*" denotes an alias node and "!" a node tag
+(https://yaml.org/spec/1.2.2/#53-indicator-characters, read 2026-12-01), so a value written without quotes that starts
+with one of them is read as that name.
+"""
+import runpy
+import shutil
+import subprocess
+import sys
+import traceback
+
+import pytest
+
+from cmapi.core.config import load_instance
+from cmapi.core.configfile import ConfigError, parse_config
+
+SECRET = "hunter2-marker"
+
+
+@pytest.mark.parametrize("line, why", [
+    (f"auth: {{clientSecret: {SECRET}, scopes: [}}", "expected the node content, but found '}'"),     # a bracket left open
+    (f"auth: {{clientSecret: {SECRET}, made: 2026-13-45}}", "a value that is not a valid timestamp"),
+    (f"auth: {{enabled: !!bool {SECRET}}}", "a value that is not a valid bool"),      # the KeyError's text is the value
+])
+def test_the_traceback_of_a_refused_file_shows_none_of_its_text(tmp_path, line, why):
+    (tmp_path / "instance.yaml").write_text(f"instance:\n  {line}\n")
+    with pytest.raises(ConfigError) as err:
+        load_instance(tmp_path, tmp_path / "metadata-keys.yaml")
+    assert err.value.problems == [f"instance.yaml: line 2: not YAML that can be read: {why}"]
+    assert SECRET not in "".join(traceback.format_exception(err.value))
+
+
+def test_a_process_that_stops_on_a_refused_file_prints_none_of_its_text(tmp_path):
+    """What the pod's log gets: Python's own report of the error that stopped the process."""
+    (tmp_path / "instance.yaml").write_text(f"instance:\n  auth: {{clientSecret: {SECRET}, scopes: [}}\n")
+    code = "import sys; from cmapi.core.configfile import read_config; read_config(sys.argv[1])"
+    r = subprocess.run([sys.executable, "-c", code, str(tmp_path / "instance.yaml")], capture_output=True, text=True)
+    assert r.returncode == 1 and "instance.yaml: line 2: not YAML that can be read" in r.stderr, r.stderr[-400:]
+    assert SECRET not in r.stderr + r.stdout
+
+
+@pytest.mark.parametrize("value, why", [
+    (f"*{SECRET}", "found undefined alias"),
+    (f"!{SECRET}", "could not determine a constructor for the tag"),
+    (f"!{SECRET}!x", "found undefined tag handle"),
+])
+def test_a_value_read_as_an_alias_or_a_tag_is_not_named(value, why):
+    with pytest.raises(ConfigError) as err:
+        parse_config(f"smtp:\n  password: {value}\n", "integrations.yaml")
+    assert err.value.problems == [f"integrations.yaml: line 2: not YAML that can be read: {why}"]
+    assert SECRET not in "".join(traceback.format_exception(err.value))
+
+
+@pytest.mark.parametrize("source, problem", [
+    ("limit: !!int ''", "line 2: not YAML that can be read: a value that is not a valid int"),               # IndexError
+    ("!!seq scalar: value", "line 2: not YAML that can be read: found unhashable key"),      # TypeError, from the walk
+    # ValueError from chr() in PyYAML's scanner: no line. clusters.yaml had this as a ConfigError before #781 (#772).
+    (r'name: "\U00110000"', r"not YAML that can be read: an escape such as \U00110000 that is no character"),
+])
+def test_a_file_that_python_refuses_is_a_config_error(source, problem):
+    with pytest.raises(ConfigError) as err:
+        parse_config("other: ok\n" + source, "sample.yaml")
+    assert err.value.problems == [f"sample.yaml: {problem}"]
+
+
+# ---- examples/local, the reference app, reads its clusters.yaml and capacity.yaml through the reader too
+
+@pytest.mark.parametrize("name, source, key", [
+    ("clusters.yaml", "clusters: {}\nclusters: {}", "clusters"),
+    ("capacity.yaml", "overcommit: {}\novercommit: {}", "overcommit"),
+])
+def test_the_local_capacity_adapter_refuses_a_key_written_twice(ex, monkeypatch, tmp_path, name, source, key):
+    monkeypatch.syspath_prepend(str(ex / "local"))
+    from adapters import SimulatedCapacity
+
+    clusters = tmp_path / "clusters.yaml"
+    clusters.write_text("clusters: {}")
+    (tmp_path / "capacity.yaml").write_text("{}")
+    (tmp_path / name).write_text(source)
+    with pytest.raises(ConfigError) as err:
+        SimulatedCapacity(str(clusters), None)
+    assert err.value.problems == [f"{name}: line 2: the key {key!r} is written twice in one mapping"]
+
+
+def test_the_local_app_refuses_a_cluster_key_written_twice(ex, monkeypatch, tmp_path):
+    local = ex / "local"
+    shutil.copy(local / "app.py", tmp_path)
+    shutil.copytree(local / "config", tmp_path / "config")
+    (tmp_path / "config/clusters.yaml").write_text("clusters: {}\nclusters: {}")
+    monkeypatch.syspath_prepend(str(local))
+    import adapters
+
+    # The app builds its Git folder right after it reads clusters.yaml: without the refusal it stops here, and builds none.
+    monkeypatch.setattr(adapters, "LocalGit", lambda *args: pytest.fail("the app went on with clusters.yaml read by safe_load"))
+    with pytest.raises(ConfigError) as err:
+        runpy.run_path(str(tmp_path / "app.py"))
+    assert err.value.problems == ["clusters.yaml: line 2: the key 'clusters' is written twice in one mapping"]
diff -u a/docs/18-configuration.md b/docs/18-configuration.md
--- a/docs/18-configuration.md
+++ b/docs/18-configuration.md
@@ -34,7 +34,7 @@
 2. cmapi reads the files one time, at start. A reload is not built: the permission `admin:reload` exists and no route uses it (`docs/14`, "What is not built"). A change takes effect when the pods start again. The chart does that: each pod carries a hash of the ConfigMap as an annotation (`deploy/helm/cmapi/templates/api.yaml`, `worker.yaml`).
 3. Every file below is read by one reader, `core/configfile.py` (#781). YAML 1.2.2 defines a mapping as an unordered set of key/value pairs "with the restriction that each of the keys is unique" ([3.2.1.1, Nodes](https://yaml.org/spec/1.2.2/#3211-nodes), read 2026-12-01), and PyYAML does not check it: its `construct_mapping` runs `mapping[key] = value` for each pair, so the last value of a key written twice stays and nothing is said ([PyYAML 6.0.2, `constructor.py` L132-L145](https://github.com/yaml/pyyaml/blob/6.0.2/lib/yaml/constructor.py#L132-L145), read 2026-12-01). An auto-approval policy written `enabled: false` and then `enabled: true` would load as enabled. So the reader stops the start with a `ConfigError` that names the file and the line:
    - **A key written twice in one mapping.** Two keys are one key when the loaded mapping would keep only one of them: a quoted `"dev"` and a plain `dev`, `1` and `01`, `true` and `yes`. A key that a merge brings (`<<: *base`) and the mapping writes again is not one: it overrides, as YAML's merge key does, and a mapping may merge more than once.
-   - **A file that is not YAML**, or a value that its tag cannot build, such as the date `2026-13-45`. The message names the type, never the value.
+   - **A file that is not YAML**, or a value that its tag cannot build, such as the date `2026-13-45`. The message names the type, never the value, and the error that stops the process carries no line of the file's text. An alias or a tag that PyYAML does not know is not named either: a value written without quotes that starts with `*` or `!` is read as one.
 
    Kubernetes objects are not configuration and have their own readers: the files of a namespace folder and the rendered manifests (`core/kube_yaml.py`) and the policy bundle (`core/policybundle.py`).
 4. The files that the loader reads, and what happens when one is missing:
diff -u a/examples/local/adapters.py b/examples/local/adapters.py
--- a/examples/local/adapters.py
+++ b/examples/local/adapters.py
@@ -20,6 +20,7 @@
 import yaml
 
 from cmapi.core.capacity import CapacitySettings
+from cmapi.core.configfile import read_config
 from cmapi.core.ports import CapacityResult, Finding, PrRef
 from cmapi.core.tiers import qty
 
@@ -206,8 +207,8 @@
 class SimulatedCapacity:
     def __init__(self, clusters_yaml: str, cluster: KubeCluster):
         path = Path(clusters_yaml)
-        self.clusters = yaml.safe_load(path.read_text())["clusters"]
-        self.capacity = CapacitySettings(yaml.safe_load(path.with_name("capacity.yaml").read_text()))
+        self.clusters = read_config(path)["clusters"]
+        self.capacity = CapacitySettings(read_config(path.with_name("capacity.yaml")))
         self.k = cluster
 
     def check(self, cluster_id: str, environment: str, cpu_delta: float, memory_delta: float) -> CapacityResult:
diff -u a/examples/local/app.py b/examples/local/app.py
--- a/examples/local/app.py
+++ b/examples/local/app.py
@@ -37,6 +37,7 @@
 from adapters import KubeCluster, LocalGit, LocalValidator, SimulatedCapacity
 from cmapi.core.approvals import ApprovalLedger
 from cmapi.core.config import load_instance
+from cmapi.core.configfile import read_config
 from cmapi.core.errors import Problem
 from cmapi.core.identity.checks import resolve_requester
 from cmapi.core.identity.claims import Identity
@@ -51,7 +52,7 @@
 
 HERE = Path(__file__).resolve().parent
 CFG = load_instance(HERE / "config", HERE / "config/metadata-keys.yaml")
-CLUSTERS = yaml.safe_load((HERE / "config/clusters.yaml").read_text())["clusters"]
+CLUSTERS = read_config(HERE / "config/clusters.yaml")["clusters"]
 ISSUER = CFG.raw_instance["instance"]["auth"]["issuer"]
 AUDIENCE = CFG.raw_instance["instance"]["auth"]["audience"]
 JWKS = jwt.PyJWKClient(f"{ISSUER}/protocol/openid-connect/certs", cache_keys=True, lifespan=600)
```

## `r2-low-nonutf8.diff` (optional, on top)

```diff
diff -u a/cmapi/src/cmapi/core/config.py b/cmapi/src/cmapi/core/config.py
--- a/cmapi/src/cmapi/core/config.py
+++ b/cmapi/src/cmapi/core/config.py
@@ -38,7 +38,7 @@
 from cmapi.core.authz import DEFAULT_GROUP_PATH, RolePolicy, check_group_path
 from cmapi.core.cluster_tokens import TokenPolicy
 from cmapi.core.clustertls import ClusterTLSSettings
-from cmapi.core.configfile import ConfigError, parse_config
+from cmapi.core.configfile import ConfigError, parse_config, read_text
 from cmapi.core.errors import Problem
 from cmapi.core.giturl import GitConfigError, parse_remote
 from cmapi.core.http_settings import DEFAULT_MAX_REQUEST_BODY_BYTES, parse_http
@@ -88,7 +88,7 @@
 def _read(path: Path, name: str) -> tuple[dict, str]:
     """The content of one config file, and the hash of its text. A key written twice or a text that is not YAML is a
     ConfigError naming `name` and the line (core/configfile.py, #781)."""
-    text = path.read_text()
+    text = read_text(path, name)
     return parse_config(text, name) or {}, hashlib.sha256(text.encode()).hexdigest()[:16]
 
 
diff -u a/cmapi/src/cmapi/core/configfile.py b/cmapi/src/cmapi/core/configfile.py
--- a/cmapi/src/cmapi/core/configfile.py
+++ b/cmapi/src/cmapi/core/configfile.py
@@ -120,7 +120,19 @@
     return content
 
 
+def read_text(path: str | Path, name: str) -> str:
+    """The text of the config file at `path`. YAML is UTF-8 text here (YAML 1.2.2, 5.2: a processor "must support the UTF-8
+    and UTF-16 character encodings", and UTF-8 is the default), read as such whatever the process's locale is. A file in
+    another encoding, such as one saved as Latin-1 with an accented letter in a comment, is a ConfigError that names the file
+    and the line, instead of a UnicodeDecodeError that names neither."""
+    try:
+        return Path(path).read_text(encoding="utf-8")
+    except UnicodeDecodeError as exc:
+        line = exc.object[:exc.start].count(b"\n") + 1
+        raise ConfigError([f"{name}: line {line}: not UTF-8 text"]) from None
+
+
 def read_config(path: str | Path, name: str | None = None) -> Any:
     """The content of the config file at `path`, named `name` in each problem (the file's own name when not given)."""
-    path = Path(path)
-    return parse_config(path.read_text(), name or path.name)
+    name = name or Path(path).name
+    return parse_config(read_text(path, name), name)
diff -u a/cmapi/src/cmapi/core/registry.py b/cmapi/src/cmapi/core/registry.py
--- a/cmapi/src/cmapi/core/registry.py
+++ b/cmapi/src/cmapi/core/registry.py
@@ -48,7 +48,7 @@
 from cmapi.core.clients.redact import order_forms, redact, secret_forms
 from cmapi.core.clients.trust import Trust, file_context, require_https, trusted_context, valid_server_name
 from cmapi.core.cluster_tokens import READER_IDENTITY, ReaderGrant, TokenPolicy
-from cmapi.core.configfile import ConfigError, document
+from cmapi.core.configfile import ConfigError, document, read_text
 from cmapi.core.errors import Problem
 from cmapi.core.observability import CLUSTER_STATUS, CLUSTER_TLS_INSECURE, cluster_http_call, log, set_token_expiry
 from cmapi.core.sync import MODES as DELIVERY_MODES
@@ -322,7 +322,7 @@
                   token_defaults: TokenPolicy = TokenPolicy()) -> dict[str, ClusterPolicy]:
     """The clusters.yaml entries, each checked. A problem anywhere stops the start (ConfigError) with every problem of the
     file's shape named, and the first problem of each entry that has one."""
-    raw, twice = document(path.read_text(), "clusters.yaml")     # core/configfile.py, every config file's reader (#781)
+    raw, twice = document(read_text(path, "clusters.yaml"), "clusters.yaml")     # every config file's reader (#781)
     items, problems = _entries(raw)
     problems = twice + problems
     out: dict[str, ClusterPolicy] = {}
diff -u a/cmapi/tests/core/test_configfile_review_781.py b/cmapi/tests/core/test_configfile_review_781.py
--- a/cmapi/tests/core/test_configfile_review_781.py
+++ b/cmapi/tests/core/test_configfile_review_781.py
@@ -17,7 +17,7 @@
 import pytest
 
 from cmapi.core.config import load_instance
-from cmapi.core.configfile import ConfigError, parse_config
+from cmapi.core.configfile import ConfigError, parse_config, read_config
 
 SECRET = "hunter2-marker"
 
@@ -68,6 +68,16 @@
     assert err.value.problems == [f"sample.yaml: {problem}"]
 
 
+def test_a_file_that_is_not_utf8_is_a_config_error_with_its_line(tmp_path):
+    """A file saved as Latin-1: before, a UnicodeDecodeError that named no file left the loader."""
+    path = tmp_path / "instance.yaml"
+    path.write_bytes("instance:\n  name: nonprod   # caf\u00e9\n".encode("latin-1"))
+    for load in (lambda: load_instance(tmp_path, tmp_path / "metadata-keys.yaml"), lambda: read_config(path)):
+        with pytest.raises(ConfigError) as err:
+            load()
+        assert err.value.problems == ["instance.yaml: line 2: not UTF-8 text"]
+
+
 # ---- examples/local, the reference app, reads its clusters.yaml and capacity.yaml through the reader too
 
 @pytest.mark.parametrize("name, source, key", [
diff -u a/cmapi/tests/service/test_clusters_review_772.py b/cmapi/tests/service/test_clusters_review_772.py
--- a/cmapi/tests/service/test_clusters_review_772.py
+++ b/cmapi/tests/service/test_clusters_review_772.py
@@ -165,3 +165,12 @@
     guide = (ROOT / "docs/20-cluster-token-renewal.md").read_text()
     source = guide.split("# clusters.yaml, one cluster\n")[1].split("```")[0]
     assert load(tmp_path, source)["OCP_GF15"].cluster_tokens.duration == 3600
+
+
+def test_a_file_that_is_not_utf8_is_a_config_error(tmp_path):
+    """#781's review: a clusters.yaml saved as Latin-1 was a UnicodeDecodeError that named no file."""
+    path = tmp_path / "clusters.yaml"
+    path.write_bytes("clusters:\n  CRC: {environment: dev}   # caf\u00e9\n".encode("latin-1"))
+    with pytest.raises(ConfigError) as e:
+        load_policies(path, {"dev", "prod"})
+    assert e.value.problems == ["clusters.yaml: line 2: not UTF-8 text"]
```
