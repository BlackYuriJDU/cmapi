# PR #772 review · request changes

Reviewed `05148043` against `0030e34`. The shipped CRC and kind deployment policies load. Two configurations can still grant writes that the operator meant to disable. The change to the local capacity test also hides a regression in an existing service test. I reproduced the latter on main, the PR head and the proposed fix.

The new regression file went from **23 failed, 2 passed** on the PR head to **25 passed** with the fix. Paths and line numbers below refer to the supplied PR head. The appendix gives the implementation and tests in full patch form. The same patch is available as [codex-fix.diff](codex-fix.diff).

## Findings

| Severity | PR location | Failure, correction and regression test |
|---|---|---|
| High | `cmapi/src/cmapi/core/registry.py:366` | With `writes: "false"`, startup succeeds and constructs a policy with `writes=True`. The write gate therefore treats an otherwise eligible cluster as writable. This coercion predates the PR and contradicts its strict-type claim. Validate a boolean before constructing the policy. The quoted-false case in `test_mapping_field_types` failed before and passed after. |
| High | `cmapi/src/cmapi/core/registry.py:320` | Two mapping entries named CRC, the first with writes disabled and the second omitting writes, load as one writable CRC. By the time the loop checks `seen`, the first entry has disappeared. Repeated `writes` fields or repeated top-level `clusters` blocks also overwrite earlier settings. Check explicit keys during safe YAML construction, with line numbers, before expansion of merge keys. All three `test_duplicate_mapping_key` cases failed before and passed after. The separate positive merge-override case passed both times. |
| Medium | `cmapi/tests/service/test_ob3_capacity_302.py:93`, `examples/local/config/clusters.yaml:9` | The capacity test loads a rewritten copy, while `test_git_trust.py:162` passes the original directory to `build_context`. At `core/context.py:135` startup rejects `overcommit` and `targets` before the test can observe Git provider construction. The projection makes the capacity test green on this broken configuration. Move these two settings into a real environment-keyed local `capacity.yaml`, read it in the local simulator, and restore the shipped-file assertion. `test_local_directory_loads_as_shipped` failed before and passed after. The existing Git trust wiring test passed on main, failed on the PR and passed with the fix. The simulator's fits/warn/exceeded results passed before and after. |
| Medium | `cmapi/src/cmapi/core/registry.py:270`, `:334`, `:364` | An entry with an unknown key, unserved environment and all three reserved-field errors only reports the unknown key. A later invalid `clusterTokens` throws immediately and erases even that diagnostic. Duplicate list entries and entries missing an ID also skip independent checks. Collect independent entry diagnostics, retain token-policy errors in the same list, and validate both capacity resources and independent placement fields. `test_all_independent_problems` and `test_each_capacity_and_placement_field_is_checked` failed before and passed after. |
| Medium | `cmapi/src/cmapi/core/registry.py:303`, `:336`, `:346`, `:367` | A numeric, null or empty mapping ID creates a policy that a string import identity cannot address. An embedded `clusterId: OTHER` under CRC is silently ignored. An environment list raises `TypeError` at set membership, scalar labels can raise at `dict()`, and `placement: []` silently becomes an empty mapping. Mixed unknown placement-key types can also raise during sorting. Validate identity and field types before use and retain the error path. The three `test_mapping_id_is_text` cases and the corresponding `test_mapping_field_types` cases failed before and passed after. |
| Medium | `cmapi/src/cmapi/core/registry.py:292`, `:299`, `:320` | A generator writing `{}` or literal `null` silently removes the registry. Malformed YAML or a sequence used as a mapping key raises a YAML exception outside the documented `ConfigError` interface. Distinguish an empty document from an explicit null root, require the wrapper in a nonempty document, and wrap parse/construction failures with the filename. All four `test_unusable_document_names_the_file` cases failed before and passed after. This interprets the documented empty-file exception literally. Empty `clusters:`, list and mapping values remain supported. |
| Low | `docs/02-technical-design-v2.md:744`, `docs/18-configuration.md:980`, `docs/20-cluster-token-renewal.md:109` | Copying the design's named config gives a top-level list, `notify` and nonempty metadata. The configuration reference says its table exhausts the keys, but omits the working `clusterTokens` override. The renewal guide's cluster example uses `id` and omits the environment. Supply loadable examples, distinguish future notification behavior, and include the missing table row. The design example, reference-key equality and token-guide tests each failed before and passed after. The renewal-guide defect also exists on main. |

## Primary-source checks

YAML 1.2.2 §3.2.1.1 requires that “each of the keys is unique”. PyYAML 6.0.2, the version in the specified service environment, constructs each pair with `mapping[key] = value`. The duplicate tests use literal file text so that the duplicate reaches the parser. Both sources read 2026-12-01. [YAML representation graph](https://yaml.org/spec/1.2.2/#3211-nodes), [PyYAML mapping constructor](https://github.com/yaml/pyyaml/blob/6.0.2/lib/yaml/constructor.py#L126-L135).

## What passed on the PR head

- In isolation, a custom GitOps path, a trailing slash, an explicit null path, a non-poll signal, nonempty metadata and an unknown entry key are refused by the corresponding comparisons. The reserved-field diagnostics identify #766, #767 and #768. Omitting the path or specifying the exact folder gives the renderer's path. Omitted or explicit poll and empty or null metadata are accepted. See `cmapi/src/cmapi/core/render/manifests.py:69` and `cmapi/src/cmapi/jobs/watch_sync.py:3`.
- A top-level list, extra top-level keys, scalar `clusters`, nonmapping entries, a missing list ID, and duplicate IDs **in list form** are refused. An empty file, bare `clusters:`, `clusters: []` and `clusters: {}` give no policies. List and keyed entries both work. The author's isolated cases are green. Its aggregation test distributes one bad field apiece across two clusters.
- I searched all of `cmapi/src` for the removed names, attribute access, dynamic accesses and constructors. The sole production `ClusterPolicy(...)` call is keyword-based in `core/registry.py`. No reader of either removed attribute surfaced. The `sync_signal` schema field in `routers/admin.py` reports integrations settings. Other `.metadata` matches belong to instance config, plans, DB metadata or Kubernetes objects. Cluster selectors read labels in `core/approvals.py:276`, Thanos reads `policy.thanos_url` in `capacity/thanos.py:77`, and capacity reads placement in `core/capacity_backend.py:182`. The loader is called by startup and by `tools/openapi.py:70`.
- Docs/02 and docs/18 agree on the default folder, polling and the reserved metadata block. Their statements about reporting every problem overstate the PR implementation. The local adapter really does consume both extra settings (`examples/local/adapters.py:208`), and `examples/local/app.py:54` reads the cluster entries directly. That explains why the simulator works on the PR even as the service fixture breaks.

## File and render inventory

The repository snapshot had no TokenSave index. I searched the supplied export directly by filename and contents, including embedded ConfigMaps, values, code-generated fixtures and example snippets. The two standalone `clusters.yaml` files are the two examples below. The deployment audit uses the actual projected ConfigMap data and the allowed environments in its sibling `instance.yaml`.

| Files inspected | Result |
|---|---|
| `deploy/manifests/environments/kind/20-config.yaml` | Loaded KIND, dev, writable. |
| `deploy/manifests/environments/crc/20-config.yaml` | Loaded CRC, dev, writable and KIND_CMAPI_TEST, rnd, read-only. |
| `deploy/helm/cmapi/templates/config.yaml`, `deploy/helm/cmapi/values.yaml`, `deploy/helm/cmapi/values.schema.json`, `deploy/environments/crc.yaml` | The template writes `clusters: {{ toJson .Values.clusters }}`. I rendered both the default cluster value and the CRC overlay with Helm v4.3.1, extracted `data["clusters.yaml"]`, and ran the loader on both outputs. The default yields CRC alone. The full CRC render equals the plain CRC mapping, including the read-only second cluster. For the default-cluster run I removed only the cluster override from the CRC site values to supply the other required site inputs. Both renders used fixture digests and a dummy public certificate. The union of runtime entry keys in all four deployment checks is `environment, gitopsPath, labels, simulatedCapacity, writes`. Every key belongs to `CLUSTER_KEYS`. The chart schema describes the token override but leaves other entry properties open. |
| `examples/config/clusters.yaml` | Loaded OCP_GF1 in prod, including list ID, exact folder, poll, labels, null Thanos override and placement. |
| `examples/local/config/clusters.yaml`, `examples/local/app.py`, `examples/local/adapters.py` | All entry keys are supported. The two extra top-level settings break whole-file compatibility on the PR. |
| `docs/13-crc-deployment.md`, `deploy/tests/doc13-test.py` | Docs/13 lines 606 and 862 describe the two write settings. Both agree with the loaded CRC policy. The deployment check reads the environment from the mounted ConfigMap. |
| `docs/02-technical-design-v2.md`, `docs/18-configuration.md`, `docs/20-cluster-token-renewal.md` | See documentation finding. Separately loaded the clusters portion of the docs/18 Helm-values example with its instance token defaults. The per-cluster override resolves to 3,600 seconds and 20%. |
| `docs/01-design-and-architecture.md`, `docs/05-requirements-baseline.md` | Docs/01 shows the target classification and notify design. Docs/05 explicitly labels the earlier registration example `application.yml`. Neither generates a deployed policy. |
| `docs/reviews/2026-11-06-wave1-design/codex-design.md`, `docs/reviews/2026-11-06-wave1-design/opus-design.md` | Extracted and loaded both historical CRC ConfigMap snippets. |
| `examples/helm/values-kpi.yaml`, `docs/reviews/2026-11-17-issue-335/evidence/kind/values-kind-335.yaml`, `deploy/helm/cmapi-git/values.yaml`, `deploy/kyverno/crc-values.yaml`, `deploy/kyverno/kind-values.yaml` | No cluster-policy override. `examples/hub/cmapi-adoption-configmap.yaml` uses a separate `adoption.yaml` cluster-exclusion mapping. |
| Service fixture producers and modifiers under `cmapi/tests/service/` | `conftest.py`, `test_capacity_302.py`, `test_not_imported_404.py`, `test_revert_sizing.py`, `test_gitops_delivery_751.py`, `test_environment_not_served_417.py`, `test_token_renew_398.py`, `test_usage_review_707.py`, `test_clusters_keys_264.py`, `test_ob3_capacity_302.py`. Valid fixtures use accepted fields, including delivery, Thanos URL and token renewal. Negative cases deliberately supply bad values or unknown keys. |
| Service consumers checked under the same directory | `test_git_trust.py`, `test_crc_environment.py`, `test_plain_manifests.py`, `test_namespace_contract_479.py`, `test_openapi_render_337.py`, `test_reader_thanos_grants_724.py`, `test_capacity_reservations_62.py`, `test_capacity_unknown_393.py`, `test_placement_21.py`, `test_placement_review_21.py`, `test_self_service_adoption_739.py`. The Git trust test uses the original local file. The others consume existing fixtures or cluster state, inspect chart/plain output or exercise a downstream reader. |

## Test commands and results

Each invocation ran from its tree's `export/cmapi/`, with one file per pytest process. The before run copied only the new regression file onto the supplied head. The after runs used an isolated patched copy. For the Git trust comparison I also reconstructed main by reversing the supplied `pr.diff` in a separate copy.

```sh
# CMAPI_TEST_DATABASE_URL set to the dedicated cmapi_r772 URL specified in BRIEF.md.
export PYTHONPATH=src:tests/service
service_py=/Users/olasumbo/gitRepos/workbench/cmapi/wt-655-outputs/venv-merged/bin/python
core_py=/Users/olasumbo/gitRepos/workbench/cmapi/venv-ref/bin/python
"$service_py" -m pytest tests/service/test_clusters_review_772.py -q -W ignore -p no:cacheprovider
"$service_py" -m pytest tests/service/test_clusters_keys_264.py -q -W ignore -p no:cacheprovider
"$service_py" -m pytest tests/service/test_ob3_capacity_302.py -q -W ignore -p no:cacheprovider
"$service_py" -m pytest tests/service/test_git_trust.py -q -W ignore -p no:cacheprovider
"$core_py" -m pytest tests/core/test_render_listquery_config.py -q -W ignore -p no:cacheprovider
```

| File | PR head | With fix |
|---|---|---|
| `test_clusters_review_772.py` | 23 failed, 2 passed | 25 passed |
| `test_clusters_keys_264.py` | 26 passed | 26 passed |
| `test_ob3_capacity_302.py` | 11 passed with the rewritten local file | 11 passed with the shipped local file |
| `test_git_trust.py` | 4 failed, 1 passed | 3 failed, 2 passed |
| `test_render_listquery_config.py` | — | 30 passed |

The Git trust wiring test passed on reconstructed main. The three other Git trust failures occurred in all three trees while binding a local HTTPS listener (`PermissionError: [Errno 1] Operation not permitted`). A TCP probe to PostgreSQL at `127.0.0.1:55432` also returned errno 1. Database creation and database-backed integration tests were therefore unavailable. No live cluster or full suite was used.

I reran both Helm loads after applying the fixes. Both passed, and CRC remained identical to the plain mapping. The registry edits move citations in docs/21. I relocated them and ran `python3 scripts/doc-citations.py --check` in the patched export, which returned `0 problems`. Applying `git apply --check ../codex-fix.diff` from the supplied export succeeded.

## Full fixes and regression tests

The unified diff below uses paths relative to `export/`. It includes the local capacity migration, loader changes, documentation corrections, regression tests and relocated citations.

````diff
diff --git a/cmapi/src/cmapi/core/registry.py b/cmapi/src/cmapi/core/registry.py
index 98712b0..42fa326 100644
--- a/cmapi/src/cmapi/core/registry.py
+++ b/cmapi/src/cmapi/core/registry.py
@@ -31,6 +31,7 @@ import re
 import ssl
 import threading
 import time
+from collections.abc import Hashable
 from copy import copy, deepcopy
 from dataclasses import dataclass, field
 from datetime import datetime, timezone
@@ -200,51 +201,51 @@ def token_expiry(secret: Mapping[str, Any]) -> datetime | None:
     return parse_token_expiry(secret.get("annotations", {}).get("cmapi.net/token-expires-at"))
 
 
-def _size_problem(size: Any) -> str | None:
-    """Why a clusters.yaml `simulatedCapacity` cannot size a cluster, or None. The plan's check and GET /api/v1/capacity divide
-    by it and read both resources, so a missing resource, a value that is not a quantity, or 0 would fail each of them on every
-    call instead of once at the start (#302)."""
+def _size_problems(size: Any) -> Iterable[str]:
+    """Check both denominators used by planning and capacity reporting (#302)."""
     if not isinstance(size, Mapping):
-        return "must be a mapping of cpu and memory"
-    for r in ("cpu", "memory"):
-        if r not in size:
-            return f"has no {r}"
+        yield "must be a mapping of cpu and memory"
+        return
+    for resource in ("cpu", "memory"):
+        if resource not in size:
+            yield f"has no {resource}"
+            continue
         try:
-            value = qty(size[r])
+            value = qty(size[resource])
         except (TypeError, ValueError, ArithmeticError):
-            return f"{r} is not a Kubernetes quantity: {size[r]!r}"
+            yield f"{resource} is not a Kubernetes quantity: {size[resource]!r}"
+            continue
         if not value.is_finite() or value <= 0:
-            return f"{r} must be above 0, not {size[r]!r}"
-    return None
+            yield f"{resource} must be above 0, not {size[resource]!r}"
 
 
 PLACEMENT_KEYS = {"enabled", "maxNamespaces", "overcommit", "weight"}
 
 
-def _placement_problem(block: Any) -> str | None:
-    """Why a clusters.yaml `placement` block cannot be read, or None (#21; docs/02, "config/clusters.yaml": `enabled`,
-    `maxNamespaces`, `overcommit` "overrides the environment default", `weight` "0 to 2; biases the placement score")."""
+def _placement_problems(block: Any) -> Iterable[str]:
+    """Check the independent settings of the placement policy (#21)."""
     if not isinstance(block, Mapping):
-        return "must be a mapping"
-    unknown = sorted(set(block) - PLACEMENT_KEYS)
+        yield "must be a mapping"
+        return
+    unknown = sorted(map(str, set(block) - PLACEMENT_KEYS))
     if unknown:
-        return f"has unknown keys {unknown}; it takes {sorted(PLACEMENT_KEYS)}"
+        yield f"has unknown keys {unknown}; it takes {sorted(PLACEMENT_KEYS)}"
     if "enabled" in block and not isinstance(block["enabled"], bool):
-        return f"enabled must be true or false, not {block['enabled']!r}"
+        yield f"enabled must be true or false, not {block['enabled']!r}"
     m = block.get("maxNamespaces")
     if m is not None and (isinstance(m, bool) or not isinstance(m, int) or m < 1):
-        return f"maxNamespaces must be a whole number, 1 or more, not {m!r}"
+        yield f"maxNamespaces must be a whole number, 1 or more, not {m!r}"
     over = block.get("overcommit")
     if over is not None:
         if not isinstance(over, Mapping) or not set(over) <= {"cpu", "memory"} or not over:
-            return f"overcommit must be a mapping of cpu and memory, not {over!r}"
-        for r, v in over.items():
-            if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
-                return f"overcommit.{r} must be a number above 0, not {v!r}"
+            yield f"overcommit must be a mapping of cpu and memory, not {over!r}"
+        if isinstance(over, Mapping):
+            for r, v in over.items():
+                if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 < v < float("inf"):
+                    yield f"overcommit.{r} must be a number above 0, not {v!r}"
     w = block.get("weight", 1.0)
     if isinstance(w, bool) or not isinstance(w, (int, float)) or not 0 <= w <= 2:
-        return f"weight must be a number from 0 to 2, not {w!r}"
-    return None
+        yield f"weight must be a number from 0 to 2, not {w!r}"
 
 
 # Each key of a clusters.yaml entry, and what reads it (docs/18, "clusters.yaml and capacity.yaml"). Any other key is refused
@@ -260,28 +261,27 @@ SYNC_SIGNAL_ISSUE = "#767"
 CLUSTER_METADATA_ISSUE = "#768"
 
 
-def _not_built_problem(cid: str, e: Mapping[str, Any]) -> str | None:
-    """Why a key of the entry holds a value that cmapi would ignore, or None (#264)."""
+def _not_built_problems(cid: Any, e: Mapping[str, Any]) -> Iterable[str]:
+    """Report each reserved field whose configured value would be ignored."""
     folder = f"clusters/{cid}"
     path = e.get("gitopsPath", folder)
-    if path != folder:
+    if "gitopsPath" in e and (not isinstance(cid, str) or path != folder):
         # core/render/manifests.py `folder()`, the Git reads, the Argo CD Application and the confirming read all take
         # clusters/<clusterId>; another folder needs each of them to follow it.
-        return (f"gitopsPath {path!r} is not built: the folder of a cluster is always {folder} (core/render/manifests.py "
+        yield (f"gitopsPath {path!r} is not built: the folder of a cluster is always {folder} (core/render/manifests.py "
                 f"folder()); leave gitopsPath out or set it to {folder}. Another folder is {GITOPS_PATH_ISSUE}")
     signal = e.get("syncSignal", "poll")
     if signal != "poll":
         # The worker reads each merged request's objects on a poll (jobs/watch_sync.py); no signal is pushed to it.
         known = "notify is not built" if signal == "notify" else "the signals are poll and notify"
-        return (f"syncSignal {signal!r}: {known}; leave syncSignal out or set it to poll. notify for one cluster is "
+        yield (f"syncSignal {signal!r}: {known}; leave syncSignal out or set it to poll. notify for one cluster is "
                 f"{SYNC_SIGNAL_ISSUE}")
     meta = e.get("metadata")
     if meta not in (None, {}):
         # docs/02, "Cluster metadata": region, zones, datacenter, provider and labels that selectors read; none is built.
-        return (f"metadata is not built: no code reads a cluster's region, zones, datacenter, provider or labels from it; "
+        yield (f"metadata is not built: no code reads a cluster's region, zones, datacenter, provider or labels from it; "
                 f"use labels for what match.clusterSelector reads, and leave metadata out. Cluster metadata is "
                 f"{CLUSTER_METADATA_ISSUE}")
-    return None
 
 
 def _entries(raw: Any) -> tuple[list[tuple[Any, Any]], list[str]]:
@@ -296,6 +296,8 @@ def _entries(raw: Any) -> tuple[list[tuple[Any, Any]], list[str]]:
         return [], [f"the file is a mapping with the one key clusters, not {what}: write the entries under clusters:"]
     problems = [f"unknown top-level key {k!r}: the file has the one key clusters, and each cluster is an entry under it"
                 for k in raw if k != "clusters"]
+    if not raw:
+        problems.append("the file is missing the key clusters")
     entries = raw.get("clusters")
     if entries is None:
         return [], problems
@@ -304,68 +306,118 @@ def _entries(raw: Any) -> tuple[list[tuple[Any, Any]], list[str]]:
     if not isinstance(entries, list):
         return [], [*problems, f"clusters is a mapping of cluster ID to entry or a list of entries, not a "
                                f"{type(entries).__name__}"]
-    out = []
-    for i, e in enumerate(entries):
-        cid = e.get("clusterId") if isinstance(e, Mapping) else None
-        if not isinstance(cid, str) or not cid:
-            problems.append(f"clusters[{i}]: an entry of the list is a mapping with its clusterId")
-            continue
-        out.append((cid, e))
-    return out, problems
+    return [(e.get("clusterId") if isinstance(e, Mapping) else None, e) for e in entries], problems
+
+
+class _PolicyLoader(yaml.SafeLoader):
+    """Check explicit keys before PyYAML expands merges and constructs ordinary dicts."""
+
+    def __init__(self, text: str):
+        super().__init__(text)
+        self.problems: list[str] = []
+        self.checked: set[yaml.MappingNode] = set()
+
+    def flatten_mapping(self, node):
+        if node not in self.checked:
+            self.checked.add(node)
+            seen = set()
+            for key_node, _ in node.value:
+                if key_node.tag == "tag:yaml.org,2002:merge":
+                    key = ("merge",)
+                else:
+                    key = self.construct_object(key_node)
+                    if not isinstance(key, Hashable):
+                        # SafeLoader handles unsupported complex keys during construction.
+                        continue
+                if key in seen:
+                    self.problems.append(f"line {key_node.start_mark.line + 1}: duplicate key {key!r}")
+                seen.add(key)
+        super().flatten_mapping(node)
+
+
+def _policy_document(path: Path) -> tuple[Any, list[str]]:
+    try:
+        loader = _PolicyLoader(path.read_text())
+    except yaml.YAMLError as exc:
+        raise ConfigError(["clusters.yaml: invalid YAML input"]) from exc
+    try:
+        node = loader.get_single_node()
+        if node is None or (node.tag == "tag:yaml.org,2002:null" and node.value == ""):
+            return None, []
+        raw = loader.construct_document(node)
+        if raw is None:
+            loader.problems.append("expected the clusters mapping, found null")
+        return raw, loader.problems
+    except (yaml.YAMLError, ValueError, OverflowError) as exc:
+        mark = getattr(exc, "problem_mark", None)
+        location = f" at line {mark.line + 1}" if mark else ""
+        raise ConfigError([f"clusters.yaml: invalid YAML{location}"]) from exc
+    finally:
+        loader.dispose()
 
 
 def load_policies(path: Path, allowed_environments: set[str],
                   token_defaults: TokenPolicy = TokenPolicy()) -> dict[str, ClusterPolicy]:
     """The clusters.yaml entries, each checked: a problem anywhere stops the start with every problem named (ConfigError)."""
-    items, problems = _entries(yaml.safe_load(path.read_text()))
+    raw, problems = _policy_document(path)
+    items, shape_problems = _entries(raw)
+    problems.extend(shape_problems)
     out: dict[str, ClusterPolicy] = {}
     seen: set[str] = set()
-    for cid, e in items:
+    for i, (cid, e) in enumerate(items):
+        start = len(problems)
+        where = f"cluster {cid}"
+        if not isinstance(cid, str) or not cid:
+            if isinstance(raw["clusters"], list):
+                where = f"clusters[{i}]"
+                problems.append(f"{where}: an entry of the list is a mapping with its clusterId")
+            else:
+                problems.append(f"{where}: the clusterId mapping key must be non-empty text")
+        elif cid in seen:
+            problems.append(f"{where}: named twice")
+        else:
+            seen.add(cid)
         if not isinstance(e, Mapping):
-            problems.append(f"cluster {cid}: an entry is a mapping, not a {type(e).__name__}")
-            continue
-        if cid in seen:
-            problems.append(f"cluster {cid}: named twice")
+            problems.append(f"{where}: an entry is a mapping, not a {type(e).__name__}")
             continue
-        seen.add(cid)
+        if "clusterId" in e and cid != e["clusterId"]:
+            problems.append(f"{where}: clusterId must agree with the mapping key")
         unknown = sorted(map(str, set(e) - CLUSTER_KEYS))
         if unknown:
-            problems.append(f"cluster {cid}: unknown keys {unknown}; an entry takes {sorted(CLUSTER_KEYS)}")
-            continue
+            problems.append(f"{where}: unknown keys {unknown}; an entry takes {sorted(CLUSTER_KEYS)}")
         env = e.get("environment")
-        if env not in allowed_environments:
-            problems.append(f"cluster {cid}: environment {env!r} is not served by this instance")
-            continue
-        if (why := _not_built_problem(cid, e)) is not None:
-            problems.append(f"cluster {cid}: {why}")
-            continue
+        if not isinstance(env, str) or env not in allowed_environments:
+            problems.append(f"{where}: environment {env!r} is not served by this instance")
+        problems.extend(f"{where}: {why}" for why in _not_built_problems(cid, e))
+        writes = e.get("writes", True)
+        if not isinstance(writes, bool):
+            problems.append(f"{where}: writes must be true or false")
+        labels = e.get("labels", {})
+        if not isinstance(labels, Mapping) or any(not isinstance(k, str) or not isinstance(v, str)
+                                                  for k, v in labels.items()):
+            problems.append(f"{where}: labels must be a mapping of text keys to text values")
         size = e.get("simulatedCapacity")
-        if size is not None and (why := _size_problem(size)):
-            problems.append(f"cluster {cid}: simulatedCapacity {why}")
-            continue
-        if (why := _placement_problem(e.get("placement") or {})) is not None:
-            problems.append(f"cluster {cid}: placement {why}")
-            continue
-        if e.get("delivery") is not None and e.get("delivery") not in DELIVERY_MODES:
-            # Before #751 another value ran as argocd: the watch's else branch took it.
-            problems.append(f"cluster {cid}: delivery must be one of {', '.join(DELIVERY_MODES)}, not {e.get('delivery')!r}")
-            continue
+        if size is not None:
+            problems.extend(f"{where}: simulatedCapacity {why}" for why in _size_problems(size))
+        placement = e.get("placement", {})
+        problems.extend(f"{where}: placement {why}" for why in _placement_problems(placement))
+        delivery = e.get("delivery")
+        if delivery is not None and delivery not in DELIVERY_MODES:
+            problems.append(f"{where}: delivery must be one of {', '.join(DELIVERY_MODES)}, not {delivery!r}")
         thanos_url = e.get("thanosUrl")
         if thanos_url is not None:
-            # The reader's token goes to it (capacity/thanos.py): never in clear text, nor as Basic auth from a userinfo (#310).
             try:
                 require_https(thanos_url if isinstance(thanos_url, str) else "", "thanosUrl")
             except ValueError as exc:
-                problems.append(f"cluster {cid}: {exc}")
-                continue
+                problems.append(f"{where}: {exc}")
         try:
             tokens = token_defaults.override(e.get("clusterTokens", {}))
         except ValueError as exc:
-            raise ConfigError([f"clusters.yaml: {cid}.clusterTokens: {exc}"]) from exc
-        out[cid] = ClusterPolicy(cluster_id=cid, environment=env, gitops_path=f"clusters/{cid}",
-                                 writes=bool(e.get("writes", True)), delivery=e.get("delivery"), thanos_url=e.get("thanosUrl"),
-                                 labels=dict(e.get("labels") or {}), cluster_tokens=tokens,
-                                 placement=dict(e.get("placement") or {}), simulated_capacity=e.get("simulatedCapacity"))
+            problems.append(f"{cid}.clusterTokens: {exc}")
+        if len(problems) == start:
+            out[cid] = ClusterPolicy(cluster_id=cid, environment=env, gitops_path=f"clusters/{cid}", writes=writes,
+                                     delivery=delivery, thanos_url=thanos_url, labels=dict(labels), cluster_tokens=tokens,
+                                     placement=dict(placement), simulated_capacity=size)
     if problems:
         raise ConfigError([f"clusters.yaml: {p}" for p in problems])
     return out
diff --git a/cmapi/tests/service/test_clusters_review_772.py b/cmapi/tests/service/test_clusters_review_772.py
new file mode 100644
index 0000000..06347d4
--- /dev/null
+++ b/cmapi/tests/service/test_clusters_review_772.py
@@ -0,0 +1,130 @@
+import re
+from pathlib import Path
+
+import pytest
+import yaml
+
+from cmapi.core.config import ConfigError
+from cmapi.core.registry import CLUSTER_KEYS, load_policies
+
+
+ROOT = Path(__file__).resolve().parents[3]
+
+
+def load(tmp_path, source):
+    path = tmp_path / "clusters.yaml"
+    path.write_text(source)
+    return load_policies(path, {"dev", "prod"})
+
+
+@pytest.mark.parametrize("source, key", [
+    ("clusters:\n  CRC: {environment: dev, writes: false}\n  CRC: {environment: dev}", "CRC"),
+    ("clusters: {CRC: {environment: dev, writes: false, writes: true}}", "writes"),
+    ("clusters: {CRC: {environment: dev}}\nclusters: {}", "clusters"),
+])
+def test_duplicate_mapping_key(tmp_path, source, key):
+    with pytest.raises(ConfigError, match=f"duplicate key '{key}'"):
+        load(tmp_path, source)
+
+
+def test_merge_override_is_explicit_and_valid(tmp_path):
+    policies = load(tmp_path, "clusters: {A: &base {environment: dev, writes: false}, B: {<<: *base, writes: true}}")
+    assert policies["A"].writes is False and policies["B"].writes is True
+
+
+@pytest.mark.parametrize("fields, expected", [
+    ('writes: "false"', "writes"),
+    ("environment: []", "environment"),
+    ("labels: 3", "labels"),
+    ("labels: {team: [ops]}", "labels"),
+    ("placement: []", "placement"),
+    ("placement: {1: true, typo: true}", "placement"),
+    ("clusterId: OTHER", "clusterId"),
+])
+def test_mapping_field_types(tmp_path, fields, expected):
+    entry = {"environment": "dev", **yaml.safe_load(fields)}
+    with pytest.raises(ConfigError, match=expected):
+        load(tmp_path, yaml.safe_dump({"clusters": {"CRC": entry}}))
+
+
+@pytest.mark.parametrize("key", ["null", "42", "''"])
+def test_mapping_id_is_text(tmp_path, key):
+    with pytest.raises(ConfigError, match="clusterId"):
+        load(tmp_path, f"clusters: {{{key}: {{environment: dev}}}}")
+
+
+@pytest.mark.parametrize("source", ["{}", "null", "clusters: [", "clusters: {[a,b]: {}}"])
+def test_unusable_document_names_the_file(tmp_path, source):
+    with pytest.raises(ConfigError, match="clusters.yaml"):
+        load(tmp_path, source)
+
+
+def test_all_independent_problems(tmp_path):
+    source = """other: {}
+clusters:
+  - clusterId: A
+    environment: unknown
+    typo: true
+    gitopsPath: elsewhere
+    syncSignal: notify
+    metadata: {region: west}
+    clusterTokens: {duration: wrong}
+  - {clusterId: A, environment: dev, delivery: push}
+  - {environment: dev, extra: 123}
+  - {clusterId: B, environment: dev, clusterTokens: false}
+  - {clusterId: C, environment: dev, delivery: nope}
+"""
+    with pytest.raises(ConfigError) as error:
+        load(tmp_path, source)
+    for issue in ("other", "unknown keys ['typo']", "environment 'unknown'", "#766", "#767", "#768",
+                  "A.clusterTokens", "named twice", "cluster A: delivery", "clusters[2]", "unknown keys ['extra']",
+                  "B.clusterTokens", "cluster C: delivery"):
+        assert issue in str(error.value)
+
+
+def test_local_directory_loads_as_shipped():
+    policies = load_policies(ROOT / "examples/local/config/clusters.yaml", {"dev", "rnd"})
+    assert policies["OCP_LOCAL"].simulated_capacity == {"cpu": 64, "memory": "256Gi"}
+
+
+def test_configuration_reference_lists_every_cluster_key():
+    reference = (ROOT / "docs/18-configuration.md").read_text().split("Each cluster has:")[1]
+    table = reference.split("`capacity.yaml` keys")[0]
+    assert set(re.findall(r"^\| `(\w+)` \|", table, re.M)) == CLUSTER_KEYS
+
+
+def test_token_renewal_guide_cluster_example(tmp_path):
+    guide = (ROOT / "docs/20-cluster-token-renewal.md").read_text()
+    source = guide.split("# clusters.yaml, one cluster\n")[1].split("```")[0]
+    assert load(tmp_path, source)["OCP_GF15"].cluster_tokens.duration == 3600
+
+
+def test_design_cluster_example_loads(tmp_path):
+    doc = (ROOT / "docs/02-technical-design-v2.md").read_text()
+    source = doc.split("# config/clusters.yaml: policy and classification per cluster")[1].split("\n", 1)[1].split("```")[0]
+    assert load(tmp_path, source)["OCP_GF1"].environment == "prod"
+
+
+def test_each_capacity_and_placement_field_is_checked(tmp_path):
+    with pytest.raises(ConfigError) as error:
+        load(tmp_path, """clusters:
+  CRC:
+    environment: dev
+    simulatedCapacity: {cpu: 0}
+    placement: {enabled: 1, maxNamespaces: 0, weight: 9, overcommit: {cpu: -1, memory: 0}}
+""")
+    for issue in ("cpu must be above 0", "has no memory", "enabled must", "maxNamespaces must",
+                  "weight must", "overcommit.cpu", "overcommit.memory"):
+        assert issue in str(error.value)
+
+
+def test_local_capacity_keeps_its_size_and_thresholds(monkeypatch):
+    from types import SimpleNamespace
+
+    monkeypatch.syspath_prepend(str(ROOT / "examples/local"))
+    from adapters import SimulatedCapacity
+
+    capacity = SimulatedCapacity(str(ROOT / "examples/local/config/clusters.yaml"),
+                                 SimpleNamespace(managed_namespaces=lambda: []))
+    for cpu, status in [(100, "fits"), (110, "warn"), (129, "exceeded")]:
+        assert capacity.check("OCP_LOCAL", "dev", cpu, 0).status == status
diff --git a/cmapi/tests/service/test_ob3_capacity_302.py b/cmapi/tests/service/test_ob3_capacity_302.py
index 96495d9..f34b5d5 100644
--- a/cmapi/tests/service/test_ob3_capacity_302.py
+++ b/cmapi/tests/service/test_ob3_capacity_302.py
@@ -88,12 +88,7 @@ def test_the_example_and_deployed_capacity_and_clusters_files_still_load(tmp_pat
         f = tmp_path / f"{env}-clusters.yaml"
         f.write_text(cm["data"]["clusters.yaml"])
         assert load_policies(f, {"dev", "rnd"})
-    # The local reference app's file (examples/local/app.py, adapters.py) also holds its own capacity keys, overcommit and
-    # targets, which cmapi reads from capacity.yaml and refuses in its clusters.yaml (#264): its clusters still load.
-    local = yaml.safe_load((ROOT / "examples/local/config/clusters.yaml").read_text())
-    f = tmp_path / "local-clusters.yaml"
-    f.write_text(yaml.safe_dump({"clusters": local["clusters"]}))
-    assert load_policies(f, {"dev", "rnd"})
+    assert load_policies(ROOT / "examples/local/config/clusters.yaml", {"dev", "rnd"})
     assert load_policies(ROOT / "examples/config/clusters.yaml", {"prod"})
 
 
diff --git a/docs/02-technical-design-v2.md b/docs/02-technical-design-v2.md
index 02f0eaf..9de470a 100644
--- a/docs/02-technical-design-v2.md
+++ b/docs/02-technical-design-v2.md
@@ -742,25 +742,21 @@ An imported cluster with no clusters.yaml entry is read-only: reads work, and wr
 
 ```yaml
 # config/clusters.yaml: policy and classification per cluster; connections come from imports
-- clusterId: OCP_GF1
-  environment: prod
-  gitopsPath: clusters/OCP_GF1
-  writes: true
-  syncSignal: notify
-  metadata:
-    region: us-central
-    zones: [us-central-1a, us-central-1b, us-central-1c]
-    datacenter: dfw-dc2
-    provider: vsphere
-    labels:                          # free-form, same key and value rules as namespace labels
+clusters:
+  - clusterId: OCP_GF1
+    environment: prod
+    gitopsPath: clusters/OCP_GF1
+    writes: true
+    syncSignal: poll
+    labels:
       business-unit: commercial
       data-classification: internal
       gpu: "false"
-  placement:
-    enabled: true                    # false: never chosen (draining, maintenance, full)
-    maxNamespaces: 400
-    overcommit: {cpu: 1.0, memory: 1.0}   # overrides the environment default
-    weight: 1.0                      # 0 to 2; biases the placement score
+    placement:
+      enabled: true
+      maxNamespaces: 400
+      overcommit: {cpu: 1.0, memory: 1.0}
+      weight: 1.0
 ```
 
 **Validation.** region, datacenter and provider are DNS labels. zones is a non-empty list of unique DNS labels. labels keys and values follow the Kubernetes rules in core/metadata.py. The keys region, zone, environment, provider and datacenter are refused inside labels, so the standard fields cannot be shadowed. A bad entry fails /admin/reload and CI on the config repository, and the previous configuration stays in force. (Built: no reload exists, docs/18, "How cmapi reads its configuration". A bad `environment` or `simulatedCapacity` stops the start.)
@@ -2576,7 +2572,7 @@ cmapi runs fully with no Argo Workflows, no Argo Events and no Argo CD Notificat
 
 Argo CD Notifications ships with OpenShift GitOps, so it is the cheapest to switch on, but it is still switched on per cluster.
 
-**Configuration.** One file, read at startup and on /admin/reload. A cluster's entry in clusters.yaml can override the sync signal, so notifications roll out one cluster at a time.
+**Configuration.** One file, read at startup and on /admin/reload. Per-cluster notification overrides are proposed in #767. The current loader accepts only poll.
 
 ```yaml
 # config/integrations.yaml
diff --git a/docs/18-configuration.md b/docs/18-configuration.md
index 8f34cb9..7487dd5 100644
--- a/docs/18-configuration.md
+++ b/docs/18-configuration.md
@@ -983,6 +983,7 @@ A duration is a number with `s`, `m` or `h`, or a whole number of seconds (`_sec
 |---|---|---|---|
 | `clusterId` | text | None | The ID, in the list form |
 | `environment` | text | None. Needed | An environment that the instance serves. Another value stops the start (`load_policies`), before imports are checked. The import Secret does not supply an environment |
+| `clusterTokens` | mapping | Instance token policy | Override duration or renewal for this cluster (see “Cluster import token lifetime”) |
 | `gitopsPath` | text | `clusters/<clusterId>` | Shown in `GET /api/v1/clusters`. The folder is always `clusters/<clusterId>/namespaces/<namespace>/` (`folder`, `core/render/manifests.py`), so any other value stops the start (#264); another folder is #766 |
 | `writes` | boolean | `true` | `false` makes the cluster read only |
 | `syncSignal` | `poll` | `poll` | The worker polls each merged request (`jobs/watch_sync.py`), so `poll` is the only value; `notify` and any other stop the start (#264). `notify` for one cluster is #767 |
diff --git a/docs/20-cluster-token-renewal.md b/docs/20-cluster-token-renewal.md
index 9bcc90e..7cd2a7f 100644
--- a/docs/20-cluster-token-renewal.md
+++ b/docs/20-cluster-token-renewal.md
@@ -104,9 +104,13 @@ duration 20 min, 20 % -> window 4 min  -> 16 min, but the floor is exp - 10 min
 ```yaml
 instance:
   clusterTokens: {duration: 7d, renewBeforePercentage: 20}   # the default when the key is absent
+```
+
+```yaml
 # clusters.yaml, one cluster
 clusters:
-  - id: OCP_GF15
+  - clusterId: OCP_GF15
+    environment: prod
     clusterTokens: {duration: 1h, renewBefore: 15m}
 ```
 
diff --git a/docs/21-usage-from-thanos.md b/docs/21-usage-from-thanos.md
index 7a80dde..368d4b1 100644
--- a/docs/21-usage-from-thanos.md
+++ b/docs/21-usage-from-thanos.md
@@ -46,7 +46,7 @@ NOT YET PROVEN LIVE: CRC run 45 (since #726 and #734 merged, nothing has run on
   client) reads the Route again and a dropped one is forgotten (`:35-36`). A Route that cannot be read, or that has no host,
   makes the usage unavailable, with the cause (`:46-52`).
 - **A `thanosUrl` in `clusters.yaml` overrides the Route** (`:39-40`), and then the Route is neither read nor reviewed
-  (`cmapi/src/cmapi/core/registry.py:703`). `docs/18-configuration.md` ("thanosUrl") says what the value must be: an https
+  (`cmapi/src/cmapi/core/registry.py:755`). `docs/18-configuration.md` ("thanosUrl") says what the value must be: an https
   URL with a host and no user information, because the reader's token goes to it.
 - **Each call is one instant query**, `GET /api/v1/query`, with `partial_response=false`, `dedup=true` and a `timeout`
   parameter equal to the caller's own (`cmapi/src/cmapi/capacity/thanos.py:79-80`). The live timeout is 10 seconds for a plan
@@ -115,7 +115,7 @@ from the file. The file also creates the Namespace `cmapi-system` and the Servic
 
 | Rule | API group and resources | Verbs | Why cmapi needs it |
 |---|---|---|---|
-| 1 (`examples/baseline/cmapi-reader-rbac.yaml:23-25`) | core: `namespaces`, `nodes`, `resourcequotas`, `limitranges`, `serviceaccounts` | get, list, watch | Namespaces, ResourceQuotas and LimitRanges are the kinds `WatchCache` watches (`cmapi/src/cmapi/core/clients/kube.py:402`), and check 6 lists Namespaces (`cmapi/src/cmapi/core/registry.py:678`). `NodeCache` watches Nodes (`cmapi/src/cmapi/core/clients/nodes.py:33`, `:114`). The adoption plan lists a namespace's ServiceAccounts to count what stays unmanaged: `Pipeline._unadopted_counts` (`cmapi/src/cmapi/core/pipeline.py:670-680`), over `UNADOPTED_KINDS` (`cmapi/src/cmapi/core/adoption.py:43`) |
+| 1 (`examples/baseline/cmapi-reader-rbac.yaml:23-25`) | core: `namespaces`, `nodes`, `resourcequotas`, `limitranges`, `serviceaccounts` | get, list, watch | Namespaces, ResourceQuotas and LimitRanges are the kinds `WatchCache` watches (`cmapi/src/cmapi/core/clients/kube.py:402`), and check 6 lists Namespaces (`cmapi/src/cmapi/core/registry.py:730`). `NodeCache` watches Nodes (`cmapi/src/cmapi/core/clients/nodes.py:33`, `:114`). The adoption plan lists a namespace's ServiceAccounts to count what stays unmanaged: `Pipeline._unadopted_counts` (`cmapi/src/cmapi/core/pipeline.py:670-680`), over `UNADOPTED_KINDS` (`cmapi/src/cmapi/core/adoption.py:43`) |
 | 2 (`examples/baseline/cmapi-reader-rbac.yaml:26-28`) | core: `pods`, `persistentvolumeclaims` | list | The delete thresholds count a namespace's pods and PVCs: `Pipeline.workload_counts` (`cmapi/src/cmapi/core/pipeline.py:256-262`) |
 | 3 (`examples/baseline/cmapi-reader-rbac.yaml:29-31`) | `rbac.authorization.k8s.io`: `roles`, `rolebindings`, `clusterroles`, `clusterrolebindings` | get, list, watch | The adoption plan lists a namespace's RoleBindings in the same count: `Pipeline._unadopted_counts` (`cmapi/src/cmapi/core/pipeline.py:670-680`). No code reads the other three today |
 | 4 (`examples/baseline/cmapi-reader-rbac.yaml:32-34`) | `security.openshift.io`: `securitycontextconstraints` | get, list, watch | No code reads it today |
@@ -173,14 +173,14 @@ calls, and is not the baseline:
 ## Checked at onboarding
 
 With `usage.source: thanos`, the registry builds its import check with the usage grants on
-(`cmapi/src/cmapi/capacity/usage.py:307-327`, `cmapi/src/cmapi/core/registry.py:616`). After the six checks pass, the
-cluster's import check runs `ClusterRegistry._usage_grants` (`cmapi/src/cmapi/core/registry.py:689-717`):
+(`cmapi/src/cmapi/capacity/usage.py:307-327`, `cmapi/src/cmapi/core/registry.py:668`). After the six checks pass, the
+cluster's import check runs `ClusterRegistry._usage_grants` (`cmapi/src/cmapi/core/registry.py:741-769`):
 
 1. **Discovery** of `monitoring.coreos.com/v1` (`cmapi/src/cmapi/core/clients/kube.py:300-306`).
 2. **One LocalSubjectAccessReview per grant**, in `openshift-monitoring`: `get` on the Route `thanos-querier` (skipped with a
-   `thanosUrl`), and `get` on `prometheuses/api` `k8s` (`cmapi/src/cmapi/core/registry.py:60-68`, `:703`). Each names the
+   `thanosUrl`), and `get` on `prometheuses/api` `k8s` (`cmapi/src/cmapi/core/registry.py:61-69`, `:755`). Each names the
    user `system:serviceaccount:cmapi-system:cmapi-reader` with the groups `system:serviceaccounts` and
-   `system:serviceaccounts:cmapi-system`, and never `system:authenticated` (`:70-72`). The API server judges a review's user
+   `system:serviceaccounts:cmapi-system`, and never `system:authenticated` (`:71-73`). The API server judges a review's user
    and groups as written, so a grant to every user, such as CRC's `cluster-monitoring-view` binding of another project,
    does not count (`cmapi/src/cmapi/core/clients/kube.py:274-284`). A live query could not tell: kube-rbac-proxy reviews
    the token's own user with all its groups.
@@ -189,13 +189,13 @@ The outcomes:
 
 | Outcome | Finding | The cluster | Fix text |
 |---|---|---|---|
-| A grant is missing | `usage: missing grant in openshift-monitoring: <grant and its baseline objects>` (`cmapi/src/cmapi/core/registry.py:711`) | stays `connected`; its usage is unavailable; Thanos is not queried | "Apply the reader's openshift-monitoring grants of examples/baseline/cmapi-reader-rbac.yaml on the cluster; until then its usage is unavailable." (`:76-77`, `:146`) |
-| The review itself is refused (403) | `usage: the reader's grants could not be checked: missing grant in openshift-monitoring: create localsubjectaccessreviews (Role and RoleBinding cmapi-reader-grant-check)` (`:712-714`) | the same | the same: a grant that cannot be checked is not taken as held |
-| The review is inconclusive: an error, or an `evaluationError` with no allow | `usage: the reader's grants could not be checked: ...` (`:708-709`, `:715-716`) | the same | "Check the cluster's API server and its authorizers; the next import check, or :probe, asks again." (`:143-145`); the next check retries, and a `:probe` rechecks (`cmapi/src/cmapi/core/registry.py:845-851`) |
-| No monitoring (kind) | `usage: the cluster serves no monitoring.coreos.com/v1, so it has no OpenShift monitoring` (`:75`, `:699-700`) | the same | "No grant can fix this: the cluster has no OpenShift monitoring, so its usage stays unavailable." (`:141-142`) |
+| A grant is missing | `usage: missing grant in openshift-monitoring: <grant and its baseline objects>` (`cmapi/src/cmapi/core/registry.py:763`) | stays `connected`; its usage is unavailable; Thanos is not queried | "Apply the reader's openshift-monitoring grants of examples/baseline/cmapi-reader-rbac.yaml on the cluster; until then its usage is unavailable." (`:77-78`, `:147`) |
+| The review itself is refused (403) | `usage: the reader's grants could not be checked: missing grant in openshift-monitoring: create localsubjectaccessreviews (Role and RoleBinding cmapi-reader-grant-check)` (`:764-766`) | the same | the same: a grant that cannot be checked is not taken as held |
+| The review is inconclusive: an error, or an `evaluationError` with no allow | `usage: the reader's grants could not be checked: ...` (`:760-761`, `:767-768`) | the same | "Check the cluster's API server and its authorizers; the next import check, or :probe, asks again." (`:144-146`); the next check retries, and a `:probe` rechecks (`cmapi/src/cmapi/core/registry.py:897-903`) |
+| No monitoring (kind) | `usage: the cluster serves no monitoring.coreos.com/v1, so it has no OpenShift monitoring` (`:76`, `:751-752`) | the same | "No grant can fix this: the cluster has no OpenShift monitoring, so its usage stays unavailable." (`:142-143`) |
 
 The registry publishes a cluster's new client and the findings of its own check together, under its lock, so no query uses
-a client whose grants were not yet checked (`cmapi/src/cmapi/core/registry.py:622-628`). The findings are redacted before
+a client whose grants were not yet checked (`cmapi/src/cmapi/core/registry.py:674-680`). The findings are redacted before
 they are kept. While any finding stands, `ThanosQuerier.query` refuses before it reads the Route or sends a request
 (`cmapi/src/cmapi/capacity/thanos.py:66-77`, `:94-98`). With `usage.source: none` (the default) the check is not made
 (`cmapi/src/cmapi/capacity/usage.py:323-324`).
diff --git a/docs/citations.lock.json b/docs/citations.lock.json
index a978da5..5e3b4fa 100644
--- a/docs/citations.lock.json
+++ b/docs/citations.lock.json
@@ -1582,19 +1582,19 @@
   "                out[kind] = None",
   "        return out"
  ],
- "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|141-142": [
+ "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|142-143": [
   "            if finding == USAGE_NO_MONITORING:",
   "                return \"No grant can fix this: the cluster has no OpenShift monitoring, so its usage stays unavailable.\""
  ],
- "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|143-145": [
+ "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|144-146": [
   "            if finding.startswith(USAGE_UNCHECKED) and GRANT_CHECK not in finding:",
   "                # The API server or one of its authorizers failed, which no grant fixes (#724): the next check asks again.",
   "                return \"Check the cluster's API server and its authorizers; the next import check, or :probe, asks again.\""
  ],
- "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|146-146": [
+ "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|147-147": [
   "            return USAGE_FIX"
  ],
- "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|60-68": [
+ "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|61-69": [
   "# The reader's reads of the cluster's Thanos Querier for usage.source thanos (#724), each with the grant of the baseline that gives",
   "# it (examples/baseline/cmapi-reader-rbac.yaml). The Route: capacity/thanos.py's ROUTE_PATH, when clusters.yaml has no thanosUrl.",
   "# The query: the Querier's kube-rbac-proxy allows get on prometheuses/api \"k8s\" in openshift-monitoring",
@@ -1605,10 +1605,10 @@
   "QUERY_READ = ({\"verb\": \"get\", \"group\": \"monitoring.coreos.com\", \"resource\": \"prometheuses\", \"subresource\": \"api\", \"name\": \"k8s\"},",
   "              \"get on prometheuses/api k8s (RoleBinding cmapi-reader-metrics-api of Role cluster-monitoring-metrics-api)\")"
  ],
- "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|616-616": [
+ "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|668-668": [
   "            usage = self._usage_grants(client, st.policy) if self.usage_grants else []"
  ],
- "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|622-628": [
+ "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|674-680": [
   "                cache = WatchCache(client, admit=ledger.admit, dropped=ledger.dropped)",
   "                with self._lock:",
   "                    # Together, under the lock `quota_watch` reads them under: a read never pairs one cache with another's ledger.",
@@ -1617,10 +1617,15 @@
   "                    forms = _diagnostic_forms(secret)",
   "                    st.usage_findings = [redact(f, forms) for f in usage]"
  ],
- "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|678-678": [
+ "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|71-73": [
+  "# The reader's groups as a ServiceAccount, without system:authenticated: a grant to every user (on CRC, another project's",
+  "# ClusterRoleBinding of cluster-monitoring-view) is not cmapi's and must not hide a missing one of its own (#724).",
+  "READER_GROUPS = [\"system:serviceaccounts\", \"system:serviceaccounts:cmapi-system\"]"
+ ],
+ "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|730-730": [
   "            client.list(\"Namespace\")"
  ],
- "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|689-717": [
+ "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|741-769": [
   "    def _usage_grants(client: KubeClient, policy: ClusterPolicy | None) -> list[str]:",
   "        \"\"\"The findings of the reader's own grants for the cluster's Thanos Querier, [] when it holds them (#724).",
   "",
@@ -1651,42 +1656,37 @@
   "            return [USAGE_UNCHECKED + str(exc)[:200]]",
   "        return missing"
  ],
- "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|699-700": [
+ "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|751-752": [
   "            if not client.served(\"monitoring.coreos.com/v1\"):",
   "                return [USAGE_NO_MONITORING]"
  ],
- "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|70-72": [
-  "# The reader's groups as a ServiceAccount, without system:authenticated: a grant to every user (on CRC, another project's",
-  "# ClusterRoleBinding of cluster-monitoring-view) is not cmapi's and must not hide a missing one of its own (#724).",
-  "READER_GROUPS = [\"system:serviceaccounts\", \"system:serviceaccounts:cmapi-system\"]"
- ],
- "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|703-703": [
+ "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|755-755": [
   "        reads = [QUERY_READ] if policy and policy.thanos_url else [ROUTE_READ, QUERY_READ]"
  ],
- "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|708-709": [
+ "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|76-76": [
+  "USAGE_NO_MONITORING = USAGE_FINDING + \"the cluster serves no monitoring.coreos.com/v1, so it has no OpenShift monitoring\""
+ ],
+ "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|760-761": [
   "                if allowed is None:          # the authorizer failed to decide: not a missing grant",
   "                    return [USAGE_UNCHECKED + \"the API server reported an authorization evaluation error\"]"
  ],
- "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|711-711": [
+ "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|763-763": [
   "                    missing.append(f\"{USAGE_FINDING}missing grant in {MONITORING_NAMESPACE}: {grant}\")"
  ],
- "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|712-714": [
+ "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|764-766": [
   "        except KubeError as exc:",
   "            cause = f\"missing grant in {MONITORING_NAMESPACE}: {GRANT_CHECK}\" if exc.status == 403 else str(exc)[:200]",
   "            return [USAGE_UNCHECKED + cause]"
  ],
- "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|715-716": [
+ "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|767-768": [
   "        except (ClusterUnreachable, BadResponse) as exc:",
   "            return [USAGE_UNCHECKED + str(exc)[:200]]"
  ],
- "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|75-75": [
-  "USAGE_NO_MONITORING = USAGE_FINDING + \"the cluster serves no monitoring.coreos.com/v1, so it has no OpenShift monitoring\""
- ],
- "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|76-77": [
+ "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|77-78": [
   "USAGE_FIX = (\"Apply the reader's openshift-monitoring grants of examples/baseline/cmapi-reader-rbac.yaml on the cluster; until \"",
   "             \"then its usage is unavailable.\")"
  ],
- "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|845-851": [
+ "docs/21-usage-from-thanos.md|cmapi/src/cmapi/core/registry.py|897-903": [
   "    def probe(self, cluster_id: str) -> dict[str, Any]:",
   "        \"\"\"Recheck this cluster's held import and publish its normal diagnostics before releasing the relist lock.\"\"\"",
   "        with self._refresh_lock:",
diff --git a/examples/local/INSTALL.md b/examples/local/INSTALL.md
index 0434036..8cb055e 100644
--- a/examples/local/INSTALL.md
+++ b/examples/local/INSTALL.md
@@ -418,6 +418,7 @@ The instance itself is configured in `config/`:
 | `authz-roles.yaml` | Which Keycloak roles grant which permissions, optionally limited to some environments |
 | `metadata-keys.yaml` | Label and annotation rules, `emailDomains` |
 | `clusters.yaml` | `OCP_LOCAL` and its simulated size for capacity |
+| `capacity.yaml` | Local overcommit factors and commitment thresholds |
 
 The API docs at http://localhost:8000/docs list every endpoint. Click **Authorize** and paste a
 token from section 5:
diff --git a/examples/local/adapters.py b/examples/local/adapters.py
index d7b0abe..c36cd2d 100644
--- a/examples/local/adapters.py
+++ b/examples/local/adapters.py
@@ -19,6 +19,7 @@ from typing import Any, Mapping
 
 import yaml
 
+from cmapi.core.capacity import CapacitySettings
 from cmapi.core.ports import CapacityResult, Finding, PrRef
 from cmapi.core.tiers import qty
 
@@ -204,19 +205,21 @@ class KubeCluster:
 
 class SimulatedCapacity:
     def __init__(self, clusters_yaml: str, cluster: KubeCluster):
-        cfg = yaml.safe_load(Path(clusters_yaml).read_text())
-        self.clusters, self.over, self.targets = cfg["clusters"], cfg["overcommit"], cfg["targets"]["commitment"]
+        path = Path(clusters_yaml)
+        self.clusters = yaml.safe_load(path.read_text())["clusters"]
+        self.capacity = CapacitySettings(yaml.safe_load(path.with_name("capacity.yaml").read_text()))
         self.k = cluster
 
     def check(self, cluster_id: str, environment: str, cpu_delta: float, memory_delta: float) -> CapacityResult:
         size = self.clusters[cluster_id]["simulatedCapacity"]
         committed_cpu = sum(qty(r["cpu"][1] or "0") for r in self.k.managed_namespaces())
         committed_mem = sum(qty(r["memory"][1] or "0") for r in self.k.managed_namespaces())
-        cap_cpu = qty(size["cpu"]) * Decimal(str(self.over["cpu"]))
-        cap_mem = qty(size["memory"]) * Decimal(str(self.over["memory"]))
+        settings = self.capacity.env(environment)
+        cap_cpu = qty(size["cpu"]) * settings.overcommit["cpu"]
+        cap_mem = qty(size["memory"]) * settings.overcommit["memory"]
         ratios = {"cpu": (committed_cpu + Decimal(str(cpu_delta))) / cap_cpu,
                   "memory": (committed_mem + Decimal(str(memory_delta))) / cap_mem}
         worst = max(ratios, key=ratios.get)
         r = float(ratios[worst])
-        status = "exceeded" if r > 1 else "warn" if r >= self.targets["warn"] else "fits"
+        status = "exceeded" if r > 1 else "warn" if ratios[worst] >= settings.warn else "fits"
         return CapacityResult(status, True, worst, {k: round(float(v), 3) for k, v in ratios.items()})
diff --git a/examples/local/config/capacity.yaml b/examples/local/config/capacity.yaml
new file mode 100644
index 0000000..136c103
--- /dev/null
+++ b/examples/local/config/capacity.yaml
@@ -0,0 +1,4 @@
+overcommit:
+  dev: {cpu: 2.0, memory: 1.25}
+targets:
+  dev: {commitment: {warn: 0.85, critical: 0.95}}
diff --git a/examples/local/config/clusters.yaml b/examples/local/config/clusters.yaml
index caf80a4..24f2806 100644
--- a/examples/local/config/clusters.yaml
+++ b/examples/local/config/clusters.yaml
@@ -6,5 +6,3 @@ clusters:
     gitopsPath: clusters/OCP_LOCAL
     labels: {region: us-central}
     simulatedCapacity: {cpu: 64, memory: 256Gi}
-overcommit: {cpu: 2.0, memory: 1.25}
-targets: {commitment: {warn: 0.85, critical: 0.95}}
````
