# PR #772 (`Closes #264`), reviewer 2 (Fable 5.2)

Reviewed: PR head `05148043`, reviewer 1's `codex-report.md` and `codex-fix.diff`. I did not write the PR.

`export/` is the pristine head: `git archive 05148043 | tar -x -C head`, then `diff -rq head export` shows no difference
outside `__pycache__` (Codex did not edit it in place this time). `final.diff` is made against that head and applies to a
fresh `head` copy with `patch -p1 -F0` (13 files, +305 −65; Codex's was 12 files, 774 lines).

## Verdict

Request changes, with `final.diff` as the change. Both of Codex's Highs are real and reproduced. Its patch is right about
what is wrong and too large about how to fix it, and it adds three behaviour changes of its own. `final.diff` keeps the
PR's loader and its one-problem-per-entry flow, and adds the checks that protect a guarantee.

| | Loader change (`core/registry.py`) |
|---|---|
| Codex | 120 lines added, 74 removed; three helpers turned into generators; a `SafeLoader` subclass; the entry loop rewritten |
| `final.diff` | 70 lines added, 12 removed; no helper's signature changed; no loader subclass; the entry loop keeps its shape |

## Rulings on reviewer 1's findings

| # | Sev | Finding | Ruling | Guarantee that the kept piece protects |
|---|---|---|---|---|
| 1 | High | `writes: "false"` loads as writable | **Accept** | A cluster that the operator marked read-only never takes writes. `bool("false")` is True. Also reached by `helm --set-string clusters.X.writes=false`. `writes:` with nothing under it was read-only before and is now refused: a deliberate change, towards stopping |
| 2 | High | A key written twice keeps the last value | **Accept the finding, amend the fix** (below) | The same guarantee: `CRC: {writes: false}` followed by a second `CRC:` loaded as writable |
| 3 | Medium | `examples/local/config` no longer loads in the service; the test change hid it | **Accept, amend** | `test_git_trust.py:162` passes as shipped (measured: 1 failed on the head, 5 passed after). The local app keeps its numbers |
| 4 | Medium | Collect every independent problem of an entry | **Reject**, keep one line | None: the start is refused either way, and the operator sees the next problem on the next start. Kept: a `clusterTokens` problem is appended instead of raised alone, so it no longer drops the problems found before it (2 lines, removes a special case). The docstring and docs/18 now say what is true: every shape problem, and the first problem of each entry |
| 5 | Medium | Types: mapping ID, embedded `clusterId`, `environment`, `labels`, `placement` | **Accept, simplified** | Each is a crash or a silent drop turned into a ConfigError: see the table below |
| 6 | Medium | `{}` and `null` documents; malformed YAML | **Reject the first half, accept the second** | `{}` and `null` load as no cluster, as the empty file does: a cluster without an entry is read-only, so nothing gains writes. Telling an empty document from an explicit null needs node-level code for no failure that matters. Malformed YAML becomes a ConfigError that names the file and the line |
| 7 | Low | docs/02, docs/18, docs/20 | **Accept docs/18 and docs/20, reject the docs/02 rewrite** | See "Docs" |

### The pieces of finding 5

| Check | Lines | Before | Keeps |
|---|---|---|---|
| Mapping key is non-empty text | 4 | `42:` loaded a policy keyed by an int that no import can match | Same rule as the list form already had |
| `clusterId` inside a mapping entry equals its key | 3 | `CRC: {clusterId: OTHER}` dropped `OTHER` silently | #264's own rule: a value cmapi would ignore stops the start |
| `environment` is text | 1 condition | `environment: [dev]` raised `TypeError: unhashable type` | Crash to ConfigError |
| `labels` is a mapping of text to text | 5 | `labels: 3` raised TypeError; `labels: {gpu: false}` loaded | `ClusterView.labels` is `dict[str, str]` (`core/models.py:1392`), and pydantic refuses `False` and `1` there ("Input should be a valid string", measured on the model; the 500 of `GET /api/v1/clusters` is inferred, not run). `matchLabels` compares with `==` (`core/approvals.py:278`) |
| `placement` is checked when it is not null | 1 | `placement: false` and `placement: []` loaded as no placement block | An operator who writes `placement: false` to take a cluster out of placement is told |
| Unknown placement keys sorted as text | 1 token | `{1: true, typo: true}` raised TypeError in `sorted` | Crash to ConfigError |

Cut from Codex's patch, with nothing lost: the generator rewrites of `_size_problem`, `_placement_problem` and
`_not_built_problem`; the `start = len(problems)` bookkeeping; the `{}`/`null` distinction; the finite check on
`placement.overcommit` (see Low 2 below: real, older than the PR, and `capacity.yaml` has the same gap).

## The duplicate-key detection

**Sources, read 2026-12-01.**

- YAML 1.2.2, 3.2.1.1: "each of the keys is unique" (https://yaml.org/spec/1.2.2/#3211-nodes).
- PyYAML 6.0.2 `lib/yaml/constructor.py`, lines 132-145 (https://github.com/yaml/pyyaml/blob/6.0.2/lib/yaml/constructor.py#L132-L145).
  I downloaded the raw file and `diff`ed it against the venv's installed 6.0.2: identical. `BaseConstructor.construct_mapping`:

  ```python
          mapping = {}
          for key_node, value_node in node.value:
              key = self.construct_object(key_node, deep=deep)
              if not isinstance(key, collections.abc.Hashable):
                  raise ConstructorError("while constructing a mapping", node.start_mark,
                          "found unhashable key", key_node.start_mark)
              value = self.construct_object(value_node, deep=deep)
              mapping[key] = value
          return mapping
  ```

  `SafeConstructor.construct_mapping` (215-218) calls `self.flatten_mapping(node)` first, which rewrites `node.value` in
  place: `node.value = merge + node.value` (line 213). The only mention of duplicates in the file is at 354-355: "we do
  not check for duplicate keys, because it's too CPU-expensive."
- PyYAML issue #165, "Duplicate keys are not handled properly", is open (https://github.com/yaml/pyyaml/issues/165). A
  maintainer there: "merge key behaviour should stay the same", and that a naive check "would break the functionality of
  merge keys". So there is no option to switch on.

**Is a SafeLoader subclass the simplest correct way?** No. Codex's `_PolicyLoader` is correct: I probed it with a merge
override, a merge of a merge, a merge list, a nested merged anchor, a duplicate inside an anchor and a doubled `<<`, and it
got each right. It is correct because it hooks `flatten_mapping` and remembers which nodes it has checked, since a merged
node is flattened again by each mapping that merges it and then holds the merged keys beside its own. That depends on an
undocumented method and on the order in which PyYAML flattens. The usual recipe (override `construct_mapping`) is wrong for
exactly that reason.

`final.diff` reads the composed nodes instead: `yaml.compose(text, Loader=yaml.SafeLoader)` returns the node tree before
any construction, so each mapping still holds the pairs as the file writes them, and a merge has not happened yet.
`_twice_written_keys` is a plain recursive function of 14 lines over public API, with no subclass and no knowledge of
merges. It compares scalar keys by `(tag, value)`, so `writes` and `"writes"` are one key. Two spellings of one non-text
value (`yes` and `true`) are not caught there, and do not need to be: a non-text cluster ID, entry key, label key or
placement key is refused by the type checks. The file is parsed twice, which is nothing for a config file read once.

**Merge keys (`<<`).** Not broken. Three cases in `test_a_key_that_a_merge_brings_is_not_a_duplicate` pass before and after.

**Other config files.** `instance.yaml`, `approval-rules.yaml`, `authz-roles.yaml`, `tiers.yaml`, `capacity.yaml`,
`metadata-keys.yaml` and the rest are read with plain `yaml.safe_load` (`core/config.py:95`, `core/context.py:91`,
`core/approvals.py:117`, `core/metadata.py:892`, `core/tiers.py:323`), so a key written twice keeps its last value there
too. In `approval-rules.yaml` or `authz-roles.yaml` that can drop a rule. Not changed here. It needs its own issue, and I
would rate it Medium, security. `_twice_written_keys` takes a node and names no file, so it can move to `core/config.py` as it is.

## `examples/local`

Measured on the pristine head: `test_git_trust.py` 1 failed, 4 passed
(`ConfigError: clusters.yaml: unknown top-level key 'overcommit'`). The PR's edit to `test_ob3_capacity_302.py` loaded a
rewritten copy, which is why the PR looked green.

Changing the fixture is not the fix: the folder is handed to `build_context` as a service configuration, so its
`clusters.yaml` has to be one the service loads. Moving `overcommit` and `targets` to a `capacity.yaml` in cmapi's own
format is right (docs/18 already says that is where they live), and the adapter reads it with `CapacitySettings`, which
`examples/src` already has (it is a symlink to `cmapi/src/cmapi`). **Accept, with two amendments that keep the reference
app's behaviour exactly:**

1. Codex's `capacity.yaml` lists only `dev`. The local instance serves `rnd` and `dev`, and the old keys applied to
   whichever environment `OCP_LOCAL` had. Under Codex an `rnd` cluster silently gets overcommit 1.0 (measured:
   `test_the_local_capacity_keeps_its_size_and_thresholds[rnd]` fails on Codex's tree). `final.diff` lists both.
2. Codex changed the warning comparison from float to Decimal. `final.diff` keeps `r >= float(settings.warn)`, the same
   float as before.

Also: `examples/local/README.md` and `INSTALL.md` now name `config/capacity.yaml` where they say what capacity is simulated from.

## Docs

- **docs/18: accept.** The text says a key not in the table stops the start, and the table had no `clusterTokens` row. Row
  added, and a test holds the table to `CLUSTER_KEYS`. I also added the new refusals to the intro sentence, the `writes`
  row and the `labels` row.
- **docs/20: accept.** The example used `id:` and no `environment`, so copying it now stops the start. Fixed, with a test.
  The defect is on main too.
- **docs/02: reject Codex's rewrite, amend.** Codex replaced the design's example with the built shape, deleting the
  `metadata` block that the next paragraph ("Validation. region, datacenter and provider…") describes, and added a test
  that the design example loads. docs/02 is the design, and the PR author's way was to keep it and mark what is built.
  `final.diff` does the same: two comment lines in the example say it is the design's shape and point to
  `examples/config/clusters.yaml`, and the sentence at 2576 keeps its design statement with a *Not built (#767)* note.
  **docs/02 exports a live Claude Doc: the coordinator edits the live doc first.**
- docs/21 and `docs/citations.lock.json`: 12 citations of `core/registry.py` relocated with `scripts/doc-citations.py
  --relocate`; `--check` then reports 0 problems (run in a scratch git copy, since the tool needs `git ls-files`).

## What Codex missed

### In its own patch

| Sev | Where (`codex-fix.diff`) | Scenario | Evidence | Fix |
|---|---|---|---|---|
| Medium | `registry.py`, `labels = e.get("labels", {})` and `placement = e.get("placement", {})` | `labels:` or `placement:` with nothing under it loaded on main and on the head, and is refused by Codex. `metadata:` and `thanosUrl:` null still load, so it is inconsistent as well | `test_what_loaded_before_still_loads` fails on Codex's tree, passes on the head and on `final.diff` | `{} if e.get("labels") is None else e["labels"]`, same for placement |
| Low | `registry.py` `_policy_document` | The message is `invalid YAML at line 1`: PyYAML's reason is dropped | Probe output | `final.diff`: `line 1: not YAML that can be read: expected the node content, but found '<stream end>'` |
| Low | `examples/local/config/capacity.yaml`, `adapters.py` | `rnd` loses its overcommit; float comparison becomes Decimal | Above | Above |
| Low | `docs/02` hunk at 742 and `test_design_cluster_example_loads` | Design content deleted; a test pins the design to the built shape | Read | Above |

### In the PR

**Low 1. `simulatedCapacity` takes keys that do nothing** (`core/registry.py:203`, `_size_problem`; older than the PR, same
class as #264). `simulatedCapacity: {cpu: 8, memory: 16Gi, pods: 100}` loads, and nothing reads `pods`. Every shipped file
uses only `cpu` and `memory` (9 occurrences counted). **Not in `final.diff`**: Low, not security, outside the lines this
change edits, so it goes to Backlog by the owner's rule. Fix, proven with a probe (not a pytest run):

```python
    if not isinstance(size, Mapping):
        return "must be a mapping of cpu and memory"
    unknown = sorted(map(str, set(size) - {"cpu", "memory"}))
    if unknown:
        return f"has unknown keys {unknown}; it takes cpu and memory"
```

```python
def test_an_unknown_key_of_simulated_capacity_is_refused(tmp_path):
    refused(tmp_path, "clusters: {CRC: {environment: dev, simulatedCapacity: {cpu: 8, memory: 16Gi, pods: 100}}}",
            "cluster CRC: simulatedCapacity has unknown keys ['pods']")
```

Probe result before: loads with `{'cpu': 8, 'memory': '16Gi', 'pods': 100}`. After: `clusters.yaml: cluster A:
simulatedCapacity has unknown keys ['pods']; it takes cpu and memory`.

**Low 2. `placement.overcommit: {cpu: .nan}` or `.inf` loads** (`core/registry.py:242`; older than the PR). Codex fixed it
in passing with no test. `capacity.yaml`'s `_number` (`core/capacity.py:115`) has the same gap, so a fix belongs to both
readers in one Low change. Not in `final.diff`. File it.

**Medium, security, separate issue.** Duplicate keys in the other config files, above.

## Tests

One file at a time, `sysctl -n vm.loadavg` as its own step before each, four background waits when the 1-minute load was
16 or more. Database `cmapi_r772` (created). From `<tree>/cmapi/`:

```sh
CMAPI_TEST_DATABASE_URL=postgresql://cmapi:cmapi@127.0.0.1:55432/cmapi_r772 PYTHONPATH=src:tests/service \
  /Users/olasumbo/gitRepos/workbench/cmapi/wt-655-outputs/venv-merged/bin/python -m pytest tests/service/<file> -q -W ignore -p no:cacheprovider
```

`verify/` is a fresh copy of the pristine `head/` with `final.diff` applied (`patch -p1 -F0`, 13 files, no fuzz, no
rejects); `before/` is `head/` plus only the new test file. Outputs are in `r2-outputs/`.

| File | `before/` (pristine head) | `verify/` (head + `final.diff`) |
|---|---|---|
| `test_clusters_review_772.py` (new, 38 cases) | 28 failed, 10 passed | 38 passed |
| `test_clusters_keys_264.py` | not run | 26 passed |
| `test_ob3_capacity_302.py` | not run | 11 passed |
| `test_git_trust.py` | 1 failed, 4 passed | 5 passed |
| `test_environment_not_served_417.py` | not run | 5 passed |
| `test_usage_review_707.py` | not run | 28 passed |
| `test_crc_environment.py` | not run | 6 passed |
| `test_token_renew_398.py` (added: it matches the `clusterTokens` message) | not run | 89 passed |

The 10 that pass before are the behaviour-kept cases: the three merge cases, the two "still loads" cases, the three empty
documents and the local capacity for `dev` and `rnd`.

The same 38 cases on Codex's tree (`codex-tree/`): 23 failed, 15 passed. Most of the 23 are message wording. Four are
behaviour: `labels:`/`placement:` null, `{}`, `null`, and the local capacity for `rnd`.

## Not tested

- No full suite, no CRC, no kind. CI is the gate for the whole service suite. A fixture elsewhere that writes a non-text
  label or a non-boolean `writes` into a `clusters.yaml` would now be refused. I found none by grep in
  `cmapi/tests/service`, `deploy/` and `examples/`, and did not run those files.
- `GET /api/v1/clusters` with a non-text label was not called. The refusal is measured on the pydantic model only.
- `tests/core` (`test_local_dry_run_613.py`, `test_review_479_local_create.py`) import the local app, which now reads
  `capacity.yaml` at import. Not run. `test_the_local_capacity_keeps_its_size_and_thresholds` constructs the same class
  from the same files and passes.
- The Helm render was not repeated. Codex's render showed the chart emits only `environment`, `gitopsPath`, `labels`,
  `simulatedCapacity` and `writes`, with `writes` a boolean and labels text in the checked-in CRC and kind ConfigMaps,
  which `test_ob3_capacity_302.py` loads through the loader (passes).

## Notes for the coordinator

- My first probe ran from `export/cmapi` without `PYTHONDONTWRITEBYTECODE`, so `export/` gained `.pyc` files. No source
  file there changed (`diff -rq head export` is clean outside `__pycache__`).
- Trees left in the folder: `head/`, `r2/`, `verify/` (equal to `r2/`), `before/`, `codex-tree/`. All can be deleted.
- Who wrote what in `final.diff`: Codex's hunks kept as they were are docs/20, `examples/local/config/clusters.yaml`,
  `test_ob3_capacity_302.py`, and most of `adapters.py`. The rest is reviewer 2's: the loader change, the test file
  (rewritten; the docs/18, docs/20 and local tests are Codex's ideas), docs/02, docs/18 wording, the local `capacity.yaml`.
- Follow-ups to file: duplicate keys in the other config files (Medium, security); Low 1 and Low 2 (`sev:low`, Backlog).
