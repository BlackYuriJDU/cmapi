# Review of cmapi PR #788 and issue #781

**Request changes on `53f4365b`.** The PR closes the ordinary duplicate-key paths in the service. Two cases still matter for deployment. A mapping-form key can overwrite a policy field despite the check, and a startup traceback can print a line from `instance.yaml`. The accompanying patch addresses both and the other findings below. All 14 new regression cases failed on the unmodified PR code and passed with the patch.

## Findings

Locations refer to the PR head. The complete fix and named regression tests are in the patch at the end of this report.

| Severity | PR location | Scenario and effect | Fix and regression test |
|---|---|---|---|
| High | `cmapi/src/cmapi/core/configfile.py:93`, also lines 46–51 | For an invalid timestamp, the final exception message names the tag and line correctly. Formatting the chained exception also formats PyYAML's source mark, exposing the original line, including adjacent values. An invalid boolean can additionally expose its value through the underlying KeyError. The binary constructor embeds codec details directly in its problem text. A service or CLI that logs an uncaught startup exception can disclose configuration values. | Suppress source-bearing chains at the public boundary and translate binary conversion errors to the tag-only diagnostic. `test_formatted_startup_error_omits_config_values` exercises the actual instance loader, the public problem list and a formatted traceback using synthetic values for three tags. |
| High | `cmapi/src/cmapi/core/configfile.py:70`, also line 75 | The walk skips non-scalar keys. SafeLoader can construct a string from a tagged mapping containing its YAML value key. An ordinary policy field and that spelling of the same field therefore collapse to one entry without a duplicate diagnostic. Mappings nested inside keys of a `!!pairs` document also escape traversal. | Record written key occurrences during composition, then compare the values constructed by SafeLoader in each mapping. The tagged-string and nested-pairs rows of `test_duplicate_reports_its_written_line` both failed to raise on the head. |
| Medium | `cmapi/src/cmapi/core/configfile.py:71` | A single plain `=` is a legal mapping key for SafeLoader. The standalone pre-check constructs it before SafeLoader's value-tag normalization, so the PR rejects an otherwise readable file. Writing a second, quoted `"="` gets the wrong error and line. | Use the normalized key when checking identity. Covered by `test_single_equals_key_preserves_safe_loader_behavior` and the equals row of `test_duplicate_reports_its_written_line`. |
| Low | `cmapi/src/cmapi/core/configfile.py:73` | When the second occurrence is a scalar alias, the node's start mark points to the anchor declaration. The operator is sent to the wrong line. | Capture the event's line before resolving the alias. The alias row of `test_duplicate_reports_its_written_line` checks line 3, while the head reports line 1. |
| Medium | `cmapi/src/cmapi/core/configfile.py:48`, `:72`, `:87` | An empty explicitly tagged integer escapes as IndexError. A scalar key tagged as a sequence creates an unhashable placeholder in the pre-check and escapes as TypeError. A numeric Unicode escape outside the character range fails during composition and escapes the configuration error handler. These bypass callers' ConfigError handling and lose the file/line diagnostic. | Let mapping construction reject unhashable keys, and translate scalar conversion and scanner range errors at their source locations. The three rows of `test_malformed_input_names_file_and_line` check the exception class and full problem. |
| Medium | `examples/local/app.py:54`, `examples/local/adapters.py:209` and `:210` | The runnable reference app reads its own clusters and capacity with plain SafeLoader. A duplicate cluster or capacity setting is silently accepted. Its startup calls `load_instance`, and initializes Git after reading clusters. Running `build_context` against the same sample directory in a different process gives this entry point no protection. This exception falls outside the narrower `cmapi/src` claim. | Route all three reads through `read_config`. `test_local_app_checks_clusters_before_initializing_git` checks the startup order with Git stubbed. The two `test_local_capacity_reads_checked_config` cases exercise the adapter directly. |

## Reader behavior and upstream evidence

YAML 1.2.2 §3.2.1.1 describes a mapping “with the restriction that each of the keys is unique”. cmapi's practical identity rule uses Python dictionary equality after PyYAML resolves the key. Thus `true` and `yes` coincide under this loader. YAML 1.2.2 does not require that particular boolean resolution. [YAML 1.2.2 §3.2.1.1, consulted 2026-12-01](https://yaml.org/spec/1.2.2/#3211-nodes)

Both specified environments run PyYAML 6.0.2. Its base constructor checks hashability and executes `mapping[key] = value` in input order. Its safe constructor first flattens merges, using `node.value = merge + node.value`, and converts the special value-key tag to a string. Explicit fields therefore win over inherited fields. Repeated merge entries are applied in order, so two disjoint sources contribute both fields. When sources overlap, the later separate merge wins. A sequence under a single merge has its own reversed source ordering. The expensive-duplicate-check comment is inside the ordered-map constructor. [PyYAML 6.0.2 constructor.py, consulted 2026-12-01](https://github.com/yaml/pyyaml/blob/6.0.2/lib/yaml/constructor.py)

Checks on both the PR head and patched reader confirmed the following.

- Plain/quoted strings, `1`/`01`, and `true`/`yes` each produced one duplicate. A valid YAML set loaded, and a repeated set member was reported.
- A self-referential mapping with two further aliases retained object identity. Its one written duplicate produced exactly one diagnostic. Separate mappings can reuse the same key.
- Ordinary mapping and sequence keys each raised a marked ConfigError for an unhashable key. A second YAML document raised ConfigError on the document separator. The malformed explicit-tag case in the findings exercises a different constructor path.
- Explicit merge overrides and repeated merges matched SafeLoader. In particular, accepting two `<<` entries preserves the PR's compatibility rule. An overlapping inherited field still has only one value in the result.

## Loader coverage and compatibility

I inspected the exported sources directly. TokenSave serves a different project, reports 30 stale files there, and has no index for this export.

| Production entry point on PR head | Verified use |
|---|---|
| `core/config.py:92` | `_read` passes the text and logical file name to `parse_config` and hashes that same text. Covers instance, approval rules, tiers, expiration, authz roles, metadata keys at a configurable path, plugins and adoption. |
| `core/registry.py:325` | `load_policies` uses `document` and collects clusters.yaml duplicates alongside shape problems. |
| `core/context.py:92` | Optional capacity, analysis, placement and integrations all pass through `_yaml`. Missing or empty optional files still yield an empty dictionary. |
| `core/approvals.py:116`, `plugins/expiration/rules.py:126`, `core/metadata.py:892` | Each standalone load method uses `read_config` with its logical file name. |
| `core/tiers.py:324`, `tools/git_bootstrap.py:120` | TierCatalog wraps the problem list in CatalogError. Bootstrap reads instance.yaml through the shared reader. |

The re-export at `core/config.py:41` is the same class object as `core.configfile.ConfigError`, which derives from ValueError. TierCatalog's CatalogError also derives from ValueError. Existing repository handlers, including the OpenAPI tool, catch the intended classes. Fresh-interpreter imports passed in the core environment. External clients catching only PyYAML exceptions on malformed input would see the intentional public exception-type change.

The remaining executable YAML reads under `cmapi/src` have these inputs. Line numbers are relative to `cmapi/src/cmapi` at the PR head.

| Location | Input |
|---|---|
| `core/configfile.py:88` | cmapi's checked config reader itself |
| `core/kube_yaml.py:133`; callers in `core/pipeline.py:232,1067,1125,1131`, `core/sync.py:128,212`, `core/plan_read.py:86`, `core/validate/__init__.py:230,319`, `core/render/manifests.py:98,172`, `jobs/delivery.py:169` | Kubernetes objects in current/previous folders or rendered manifests |
| `core/policybundle.py:68,122`, `core/validate/__init__.py:407,417` | Kubernetes policy documents in the Kyverno bundle |
| `core/registry.py:422` | Directory import source's Kubernetes Secrets |
| `core/render/manifests.py:180` | In-memory deep copy of an object cmapi just serialized |
| `core/db/migrations/versions/0011_capacity_reservations.py:94` | Indirect call through `objects_of` on manifests in a stored plan |

## Shipped inputs and tests

All **49** nominated shipped YAML files loaded equal to plain SafeLoader on the head and with the patch, as did both Helm values files. Helm was installed. The CRC chart produced **nine** entries in the cmapi-config ConfigMap and each parsed identically. I also checked all nine embedded entries in each checked-in CRC and kind ConfigMap against SafeLoader with the patched reader. The PR tests load all three sample instances through `load_instance`.

I ran pytest in the requested environments from `export/cmapi`, one file per invocation. The new review tests were the only change present for their before run. The 84-case PR file and the 38-case clusters file passed both before and after the fix. The sole changed expectation in the latter is the invalid timestamp row at `tests/service/test_clusters_review_772.py:121`, which now requires line 1 and the timestamp tag.

| File | Result |
|---|---|
| core/test_configfile_review_781.py | 14 failed before, 14 passed after |
| service/test_config_twice_keys_781.py | 84 passed |
| service/test_clusters_review_772.py | 38 passed |
| service/test_clusters_keys_264.py | 26 passed |
| service/test_plugins_switch.py | 32 passed, 10 fixture errors. Sandbox refused PostgreSQL on 127.0.0.1 port 55432 with EPERM. |
| service/test_branch_name_in_url_path.py | 17 passed |
| service/test_openapi_render_337.py | 8 passed |
| service/test_git_trust.py | 2 passed, 3 failed at the local TLS server's socket bind with EPERM. |
| core/test_tiers.py | 66 passed |
| core/test_metadata_loader_shape_338.py | 50 passed |
| core/test_render_listquery_config.py | 30 passed |
| core/test_lifecycle_expiration.py | 25 passed |
| core/test_policygen.py | 9 passed, 26 skipped because the Kyverno CLI is absent |
| core/test_config_import_693.py | 9 passed |
| core/test_local_dry_run_613.py | 16 passed |

## Full fix and regression tests

The unified diff applies at the repository root of PR head `53f4365b`. A forward application check against `head/` and a reverse check against `export/` both passed. [Standalone unified diff](codex-fix.diff)

```diff
diff --git a/cmapi/src/cmapi/core/configfile.py b/cmapi/src/cmapi/core/configfile.py
index adb86d0..2f9c16b 100644
--- a/cmapi/src/cmapi/core/configfile.py
+++ b/cmapi/src/cmapi/core/configfile.py
@@ -17,12 +17,14 @@ so ConfigError lives here and core/config.py re-exports it.
 """
 from __future__ import annotations
 
+from collections.abc import Hashable
 from pathlib import Path
-from typing import Any, Iterator
+from typing import Any
 
 import yaml
 
 _MERGE = "tag:yaml.org,2002:merge"
+_VALUE = "tag:yaml.org,2002:value"
 
 
 class ConfigError(ValueError):
@@ -40,42 +42,64 @@ class _ConfigLoader(yaml.SafeLoader):
     ValueError from datetime.date, `!!bool maybe` KeyError (PyYAML 6.0.2, lib/yaml/constructor.py). They carry no line, and a
     KeyError's text is the value itself. core/kube_yaml.py's reader of manifests does the same (#680)."""
 
+    def __init__(self, text: str):
+        super().__init__(text)
+        self.written_keys: list[tuple[yaml.MappingNode, yaml.Node, int]] = []
+
+    def compose_node(self, parent, index):
+        # The composer consumes each written key once, including keys inside complex keys.
+        # An alias returns its anchor's node, so take the occurrence line before consuming it.
+        if isinstance(parent, yaml.MappingNode) and index is None:
+            line = self.peek_event().start_mark.line + 1
+            key = super().compose_node(parent, index)
+            if key.tag != _MERGE:
+                self.written_keys.append((parent, key, line))
+            return key
+        return super().compose_node(parent, index)
+
+    def read_document(self) -> tuple[Any, list[str]]:
+        try:
+            node = self.get_single_node()
+        except (ValueError, OverflowError):
+            # PyYAML scans a numeric Unicode escape with chr(), which can reject its code point.
+            raise yaml.scanner.ScannerError(None, None, "invalid Unicode escape", self.get_mark()) from None
+        if node is None:
+            return None, []
+
+        # PyYAML replaces this cache at the end of construct_document. Its entries are the
+        # actual keys after flatten_mapping has normalized the value tag (=) to a string.
+        objects = self.constructed_objects
+        content = self.construct_document(node)
+        twice = []
+        seen_by_mapping = {}
+        for parent, key, line in self.written_keys:
+            if key in objects:
+                built = objects[key]
+            elif key.tag == _VALUE:
+                built = key.value
+            else:
+                # A tagged collection may consume a child directly instead of constructing it.
+                built = self.construct_object(key)
+            if not isinstance(built, Hashable):  # !!pairs permits collection keys
+                continue
+            seen = seen_by_mapping.setdefault(parent, set())
+            if built in seen:
+                spelling = key.value if isinstance(key, yaml.ScalarNode) else str(built)
+                twice.append(f"line {line}: the key {spelling!r} is written twice in one mapping")
+            seen.add(built)
+        return content, twice
+
     def construct_object(self, node: yaml.Node, deep: bool = False) -> Any:
         try:
             return super().construct_object(node, deep=deep)
-        except yaml.YAMLError:
-            raise
-        except (ValueError, TypeError, KeyError, AttributeError) as exc:
-            # The tag's short name and the node's place only: never the value, which is the file's text.
-            raise yaml.constructor.ConstructorError(None, None, f"a value that is not a valid {node.tag.rsplit(':', 1)[-1]}",
-                                                    node.start_mark) from exc
-
-
-def _twice_written_keys(node: yaml.Node | None, done: set[int], keys: _ConfigLoader) -> Iterator[str]:
-    """Each key that a mapping of the file writes twice, with its line.
-
-    This reads the nodes that `yaml.compose` returns, where each mapping still holds the pairs as the file writes them. A
-    key that a merge (`<<: *base`) brings and the mapping writes again is therefore not a duplicate, and still overrides;
-    and a second `<<` is not one either, since SafeLoader applies every merge of a mapping.
-
-    Two keys are one key when the loaded mapping would keep only one of them: their values as SafeLoader builds them (with
-    `keys`) are equal. So a quoted "dev" and a plain dev are one key, and so are 1 and 01, as they are one entry of the dict
-    that `safe_load` returns."""
-    if node is None or id(node) in done:       # an alias (`*base`) is the node of its anchor: read once
-        return
-    done.add(id(node))
-    if isinstance(node, yaml.MappingNode):
-        seen: set[Any] = set()
-        for key, value in node.value:
-            if isinstance(key, yaml.ScalarNode) and key.tag != _MERGE:
-                built = keys.construct_object(key)
-                if built in seen:
-                    yield f"line {key.start_mark.line + 1}: the key {key.value!r} is written twice in one mapping"
-                seen.add(built)
-            yield from _twice_written_keys(value, done, keys)
-    elif isinstance(node, yaml.SequenceNode):
-        for item in node.value:
-            yield from _twice_written_keys(item, done, keys)
+        except yaml.constructor.ConstructorError:
+            # The binary constructor embeds the codec exception (including input) in its problem.
+            if node.tag != "tag:yaml.org,2002:binary":
+                raise
+        except (ValueError, TypeError, LookupError, AttributeError, OverflowError):
+            pass
+        tag = node.tag.rsplit(":", 1)[-1]
+        raise yaml.constructor.ConstructorError(None, None, f"a value that is not a valid {tag}", node.start_mark)
 
 
 def document(text: str, name: str) -> tuple[Any, list[str]]:
@@ -84,16 +108,19 @@ def document(text: str, name: str) -> tuple[Any, list[str]]:
     that holds a value its tag cannot build (a date such as 2026-13-45), is a ConfigError that names the file and the line,
     instead of PyYAML's own error."""
     try:
-        twice = list(_twice_written_keys(yaml.compose(text, Loader=yaml.SafeLoader), set(), _ConfigLoader("")))
-        return yaml.load(text, Loader=_ConfigLoader), twice
+        loader = _ConfigLoader(text)
+        try:
+            return loader.read_document()
+        finally:
+            loader.dispose()
     except yaml.YAMLError as exc:
         mark = getattr(exc, "problem_mark", None)
         where = f"line {mark.line + 1}: " if mark else ""
         why = getattr(exc, "problem", None) or exc
-        raise ConfigError([f"{name}: {where}not YAML that can be read: {why}"]) from exc
-    except RecursionError as exc:
-        # PyYAML's composer recurses once for each level of nesting, and so does the walk above.
-        raise ConfigError([f"{name}: not YAML that can be read: nested deeper than cmapi reads"]) from exc
+        raise ConfigError([f"{name}: {where}not YAML that can be read: {why}"]) from None
+    except RecursionError:
+        # PyYAML's composer recurses for each level of nesting.
+        raise ConfigError([f"{name}: not YAML that can be read: nested deeper than cmapi reads"]) from None
 
 
 def parse_config(text: str, name: str) -> Any:
diff --git a/cmapi/tests/core/test_configfile_review_781.py b/cmapi/tests/core/test_configfile_review_781.py
new file mode 100644
index 0000000..9cc7240
--- /dev/null
+++ b/cmapi/tests/core/test_configfile_review_781.py
@@ -0,0 +1,80 @@
+import runpy
+import shutil
+import traceback
+
+import pytest
+import yaml
+
+from cmapi.core.configfile import ConfigError, parse_config
+
+
+@pytest.mark.parametrize("source, line, key", [
+    ('label: &name dev\ndev: first\n*name: second\n', 3, "dev"),
+    ('=: first\n"=": second\n', 2, "="),
+    ('dev: first\n? !!str {=: dev}\n: second\n', 2, "dev"),
+    ('nested: !!pairs\n  - ? {item: first, item: second}\n    : value\n', 2, "item"),
+])
+def test_duplicate_reports_its_written_line(source, line, key):
+    with pytest.raises(ConfigError) as err:
+        parse_config(source, "sample.yaml")
+    assert err.value.problems == [f"sample.yaml: line {line}: the key {key!r} is written twice in one mapping"]
+
+
+def test_single_equals_key_preserves_safe_loader_behavior():
+    source = "=: value"
+    assert parse_config(source, "sample.yaml") == yaml.safe_load(source)
+
+
+@pytest.mark.parametrize("source, why", [
+    ("invalid: !!int ''", "a value that is not a valid int"),
+    ("!!seq scalar: value", "found unhashable key"),
+    (r'invalid: "\U00110000"', "invalid Unicode escape"),
+])
+def test_malformed_input_names_file_and_line(source, why):
+    with pytest.raises(ConfigError) as err:
+        parse_config("other: ok\n" + source, "sample.yaml")
+    assert err.value.problems == [f"sample.yaml: line 2: not YAML that can be read: {why}"]
+
+
+@pytest.mark.parametrize("tag, value", [("timestamp", "2026-13-45"), ("bool", "example-marker"), ("binary", "é")])
+def test_formatted_startup_error_omits_config_values(tmp_path, tag, value):
+    from cmapi.core.config import load_instance
+
+    (tmp_path / "instance.yaml").write_text(f"instance: {{field: !!{tag} {value}, other: adjacent-marker}}")
+    with pytest.raises(ConfigError) as err:
+        load_instance(tmp_path, tmp_path / "metadata-keys.yaml")
+    assert err.value.problems == [f"instance.yaml: line 1: not YAML that can be read: a value that is not a valid {tag}"]
+    rendered = "".join(traceback.format_exception(err.value))
+    assert value not in rendered
+    assert "adjacent-marker" not in rendered
+
+
+@pytest.mark.parametrize("name, source, key", [
+    ("clusters.yaml", "clusters: {}\nclusters: {}", "clusters"),
+    ("capacity.yaml", "overcommit: {}\novercommit: {}", "overcommit"),
+])
+def test_local_capacity_reads_checked_config(ex, monkeypatch, tmp_path, name, source, key):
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
+def test_local_app_checks_clusters_before_initializing_git(ex, monkeypatch, tmp_path):
+    local = ex / "local"
+    shutil.copy(local / "app.py", tmp_path)
+    shutil.copytree(local / "config", tmp_path / "config")
+    (tmp_path / "config/clusters.yaml").write_text("clusters: {}\nclusters: {}")
+    monkeypatch.syspath_prepend(str(local))
+    import adapters
+
+    monkeypatch.setattr(adapters, "LocalGit", lambda *args: pytest.fail("initialized Git with invalid clusters.yaml"))
+    with pytest.raises(ConfigError) as err:
+        runpy.run_path(str(tmp_path / "app.py"))
+    assert err.value.problems == ["clusters.yaml: line 2: the key 'clusters' is written twice in one mapping"]
diff --git a/examples/local/adapters.py b/examples/local/adapters.py
index 8212972..d67f6bb 100644
--- a/examples/local/adapters.py
+++ b/examples/local/adapters.py
@@ -20,6 +20,7 @@ from typing import Any, Mapping
 import yaml
 
 from cmapi.core.capacity import CapacitySettings
+from cmapi.core.configfile import read_config
 from cmapi.core.ports import CapacityResult, Finding, PrRef
 from cmapi.core.tiers import qty
 
@@ -206,8 +207,8 @@ class KubeCluster:
 class SimulatedCapacity:
     def __init__(self, clusters_yaml: str, cluster: KubeCluster):
         path = Path(clusters_yaml)
-        self.clusters = yaml.safe_load(path.read_text())["clusters"]
-        self.capacity = CapacitySettings(yaml.safe_load(path.with_name("capacity.yaml").read_text()))
+        self.clusters = read_config(path)["clusters"]
+        self.capacity = CapacitySettings(read_config(path.with_name("capacity.yaml")))
         self.k = cluster
 
     def check(self, cluster_id: str, environment: str, cpu_delta: float, memory_delta: float) -> CapacityResult:
diff --git a/examples/local/app.py b/examples/local/app.py
index 298b6eb..5061ae2 100644
--- a/examples/local/app.py
+++ b/examples/local/app.py
@@ -37,6 +37,7 @@ from fastapi.staticfiles import StaticFiles
 from adapters import KubeCluster, LocalGit, LocalValidator, SimulatedCapacity
 from cmapi.core.approvals import ApprovalLedger
 from cmapi.core.config import load_instance
+from cmapi.core.configfile import read_config
 from cmapi.core.errors import Problem
 from cmapi.core.identity.checks import resolve_requester
 from cmapi.core.identity.claims import Identity
@@ -51,7 +52,7 @@ from cmapi.plugins.expiration.rules import ExpiryInfo
 
 HERE = Path(__file__).resolve().parent
 CFG = load_instance(HERE / "config", HERE / "config/metadata-keys.yaml")
-CLUSTERS = yaml.safe_load((HERE / "config/clusters.yaml").read_text())["clusters"]
+CLUSTERS = read_config(HERE / "config/clusters.yaml")["clusters"]
 ISSUER = CFG.raw_instance["instance"]["auth"]["issuer"]
 AUDIENCE = CFG.raw_instance["instance"]["auth"]["audience"]
 JWKS = jwt.PyJWKClient(f"{ISSUER}/protocol/openid-connect/certs", cache_keys=True, lifespan=600)
```
