# PR #773 review

**Request changes.** The PR implements the owner’s decision for every production full-plan read. Two existing behaviors matter more now that even a cache hit goes through the API server. A proxy’s 404 can confirm a removal, and a configured nonpositive poll interval can repeat live reads without a delay. The patch and regression tests are in [codex-fix.diff](codex-fix.diff). Locations below refer to the supplied head `d53c7d9d` under `export/`.

## Findings

1. **High — A non-Kubernetes 404 can mark a change synced.** At `cmapi/src/cmapi/core/clients/kube.py:240`, `get` returns `None` before parsing a 404. The named GET at line 338 inherits that behavior. Suppose all planned objects match and the only removal is an old LimitRange that still exists. A routing error returns an HTML 404 for its URL. The comparison at `cmapi/src/cmapi/core/plan_read.py:307` records no difference, and `jobs/watch_sync.py:209` moves the request to synced. On main, a cache entry for that LimitRange would have kept the request waiting. The fix accepts absence for a named GET only when the response identifies the requested name and resource in a Kubernetes NotFound Status. Other 404s raise BadResponse and the full-plan reader records the object as unreadable. The regression exercises the real HTTP client over a mock transport and the full removal comparison, including a genuine missing-object control. Kubernetes’ own NewNotFound constructor sets “Reason: metav1.StatusReasonNotFound” and supplies resource and name in the details (read 2026-12-01). [Kubernetes API machinery, NewNotFound](https://github.com/kubernetes/apimachinery/blob/master/pkg/api/errors/errors.go#L132-L145)
2. **Medium — A configuration error can eliminate the delay between live reads.** At `cmapi/src/cmapi/core/sync.py:72`, the config loader accepts `syncSignal.pollInterval: 0s` and negative intervals. For a pending delivery, `jobs/watch_sync.py:206` reschedules the same job, `core/db/repo.py:318` sets it due now or in the past, and `worker.py:203` sleeps only if it ran no job. A single change waiting indefinitely for an operator to prune can therefore keep a worker reading the entire plan as fast as the cluster, Git and database respond. The patch rejects a nonpositive interval when loading integrations.yaml. One second, the smallest positive interval the parser represents, stays valid. The tests exercise both rejected forms and that boundary.

## Checks against the brief

**Reader wiring.** The registry constructs the WatchCache with the same reader it publishes in cluster state (`cmapi/src/cmapi/core/registry.py:545`, `core/clients/kube.py:409`). The getter closes over that client alone (`jobs/watch_sync.py:68`). Searching Python references, including the re-export in `core/sync.py:30`, yielded these production call sites.

| Delivery path | Where the reader goes |
| --- | --- |
| GitOps after merge | `jobs/watch_sync.py:180` → read_plan |
| Argo CD and post-merge apply | `jobs/watch_sync.py:185` → confirmed_by_read → read_plan |
| GitOps change already awaiting prune | `jobs/watch_sync.py:252` → read_plan |
| Pre-merge apply | `jobs/apply.py:122` → confirmed_by_read → read_plan |

All four pass `_live(cache.client)`. The wrapper at `core/sync.py:234` forwards its getter unchanged. Both the planned and removed loops use that getter (`core/plan_read.py:285,307`), with out-of-scope identities rejected before any read. The normal pre-merge apply workflow records its earlier confirmation at merge (`jobs/merge.py:160`). Namespace deletion has a separate live absence check and post-delete recheck (`jobs/watch_sync.py:333,356`). The remaining Python call sites are tests with supplied getters.

**Read consistency and pagination.** A named GET calls `get(path)` with no params. The list-only grants for ServiceAccount and RoleBinding use `list(kind, namespace=ns)` (`jobs/watch_sync.py:78`). The client adds resourceVersion, limit and continue only when provided (`core/clients/kube.py:318–328`). Both confirmation paths therefore request Most Recent. Kubernetes says “The returned data must be consistent”. This is quorum consistency per request. A suitable API server can satisfy it from its own synchronized watch cache. Separate object reads do not form an atomic snapshot of the plan. Read 2026-12-01. [Kubernetes API concepts, semantics for get and list](https://kubernetes.io/docs/reference/using-api/api-concepts/#semantics-for-get-and-list)

The confirmation LIST has no limit, so a standard server returns the full namespaced collection. If a caller supplies a limit, `KubeClient.list` returns **one page**. The chunked watch-cache caller at `core/clients/kube.py:441–449` explicitly follows tokens until empty before returning the collection. For that sequence Kubernetes documents a “consistent snapshot” at the initial request’s version. An expired token can yield 410 and requires a fresh sequence to recover a consistent result. The confirming read does not start a paginated sequence. Read 2026-12-01. [Kubernetes API concepts, retrieving large results sets in chunks](https://kubernetes.io/docs/reference/using-api/api-concepts/#retrieving-large-results-sets-in-chunks)

**Other readers and error states.** The diff leaves the drift view’s `cache.namespace` and namespace listing’s `cache.all` in place (`plugins/namespaces/router.py:143,201,239`), along with the capacity sweep’s quota and namespace reads (`capacity/sweep.py:46,50`) and the registry’s quota watch and ledger (`core/registry.py:835`). The PR changes the confirming getter and its callers. The local graph pointed to a different checkout, reported 30 stale files, and had no index for this export. I checked the exported source directly.

A disconnected import with no cache raises Problem in `core/registry.py:827`, translated to _NotYet in `jobs/watch_sync.py:99`. On a full-plan read, HTTP 403/500, invalid JSON on success, and an unknown resource path become Unreadable (`core/clients/kube.py:214,238,329`, `jobs/watch_sync.py:83`). The planned and removed loops preserve the resulting named difference. A transport failure raises ClusterUnreachable at `core/clients/kube.py:203` and propagates through read_plan. The first finding covers a 404 that bypasses this handling.

“Never failed” needs a time qualification. Within syncTimeout the job waits at the poll interval and resets its attempt count. A persistent error past the deadline **does** lead to sync_failed in watch_sync (`jobs/watch_sync.py:190–207`), pre-merge apply after apply_started (`jobs/apply.py:155–170`), and a change awaiting prune (`jobs/watch_sync.py:253–262,285–299`). Only confirmed remaining removals qualify for the indefinite operator wait. These timeout transitions match main and the recorded #751 design. Extending them indefinitely would change delivery policy. The separate namespace-delete handler also explicitly assigns refused reads to the worker’s attempt budget (`jobs/watch_sync.py:302–311`).

**Load.** Each eligible planned document and distinct removal normally costs one HTTP call per confirmation. Each ServiceAccount or RoleBinding costs a whole namespaced LIST of its kind, even if the previous object used the same collection. Apply writes, Git checks and deliverer status reads are additional. With positive intervals, a given waiting job is scheduled from the end of its attempt. The default is 30 s with a 30 min timeout (`core/sync.py:43`), and CRC ships 10 s with a 10 min timeout (`deploy/manifests/environments/crc/20-config.yaml:46,50`).

Only requests in a polling delivery stage contribute. The partial unique indexes enforce one open request per cluster/namespace and deduplicate pending jobs (`core/db/models.py:263,270`). Each worker claims one due job and executes it synchronously (`core/db/repo.py:284`, `worker.py:103,187`). Helm defaults to one worker replica (`deploy/helm/cmapi/values.yaml:240`). There is no fixed cluster-wide cap on open namespaces or reader QPS here. For example, 100 eligible requests with six objects at 10 s would offer roughly 60 confirmation calls/s before processing time and queueing. That is an estimate, not a measurement. A positive delay is needed to prevent the immediate retry in finding 2. A hard aggregate QPS budget would require a per-cluster limit across workers. The supplied defaults and source provide no measured capacity threshold from which to set one.

## Verification

I ran pytest from `export/cmapi/`, one file at a time. The service command used the designated review database URL from BRIEF.md. Set `CMAPI_TEST_DATABASE_URL` to that value before running these commands. Paths below are relative to the cmapi directory unless explicitly qualified.

```sh
SERVICE=/Users/olasumbo/gitRepos/workbench/cmapi/wt-655-outputs/venv-merged/bin/python
CORE=/Users/olasumbo/gitRepos/workbench/cmapi/venv-ref/bin/python

CMAPI_MIGRATE_WAIT_SECONDS=0 PYTHONPATH=src:tests/service "$SERVICE" -m pytest \
  tests/service/test_live_confirming_read_753.py -q -W ignore -p no:cacheprovider

for file in test_read_plan_751 test_read_plan_review_1130 test_removed_objects_754
do
  PYTHONPATH=src:tests/core "$CORE" -m pytest "tests/core/$file.py" -q -W ignore -p no:cacheprovider
done

# Point REVIEW_TEST at the test in a temporary copy of the exported tree.
# Its service conftest loads src from that copy.
PYTHONPATH=src:tests/service "$SERVICE" -m pytest "$REVIEW_TEST" -q -W ignore -p no:cacheprovider
```

| File and revision | Observed result |
| --- | --- |
| PR’s nine service cases on head | 9 fixture errors, PostgreSQL connection to 127.0.0.1:55432 denied with “Operation not permitted”. No test assertion ran. After interrupting the initial 540 s migration wait, I set the wait to zero to capture the error. Database existence could not be determined. |
| Three core files on head, in command order | 17 passed, 4 passed, 6 passed |
| New review regression file against unmodified head | 4 failed, 2 passed. Both malformed 404s confirmed removal. Both invalid intervals loaded. |
| Same review regression file with the two source hunks applied | 6 passed. Malformed replies produced a named unreadable difference. A genuine named 404 confirmed absence. |

The PR author reports 9 failed on main and 9 passed on head. That exact comparison remains **independently unverified** because all nine require the database. As a separate check I ran the real GitOps watch_sync handler with in-memory repository doubles and one cached LimitRange that was absent live. Against source archived from `0030e34`, it called `repo.move(..., SYNCED, ...)` and the assertion failed. Against the supplied head, the assertion passed, the reader received the named GET, and the job retried without consulting the cache. This exercise covers one of the nine scenarios.

## Full patch and regression tests

The standalone diff applies from `export/`. I checked it with `git apply --check ../codex-fix.diff` there. The named-GET validation also applies to other callers of get_object when their endpoint supplies an ambiguous 404. The generic get(path) API retains its existing 404 behavior.

```diff
diff --git a/cmapi/src/cmapi/core/clients/kube.py b/cmapi/src/cmapi/core/clients/kube.py
--- a/cmapi/src/cmapi/core/clients/kube.py
+++ b/cmapi/src/cmapi/core/clients/kube.py
@@ -335,7 +335,22 @@
         return out
 
     def get_object(self, kind: str, namespace: str | None, name: str) -> dict[str, Any] | None:
-        return self.get(f"{resource_path(kind, namespace)}/{name}")
+        collection = resource_path(kind, namespace)
+        path = f"{collection}/{name}"
+        r = self._request("GET", path)
+        if r.status_code == 404:
+            # A proxy or a missing API route can also answer 404. Only a named
+            # Kubernetes NotFound establishes that the object itself is gone.
+            status = self._object(r, path)
+            details = status.get("details")
+            if (status.get("kind") == "Status" and status.get("reason") == "NotFound"
+                    and isinstance(details, dict) and details.get("name") == name
+                    and details.get("kind") == collection.rsplit("/", 1)[-1]):
+                return None
+            raise BadResponse(path, 404, "no NotFound status for the requested object")
+        if r.status_code >= 400:
+            raise self._error(r.status_code, path, r.text)
+        return self._object(r, path)
 
     def watch(self, kind: str, resource_version: str, timeout_seconds: int = 300) -> Iterator[dict[str, Any]]:
         path, _ = RESOURCES[kind]
diff --git a/cmapi/src/cmapi/core/sync.py b/cmapi/src/cmapi/core/sync.py
--- a/cmapi/src/cmapi/core/sync.py
+++ b/cmapi/src/cmapi/core/sync.py
@@ -69,7 +69,10 @@
         d = raw.get("delivery") or {}
         s = raw.get("syncSignal") or {}
         argocd, flux = d.get("argocd") or {}, d.get("flux") or {}
-        return cls(mode=d.get("mode", "argocd"), poll_seconds=_seconds(s.get("pollInterval", "30s")),
+        poll_seconds = _seconds(s.get("pollInterval", "30s"))
+        if poll_seconds < 1:
+            raise ValueError("integrations.yaml: syncSignal.pollInterval must be at least one second")
+        return cls(mode=d.get("mode", "argocd"), poll_seconds=poll_seconds,
                    sync_timeout_seconds=_seconds(d.get("syncTimeout", "30m")),
                    argocd_namespace=argocd.get("namespace", "openshift-gitops"),
                    argocd_root_application=argocd.get("rootApplication", "cluster-configs-{clusterId}"),
diff --git a/cmapi/tests/service/test_confirming_reader_review_773.py b/cmapi/tests/service/test_confirming_reader_review_773.py
new file mode 100644
--- /dev/null
+++ b/cmapi/tests/service/test_confirming_reader_review_773.py
@@ -0,0 +1,45 @@
+"""Regression tests for the live reader and the interval between confirmation attempts."""
+from contextlib import closing
+from functools import partial
+
+import httpx
+import pytest
+
+from cmapi.core.clients.kube import KubeClient
+from cmapi.core.plan_read import read_plan
+from cmapi.core.sync import DeliveryConfig
+from cmapi.jobs.watch_sync import _live
+
+
+@pytest.mark.parametrize("reply,absent", [
+    (httpx.Response(404, text="route unavailable"), False),
+    (httpx.Response(404, json={"kind": "Status", "reason": "NotFound"}), False),
+    (httpx.Response(404, json={"kind": "Status", "reason": "NotFound",
+                               "details": {"name": "old", "kind": "limitranges"}}), True),
+], ids=["proxy", "missing-route", "missing-object"])
+def test_only_a_named_not_found_confirms_removal(monkeypatch, reply, absent):
+    previous = {"old.yaml": "kind: LimitRange\nmetadata: {name: old, namespace: team}"}
+
+    def answer(request):
+        assert request.method == "GET"
+        assert request.url.path == "/api/v1/namespaces/team/limitranges/old"
+        assert not request.url.query
+        return reply
+
+    monkeypatch.setattr(httpx, "Client", partial(httpx.Client, transport=httpx.MockTransport(answer)))
+    with closing(KubeClient("C", "https://cluster.invalid", "test")) as reader:
+        found = read_plan(_live(reader), "team", {}, previous)
+    assert found.ok is absent
+    if not absent:
+        difference, = found.differences
+        assert (difference.object, difference.plan, difference.removal) == ("LimitRange/old", "readable", False)
+
+
+@pytest.mark.parametrize("interval", ["0s", -1])
+def test_poll_interval_must_delay_the_next_confirmation(interval):
+    with pytest.raises(ValueError, match="syncSignal.pollInterval"):
+        DeliveryConfig.from_integrations({"syncSignal": {"pollInterval": interval}})
+
+
+def test_one_second_is_a_valid_poll_interval():
+    assert DeliveryConfig.from_integrations({"syncSignal": {"pollInterval": "1s"}}).poll_seconds == 1
```
