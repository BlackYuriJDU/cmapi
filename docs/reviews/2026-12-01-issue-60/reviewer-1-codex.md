# PR #769 review · request changes

Reviewed `d5d3982d` against `0030e34b`. The change removes the worker’s commit statuses from the normal GitHub CI decision. Two high-severity gaps remain in what the worker accepts as validation. It can credit the wrong workflow, and it can associate CI evidence with a different commit from the one it approves. I also found a rerun consistency defect and a gap in the HTTP fake.

**Verification.** All nine added regression cases failed against the PR head and passed with the proposed fixes. The broader selection passed 65 service tests and one workflow-template test. The requested end-to-end main/PR comparison is **unverified**. PostgreSQL fixture setup failed on both revisions before the test body ran. The full fix and tests appear in the appendix and in [codex-fix.diff](codex-fix.diff). Line references below use the original PR head.

## Findings

### 1. High · Job names do not establish which CI ran

`cmapi/src/cmapi/core/git/github.py:280` lists **repository-wide** runs for a SHA. At line 285 the only run-level comparison is the SHA. Line 288 credits every returned job by name. The code inspects neither workflow identity, event nor associated PR number.

Suppose the intended PR workflow has yet to report Kyverno. A different workflow with that job name can fill the missing result. A push run can count too, including when it performed different validation. The shipped template itself selects PR-specific validation at `examples/cluster-configs/.github/workflows/ci.yml:55`. Worse-wins protects against an **observed** failure. It cannot supply the identity of a missing check. A workflow newly introduced in a PR is subject to the same adapter behavior if a corresponding run appears in the response. This is an adapter finding. Local changed-path, approval and validator checks still apply to worker-driven delivery.

The patch queries the workflow-specific endpoint for `ci.yml`, selects `pull_request`, verifies the returned event and head, and requires the response to associate the run with the current PR number. A missing association supplies no evidence. I selected the filename shipped and documented for the config repository. An installation using another filename would need to align it before adopting this patch. The 1,000-result guard then applies to the narrower search. Identifying a workflow file cannot establish that its contents were trusted. The separate same-file modification concern described as #764 in the PR body remains open.

**Tests.** `test_ci_run_lookup_identifies_the_workflow_event_and_head` checks the outgoing endpoint and parameters. Three cases of `test_only_runs_associated_with_this_pull_request_are_inspected` cover a push, another PR and an empty association. All four failed before and passed after.

### 2. High · The CI head and approved head come from separate reads

`cmapi/src/cmapi/core/git/github.py:268` reads the current REST PR head and line 273 selects CI for it. In `cmapi/src/cmapi/jobs/pr_checks.py:74` the worker separately resolves the Git branch. Line 88 compares **that** SHA with the stored approved head. The worker never compares `status.head_sha` with the approval. If REST observes B and the branch read observes the approved A, CI for B can contribute to the decision for A. A merge pinned to A still allows A. A missing REST head also reaches the Actions lookup.

The patch requires the open PR to report the approved SHA before reading Actions. The worker treats a mismatch as a failed cmapi check, records the observed and expected heads, and skips the CI wait. The existing branch, file, plan-hash and merge checks still run on their respective paths.

**Tests.** Two cases of `test_ci_lookup_requires_the_open_pr_to_report_the_approved_head` cover mismatch and missing SHA. `test_pr_checks_refuses_ci_when_the_rest_and_approved_heads_disagree` independently exercises the worker decision and asserts failure, cleanup and no merge check. All three failed before and passed after.

### 3. Medium · A paginated job list can span two attempts

`cmapi/src/cmapi/core/git/github.py:249` and `:287` send `filter=latest` independently on every jobs page. The adapter never reads `run_attempt`. On a stable run this implements the documented latest filter. If a rerun starts during a multi-page read, two pages can describe different executions. Their union can produce a CI decision that neither execution reported. This scenario follows from the request sequence and per-request filter semantics. It was tested with a synthetic HTTP transport.

The patch preserves `filter=latest` and its handling by GitHub. For a multi-page jobs list only, it reads the run detail after the last page. If the attempt differs from the initial run record, it discards the entire poll. A single-page read needs no extra request. This guards the read interval. A decision can still become stale after it has been read.

**Test.** `test_a_rerun_during_job_pagination_discards_the_read` serves two pages of ordinary lint jobs and advances the attempt. It failed before and passed after. The stable later-page failure test also passed.

### 4. Low · The integration fake ignores pagination

`cmapi/tests/service/gitserver.py:418` and `:422` return every run or job in one response. Two jobs requested with `per_page=1` both appear on the first page. A worker integration test using this fake therefore cannot catch a dropped later page. The separate adapter transport in `test_github_actions_ci.py:26` does paginate.

The patch slices both fake endpoints, preserves filters in the next link, returns the full matching count, and serves the run metadata used by the production consistency check. The fake models the current execution of a run. The controlled transport test in finding 3 models a change of attempt.

**Test.** `test_stubgithub_pages_jobs_over_the_http_boundary` checks both bodies and follows the first response’s link. It failed before and passed after.

## Checks that held on the submitted code

| Question | Result |
|---|---|
| Job state | `github.py:47` treats unfinished jobs and completed jobs with a null conclusion as pending. Only completed/success passes. Skipped, neutral, cancelled, timed_out, action_required and failure all fail. This is cmapi’s policy. |
| Duplicate names and missing CI | `github.py:42` takes failure over pending over success for reported jobs. `pr_checks.py:68` defaults each missing required context to pending. Both required names must pass. |
| Pagination and cap | `github.py:244` rebuilds each request on the original host, retaining filters and setting page numbers from 1 and `per_page=100`. A next link requests another page. Refused pages and a continuation beyond 100 pages raise. The tests reach later runs and later jobs. At line 281, 1,000 or more **collected** runs raise `IncompleteList`, including exactly 1,000. The guard counts entries, without consulting `total_count`. This confirms the cap on a normally paginated response. |
| Other commits and finished PRs | `github.py:285` rejects a returned run whose SHA differs from the REST PR head. A closed or merged PR returns state without an Actions call at line 269. Finding 2 concerns the additional comparison needed with the approval. |
| Worker writes | All production calls to `set_check` are in `pr_checks.py:133–137`. Both CI writes require `post_statuses and posts_ci and not external_ci`. GitHub sets `posts_ci=False`. Default GitHub posts only `cmapi/check` once checks reach the posting stage. Both flags off posts nothing. Host checks off with `postStatus: true` posts only `cmapi/check`. The generic provider method at `github.py:291` accepts an arbitrary context when explicitly called. The restriction is on the worker’s call paths. |
| Wait and failure | `pr_checks.py:71` waits only while a required context is pending and none has failed. A reported failure goes through validation and the failure path at line 144 even if its peer is missing. `_wait_for_ci` compares elapsed time since job creation with `delivery.syncTimeout`, closes and fails on a poll still pending at or beyond that bound, and resets attempts on an ordinary wait. The deadline is checked during a pending poll. Scheduling can delay that poll and a green result processed late does not run the timeout check. |
| Outage | Transport failures, 429 and 5xx raise `GitUnavailable` in `core/git/base.py:235`. Refused Actions pages also raise in `github.py:250`. The worker records and retries errors with backoff in `worker.py:131–173`. “Retried” holds for a transient outage. A persistent outage can exhaust the five-attempt budget and fail a pre-apply request. Errors never become a successful check. |
| Defaults and Gitea | Missing YAML key falls back to true at `core/context.py:163`, the factory defaults true at `core/git/__init__.py:40`, and the direct GitHub constructor defaults true at `github.py:66`. The CRC overlay explicitly sets true at `deploy/manifests/environments/crc/20-config.yaml:34`. Gitea takes the separate factory path and inherits `external_ci=False`, `post_statuses=True`, `posts_ci=True` at `core/git/base.py:190–197`. Its stand-in writes all three contexts. |
| Docs and metrics | docs/02 line 1903, docs/13 lines 118 and 627, docs/18 lines 92–93, docs/19 lines 43–46 and 169–170, and GLOSSARY lines 121–122 and 140 describe the new defaults, source and posting behavior. Their references to the config repo’s CI read more narrowly than the submitted selector (finding 1). The patch makes the filename/trigger and troubleshooting instructions explicit. The metric operations are `ci_runs` and `ci_jobs`, matching `core/observability.py:51`. |

## Primary GitHub evidence

Read on **2026-12-01**. The adapter sends API version `2022-11-28`. These are documentation checks. No live repository, token permissions, branch-protection installation or historical run was inspected.

- Repository scope and cap. GitHub says “Lists all workflow runs for a repository” and specifies “up to 1,000 results for each search” with filters including `head_sha`. The example JSON has `total_count` and `workflow_runs`. Each run exposes `id`, `head_sha`, `workflow_id`, `path`, `event`, `pull_requests` and `run_attempt`. The fake’s envelopes and types for its populated fields match the examples. Its original omission of associations and attempt numbers limits what its tests can establish. [Workflow runs](https://docs.github.com/en/rest/actions/workflow-runs?apiVersion=2022-11-28#list-workflow-runs-for-a-repository)
- Workflow selection. “You can replace `workflow_id` with the workflow file name.” The workflow-specific endpoint accepts both `event` and `head_sha`. A push and a pull-request run are separately selectable. [List workflow runs for a workflow](https://docs.github.com/en/rest/actions/workflow-runs?apiVersion=2022-11-28#list-workflow-runs-for-a-workflow)
- Jobs, attempts and page size. “`latest` returns jobs from the most recent execution of the workflow run.” The response example contains `total_count`, `jobs`, `id`, `run_id`, `head_sha`, `name`, `status` and `conclusion`. Both list endpoints document `page` and `per_page`, with default size 30 and maximum 100. The attempt-specific endpoint also accepts a numbered attempt. [Workflow jobs](https://docs.github.com/en/rest/actions/workflow-jobs?apiVersion=2022-11-28#list-jobs-for-a-workflow-run) · [Workflow runs](https://docs.github.com/en/rest/actions/workflow-runs?apiVersion=2022-11-28#list-workflow-runs-for-a-repository)
- Pagination. “When a response is paginated, the response headers will include a `link` header.” GitHub documents the next relation. The unit fake produces that relation, although its original link text drops the original filters. The production client reconstructs those filters itself. [REST pagination](https://docs.github.com/en/rest/using-the-rest-api/using-pagination-in-the-rest-api#using-link-headers)
- Reruns. The run ID “does not change if you re-run the workflow run.” The attempt counter “increments with each re-run.” This is why checking the ID at page boundaries would be insufficient. [Variables reference](https://docs.github.com/en/actions/reference/workflows-and-actions/variables)
- Execution SHA. “Because `actions/checkout` uses `GITHUB_REF` by default, it checks out the merge branch.” A default PR checkout can therefore validate a merge result. The adapter reads the REST run association with the PR head. Those are different fields serving different purposes. [Events that trigger workflows](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#how-the-merge-branch-affects-your-workflow)
- Merge pin. GitHub defines the merge request’s `sha` as “SHA that pull request head must match to allow merge.” cmapi passes its expected head in `github.py:302–304`. This checks the merge input and does not bind previously collected CI results to it. [Merge a pull request](https://docs.github.com/en/rest/pulls/pulls?apiVersion=2022-11-28#merge-a-pull-request)
- Check source and permissions. “GitHub Actions generates checks, not commit statuses, when workflows are run.” The fine-grained PAT permission table puts the workflow run and job reads under Actions read and status creation under Commit statuses write. The adapter uses those endpoints. [Status checks](https://docs.github.com/en/pull-requests/reference/status-checks) · [PAT endpoint permission table](https://docs.github.com/en/rest/authentication/permissions-required-for-fine-grained-personal-access-tokens)

## Test commands and limits

Used the supplied virtual environment and database URL, from the applicable snapshot’s `cmapi/` directory under `export/`. For repeating a blocked database test I set `CMAPI_MIGRATE_WAIT_SECONDS=0` to report the same connection error immediately. The initial PR run used the default migration wait. Let `run` stand for:

```sh
run() {
  CMAPI_TEST_DATABASE_URL=postgresql://cmapi:cmapi@127.0.0.1:55432/cmapi_r769 \
  PYTHONPATH=src:tests/service \
  /Users/olasumbo/gitRepos/workbench/cmapi/wt-655-outputs/venv-merged/bin/python \
    -m pytest "$@" -q -W ignore -p no:cacheprovider
}
```

- **Before and after the review fixes** — `run tests/service/test_github_actions_ci.py tests/service/test_delivery_states_review.py tests/service/test_git_layer.py -k 'lookup or only_runs_associated or rest_and_approved or rerun_during_job or stubgithub_pages'`. With the final test files over unmodified PR production code and its unmodified HTTP fake, **9 failed, 138 deselected**. With the fix, **9 passed, 138 deselected**. The failing assertions exercised run selection, SHA selection, the worker’s wait path, rerun consistency and pagination.
- **Original PR adapter and named end-to-end case** — `run tests/service/test_github_actions_ci.py tests/service/test_git_layer.py::test_7_3_a_pr_does_not_merge_on_ci_statuses_that_only_the_worker_posted`. **41 passed, 2 fixture errors**. A second run of the named case alone on the PR, and a separate run with main production code plus the PR test and HTTP fake, each returned **2 fixture errors**. libpq reported `Operation not permitted` connecting to `127.0.0.1:55432`. A connection to the maintenance database to check/create `cmapi_r769` was also denied.
- **Independent main/PR control** — `run tests/service/test_git_layer.py::test_7_3_host_ci_off_reads_nothing_and_on_reads_the_actions_jobs_never_statuses_or_check_runs` using the submitted test. **1 failed on main, 1 passed on the PR**. Main’s default returned empty checks. With host CI explicitly on, main source reads commit statuses at `github.py:252`. This control checks the adapter change. It does not establish a merge outcome. Further, the shared `layer` fixture at `test_git_layer.py:104` asserts the new defaults and accesses `posts_ci`, which main lacks. Even with PostgreSQL, an unmodified-fixture error on main cannot demonstrate the named test’s behavioral claim.
- **Fixed selection** — the following commands passed **65 service cases** (7 DB-dependent cases deselected) and **1 template case**. Ran service and core separately because the service tests import their own `conftest` by name.

```sh
run tests/service/test_github_actions_ci.py tests/service/test_delivery_states_review.py \
  tests/service/test_git_layer.py::test_7_3_host_ci_off_reads_nothing_and_on_reads_the_actions_jobs_never_statuses_or_check_runs \
  tests/service/test_git_layer.py::test_stubgithub_pages_jobs_over_the_http_boundary \
  tests/service/test_plain_manifests.py::test_crc_writes_through_github_and_apply_delivery \
  tests/service/test_review_288_f5.py \
  -k 'not failed_host_ci and not host_ci_context and not host_ci_that_never and not green_host_ci'
run tests/core/test_config_repo_ci.py::test_the_workflows_job_names_are_the_check_runs_the_worker_waits_for
```

The source graph served another checkout with 30 stale files. All code conclusions above use the supplied export or the indicated local Git objects. I checked that the patch applies cleanly to pristine PR-head files and produces byte-for-byte the files tested.

## Full fix and regression tests

The unified diff below applies from `export/`. Its paths are relative to that directory.

```diff
diff --git a/cmapi/src/cmapi/core/git/github.py b/cmapi/src/cmapi/core/git/github.py
--- a/cmapi/src/cmapi/core/git/github.py
+++ b/cmapi/src/cmapi/core/git/github.py
@@ -22,7 +22,7 @@
 
     GET  /repos/{o}/{r}/pulls?head=&state=open      POST /repos/{o}/{r}/pulls          GET /repos/{o}/{r}/pulls/{n}
     PUT  /repos/{o}/{r}/pulls/{n}/merge {sha}       PATCH /repos/{o}/{r}/pulls/{n}     POST /repos/{o}/{r}/issues/{n}/comments
-    GET  /repos/{o}/{r}/actions/runs?head_sha=      GET /repos/{o}/{r}/actions/runs/{id}/jobs?filter=latest
+    GET  /repos/{o}/{r}/actions/workflows/ci.yml/runs?head_sha=      GET /repos/{o}/{r}/actions/runs/{id}/jobs?filter=latest
     POST /repos/{o}/{r}/statuses/{sha}              GET /repos/{o}/{r}/pulls?state=open (list)
     The API process, reads only: GET /repos/{o}/{r}/branches/{b}, /contents/{path}?ref= (the folder's tree sha), /commits?sha=,
     /git/commits/{sha}, /git/trees/{sha}[?recursive=1] (the folder read_folder reads, and the one a delete lists, #616),
@@ -242,17 +242,18 @@
         return existing
 
     def _pages(self, operation: str, path: str, key: str | None, **params: Any) -> list[Mapping[str, Any]]:
-        """Every entry of a paginated list, or GitUnavailable: an unread page could hold the answer. The Link header says only
-        whether there is a next page. Its URL is not called, because this client sends the token with every request."""
-        entries: list[Mapping[str, Any]] = []
+        return [entry for batch in self._page_batches(operation, path, key, **params) for entry in batch]
+
+    def _page_batches(self, operation: str, path: str, key: str | None, **params: Any) -> Iterable[list[Mapping[str, Any]]]:
+        """Request each page on the original host. The Link header indicates whether another page exists."""
         for page in range(1, self.MAX_PAGES + 1):
             r = self._call(operation, "GET", path, params={**params, "per_page": 100, "page": page}, ok=(200,))
             if r.status_code != 200:
                 raise GitUnavailable(f"{operation}: GET {path} page {page}: {r.status_code} {self.host_text(r, 200)}")
             body = r.json()
-            entries.extend((body.get(key) or []) if key else body)
+            yield body[key] if key else body
             if "next" not in r.links:
-                return entries
+                return
         raise GitUnavailable(f"{operation}: GET {path} has more than {self.MAX_PAGES} pages")
 
     def list_open(self, prefix: str) -> list[PrRef]:
@@ -270,22 +271,34 @@
             merged = bool(p.get("merged"))
             return PrStatus(state="merged" if merged else "closed", checks={}, merge_sha=p.get("merge_commit_sha") if merged else None,
                             head_sha=head)
-        return PrStatus(state="open", checks=self._actions_checks(head) if self.external_ci else {}, head_sha=head)
-
-    def _actions_checks(self, head: str) -> dict[str, CheckState]:
-        """The workflow jobs of every Actions run on the PR head, by job name: a job named ci/kyverno is the check run
-        ci/kyverno that branch protection requires (measured: the job and its check run share their name and id). filter=latest
-        reads a re-run's newest attempt alone. Two jobs of one name read as the worse, so a job of another workflow that passes
-        never hides the failure of the configured one. Commit statuses are not read: the worker's own token can post those."""
-        runs = self._pages("ci_runs", f"{self._repo()}/actions/runs", "workflow_runs", head_sha=head)
+        checks = self._actions_checks(pr) if self.external_ci and head and head == pr.head_sha else {}
+        return PrStatus(state="open", checks=checks, head_sha=head)
+
+    def _actions_checks(self, pr: PrRef) -> dict[str, CheckState]:
+        """Read the config repository's ci.yml for this PR and approved head."""
+        head = pr.head_sha
+        runs = self._pages("ci_runs", f"{self._repo()}/actions/workflows/ci.yml/runs", "workflow_runs",
+                           head_sha=head, event="pull_request")
         if len(runs) >= self.MAX_RUNS_PER_SHA:
             raise IncompleteList(f"{len(runs)} workflow runs on {head[:8]}: GitHub lists at most {self.MAX_RUNS_PER_SHA}")
         checks: dict[str, CheckState] = {}
         for run in runs:
-            if run.get("head_sha") != head:     # the filter is GitHub's; a run of another commit says nothing about this one
+            if run.get("head_sha") != head or run.get("event") != "pull_request":
                 continue
-            for job in self._pages("ci_jobs", f"{self._repo()}/actions/runs/{run['id']}/jobs", "jobs", filter="latest"):
-                checks[job["name"]] = _worse(checks.get(job["name"]), _job_state(job))
+            if not any(link["number"] == pr.number for link in run.get("pull_requests", [])):
+                continue
+            path = f"{self._repo()}/actions/runs/{run['id']}"
+            pages = self._page_batches("ci_jobs", f"{path}/jobs", "jobs", filter="latest")
+            for page, jobs in enumerate(pages, start=1):
+                for job in jobs:
+                    checks[job["name"]] = _worse(checks.get(job["name"]), _job_state(job))
+            if page > 1:
+                # Each page asked for latest independently. Discard the poll if a rerun crossed the read.
+                latest = self._call("ci_runs", "GET", path, ok=(200,))
+                if latest.status_code != 200:
+                    raise GitUnavailable(f"ci_runs: GET {path}: {latest.status_code} {self.host_text(latest, 200)}")
+                if latest.json()["run_attempt"] != run["run_attempt"]:
+                    return {}
         return checks
 
     def set_check(self, sha: str, context: str, state: CheckState, description: str, target_url: str | None = None) -> None:
diff --git a/cmapi/src/cmapi/jobs/pr_checks.py b/cmapi/src/cmapi/jobs/pr_checks.py
--- a/cmapi/src/cmapi/jobs/pr_checks.py
+++ b/cmapi/src/cmapi/jobs/pr_checks.py
@@ -68,7 +68,8 @@
     ci = {c: status.checks.get(c, "pending") for c in CI_CONTEXTS} if ctx.git.external_ci else {}
     ci_failed = [c for c, state in ci.items() if state == "failure"]
     ci_waiting = [c for c, state in ci.items() if state == "pending"]
-    if ci_waiting and not ci_failed:
+    ci_head_ok = not ctx.git.external_ci or status.head_sha == pr.head_sha
+    if ci_head_ok and ci_waiting and not ci_failed:
         _wait_for_ci(ctx, repo, jobs, row, job, pr, ci_waiting)
         return
     head = ctx.git.branch_head(pr.branch) or pr.head_sha
@@ -85,7 +86,7 @@
         outside = sorted(ctx.git.changed_paths(head) - set(row.plan["files"]))
     except IncompleteList as exc:      # a list that the host cut cannot show that nothing is outside the plan: the check fails
         outside = [f"a list that is not complete: {exc}"]
-    cmapi_ok = not outside and head == pr.head_sha and tree == expected and plan_hash(actual) == row.plan_hash
+    cmapi_ok = ci_head_ok and not outside and head == pr.head_sha and tree == expected and plan_hash(actual) == row.plan_hash
     if cmapi_ok and row.action == "delete":
         # tree holds only the manifests: a delete's head holds nothing of the folder, at any depth, or the posted check would
         # pass a head that keeps a path, which a person could then merge by hand (#616).
@@ -143,7 +144,8 @@
                {"findings": [f.message for f in findings], "head": head})
     if errors or not cmapi_ok or ci_failed:
         # The Policies tab lists a CI refusal beside the plan-time ones (#302), with the request it failed.
-        why = (f"the pull request touches paths outside the plan: {', '.join(outside[:3])}" if outside else
+        why = (f"host CI reported head {status.head_sha!r}, expected {pr.head_sha}" if not ci_head_ok else
+               f"the pull request touches paths outside the plan: {', '.join(outside[:3])}" if outside else
                f"the head moved from {pr.head_sha[:8]} to {head[:8]} after the pull request was opened" if head != pr.head_sha else
                f"the head differs from the approved plan {row.plan_hash[:12]}")
         extra = [{"source": "cmapi", "policy": "cmapi-check", "rule": None, "kyvernoRule": None, "path": None,
diff --git a/cmapi/tests/service/gitserver.py b/cmapi/tests/service/gitserver.py
--- a/cmapi/tests/service/gitserver.py
+++ b/cmapi/tests/service/gitserver.py
@@ -259,6 +259,19 @@
 
 # --------------------------------------------------------------------------- a stub of GitHub's PR API over a real bare repository
 
+def _actions_page(request, key, items):
+    import httpx
+
+    page = int(request.url.params.get("page", 1))
+    size = min(100, int(request.url.params.get("per_page", 30)))
+    end = page * size
+    headers = {}
+    if end < len(items):
+        next_url = request.url.copy_set_param("page", str(page + 1))
+        headers["Link"] = f'<{next_url}>; rel="next"'
+    return httpx.Response(200, json={"total_count": len(items), key: items[end - size:end]}, headers=headers)
+
+
 class StubGitHub:
     """GitHub's REST paths that core/git/github.py calls for the PR, served over a real bare repository: a merge is a real merge
     commit on main, made with git merge-tree and refused on a conflict, as GitHub refuses an unmergeable PR (405). Shaped by
@@ -298,10 +311,11 @@
         p = self._git("rev-parse", "--verify", "-q", f"refs/heads/{branch}", ok=(0, 1))
         return p.stdout.decode().strip() or None
 
-    def run_workflow(self, sha: str, jobs: dict[str, str | None]) -> dict:
+    def run_workflow(self, pr_number: int, sha: str, jobs: dict[str, str | None]) -> dict:
         """One workflow run on sha, shaped as GET actions/runs and actions/runs/{id}/jobs answer it."""
         run_id = 46_000_000_000 + len(self.runs)
-        run = {"id": run_id, "head_sha": sha, "path": ".github/workflows/ci.yml", "event": "pull_request",
+        run = {"id": run_id, "run_attempt": 1, "head_sha": sha, "path": ".github/workflows/ci.yml", "event": "pull_request",
+               "pull_requests": [{"number": pr_number}],
                "jobs": [{"id": run_id * 10 + i, "run_id": run_id, "name": name, "head_sha": sha,
                          "status": "in_progress" if conclusion is None else "completed", "conclusion": conclusion}
                         for i, (name, conclusion) in enumerate(jobs.items())]}
@@ -358,7 +372,7 @@
             self.opened += 1
             self.prs[n] = {"ref": body["head"], "state": "open", "merged": False, "sha": self.head(body["head"]), "title": body["title"]}
             if self.workflow is not None:          # on: pull_request (opened)
-                self.run_workflow(self.prs[n]["sha"], self.workflow)
+                self.run_workflow(n, self.prs[n]["sha"], self.workflow)
             if self.fail.get("pr_open") == "after":
                 del self.fail["pr_open"]
                 return httpx.Response(502, json={"message": "stub: opened, then failed"})
@@ -415,13 +429,20 @@
         if m and request.method == "GET":          # served as GitHub serves it; the adapter must not read it as CI (#60)
             sts = [{"context": c, "state": st} for c, st in self.statuses.get(m[1], {}).items()]
             return httpx.Response(200, json={"state": "success", "statuses": sts, "total_count": len(sts)})
-        if path == "/actions/runs" and request.method == "GET":
+        if path == "/actions/workflows/ci.yml/runs" and request.method == "GET":
             sha = request.url.params.get("head_sha")
-            runs = [{k: v for k, v in r.items() if k != "jobs"} for r in self.runs if sha is None or r["head_sha"] == sha]
-            return httpx.Response(200, json={"total_count": len(runs), "workflow_runs": runs})
-        m = _re.fullmatch(r"/actions/runs/(\d+)/jobs", path)
+            event = request.url.params.get("event")
+            runs = [{k: v for k, v in r.items() if k != "jobs"} for r in self.runs
+                    if r["path"] == ".github/workflows/ci.yml" and (event is None or r["event"] == event)
+                    and (sha is None or r["head_sha"] == sha)]
+            return _actions_page(request, "workflow_runs", runs)
+        m = _re.fullmatch(r"/actions/runs/(\d+)(/jobs)?", path)
         if m and request.method == "GET":
+            run = next((r for r in self.runs if r["id"] == int(m[1])), None)
+            if run is None:
+                return httpx.Response(404, json={"message": "Not Found"})
+            if not m[2]:
+                return httpx.Response(200, json={k: v for k, v in run.items() if k != "jobs"})
             assert request.url.params.get("filter") == "latest", "a re-run's newest attempt alone"
-            jobs = next((r["jobs"] for r in self.runs if r["id"] == int(m[1])), [])
-            return httpx.Response(200, json={"total_count": len(jobs), "jobs": jobs})
+            return _actions_page(request, "jobs", run["jobs"])
         raise AssertionError(f"{request.method} {path} is not a call the GitHub adapter makes")
diff --git a/cmapi/tests/service/test_delivery_states_review.py b/cmapi/tests/service/test_delivery_states_review.py
--- a/cmapi/tests/service/test_delivery_states_review.py
+++ b/cmapi/tests/service/test_delivery_states_review.py
@@ -155,3 +155,26 @@
     monkeypatch.setattr(CliValidator, "_kubeconform", lambda *a: pytest.fail("PR check bypassed worker admission"))
     with slots.hold(), pytest.raises(ValidatorBusy, match="busy"):
         checks._pr_checks(ctx, Repo(), Jobs(), r, NS())
+
+
+def test_pr_checks_refuses_ci_when_the_rest_and_approved_heads_disagree(monkeypatch):
+    from unittest.mock import Mock
+    from cmapi.core.render.manifests import plan_hash
+
+    checks = importlib.import_module("cmapi.jobs.pr_checks")
+    r, repo, jobs = row(), Repo(), Jobs()
+    r.env, r.plan_hash = "dev", plan_hash(r.plan["files"])
+    git = Mock(external_ci=True, post_statuses=True, posts_ci=False)
+    git.pr_status.return_value = PrStatus("open", {}, head_sha=MERGE)
+    git.branch_head.return_value = HEAD
+    git.changed_paths.return_value = set()
+    git.tree_files.return_value = r.plan["files"]
+    git.read_folder.return_value = ({}, HEAD)
+    ctx = NS(git=git, pipeline=NS(validator=NS(validate=lambda *a, **kw: [])), cfg=NS(raw_instance={"instance": {}}))
+    monkeypatch.setattr(checks, "_wait_for_ci", lambda *a: pytest.fail("waited on a different head"))
+    monkeypatch.setattr(checks, "record_ci", Mock())
+    repo.s = None
+    checks._pr_checks(ctx, repo, jobs, r, NS())
+    assert r.status == "failed" and jobs.queued == ["git_cleanup"]
+    assert git.set_check.call_args.args[:3] == (HEAD, "cmapi/check", "failure")
+    git.merge_check.assert_not_called()
diff --git a/cmapi/tests/service/test_git_layer.py b/cmapi/tests/service/test_git_layer.py
--- a/cmapi/tests/service/test_git_layer.py
+++ b/cmapi/tests/service/test_git_layer.py
@@ -656,9 +656,10 @@
         seen.append(request.url.path)
         if request.url.path.endswith("/pulls/7"):
             return httpx.Response(200, json={"state": "open", "merged": False, "head": {"sha": sha, "ref": "cmapi/CRC/r1"}})
-        if request.url.path.endswith("/actions/runs"):
+        if request.url.path.endswith("/actions/workflows/ci.yml/runs"):
             assert request.url.params["head_sha"] == sha
-            return httpx.Response(200, json={"total_count": 1, "workflow_runs": [{"id": 5, "head_sha": sha}]})
+            run = {"id": 5, "head_sha": sha, "event": "pull_request", "pull_requests": [{"number": 7}]}
+            return httpx.Response(200, json={"total_count": 1, "workflow_runs": [run]})
         if request.url.path.endswith("/actions/runs/5/jobs"):
             return httpx.Response(200, json={"total_count": 1, "jobs": [{"name": "ci/kyverno", "status": "completed",
                                                                         "conclusion": "success"}]})
@@ -694,7 +695,7 @@
     assert drive(w.ctx)[:3] == ["pr_checks", "apply", "merge"]
     assert w.view(rid)["status"] == "synced" and len(w.host.merges) == 1
     assert w.host.statuses == {head: {"cmapi/check": "success"}}, "the worker posts cmapi/check alone"
-    assert ("GET", "/repos/cmapi/cluster-configs-test/actions/runs") in w.host.requests
+    assert ("GET", "/repos/cmapi/cluster-configs-test/actions/workflows/ci.yml/runs") in w.host.requests
 
 
 @pytest.mark.parametrize("config", ["default", "hostChecks-true"])
@@ -1080,3 +1081,14 @@
     assert ws.contains(second, first) and not ws.contains(first, second)
     assert ws.contains("1.2.3", first) is False and ws.contains("f" * 40, first) is False
     ws.dispose()
+
+
+def test_stubgithub_pages_jobs_over_the_http_boundary(tmp_path):
+    host = StubGitHub(tmp_path)
+    host.runs.append({"id": 123, "jobs": [{"name": "first"}, {"name": "second"}]})
+    with httpx.Client(base_url=API, transport=httpx.MockTransport(host)) as client:
+        response = client.get(host.repo + "/actions/runs/123/jobs", params={"filter": "latest", "per_page": 1})
+        assert response.json() == {"total_count": 2, "jobs": [{"name": "first"}]}
+        last = client.get(response.links["next"]["url"])
+        assert last.json() == {"total_count": 2, "jobs": [{"name": "second"}]}
+        assert "next" not in last.links
diff --git a/cmapi/tests/service/test_github_actions_ci.py b/cmapi/tests/service/test_github_actions_ci.py
--- a/cmapi/tests/service/test_github_actions_ci.py
+++ b/cmapi/tests/service/test_github_actions_ci.py
@@ -17,6 +17,7 @@
 API = "https://github.test"
 PR = PrRef(7, "https://github.test/o/r/pull/7", "cmapi/CRC/r1", SHA)
 RUNS = "/repos/o/r/actions/runs"
+RUN_LOOKUP = "/repos/o/r/actions/workflows/ci.yml/runs"
 
 
 def job(name, conclusion="success", status="completed"):
@@ -44,16 +45,20 @@
         assert "/status" not in path, "a commit status is never read as CI: the bot's token can post one (#60)"
         if path == "/repos/o/r/pulls/7":
             return httpx.Response(200, json=pr or {"state": "open", "merged": False, "head": {"sha": SHA, "ref": PR.branch}})
-        if path == RUNS:
+        if path in (RUN_LOOKUP, RUNS):
             if on_runs:
                 return on_runs(request)
             assert request.url.params["head_sha"] == SHA
-            return paged(request, "workflow_runs", [{"id": i, "head_sha": SHA} for i in runs])
+            records = [{"id": i, "run_attempt": 1, "head_sha": SHA, "event": "pull_request",
+                        "pull_requests": [{"number": PR.number}]} for i in runs]
+            return paged(request, "workflow_runs", records)
         if path.startswith(RUNS + "/") and path.endswith("/jobs"):
             if on_jobs:
                 return on_jobs(request)
             assert request.url.params["filter"] == "latest", "a re-run's newest attempt alone"
             return paged(request, "jobs", runs[int(path.split("/")[-2])])
+        if path.startswith(RUNS + "/") and path.split("/")[-1].isdigit():
+            return httpx.Response(200, json={"run_attempt": 1})
         return httpx.Response(404, json={"message": f"not routed: {path}"})
     git = GitHubProvider(API, "o/r", "token", **kw)
     git._client = httpx.Client(base_url=API, transport=httpx.MockTransport(handle))
@@ -106,7 +111,7 @@
 
 
 @pytest.mark.parametrize("other", ["success", "failure"])
-def test_one_name_in_two_runs_reads_as_the_worse_so_another_workflow_cannot_hide_a_failure(other):
+def test_one_name_in_two_runs_of_the_ci_workflow_reads_as_the_worse(other):
     got = checks(runs={1: [job(CONTEXT_KYVERNO, "failure")], 2: [job(CONTEXT_KYVERNO, other)]})
     assert got == {CONTEXT_KYVERNO: "failure"}
 
@@ -118,7 +123,8 @@
 
 def test_a_run_of_another_commit_says_nothing_about_this_one():
     def runs(request):
-        return httpx.Response(200, json={"total_count": 1, "workflow_runs": [{"id": 1, "head_sha": "d" * 40}]})
+        run = {"id": 1, "head_sha": "d" * 40, "event": "pull_request", "pull_requests": [{"number": PR.number}]}
+        return paged(request, "workflow_runs", [run])
 
     def jobs(request):
         raise AssertionError("the jobs of another commit's run are not read")
@@ -128,7 +134,7 @@
 def test_it_asks_for_the_runs_of_the_pr_head_and_the_latest_attempt_of_each_job():
     seen = []
     provider(seen=seen).pr_status(PR)
-    runs = [r for r in seen if r.url.path == RUNS]
+    runs = [r for r in seen if r.url.path == RUN_LOOKUP]
     jobs = [r for r in seen if r.url.path.endswith("/jobs")]
     assert [r.url.params["head_sha"] for r in runs] == [SHA]
     assert [(r.url.path, r.url.params["filter"]) for r in jobs] == [(f"{RUNS}/1/jobs", "latest")]
@@ -207,3 +213,56 @@
 def test_a_finished_pr_needs_no_read_of_its_ci(pr, state, merge_sha):
     got = provider(pr=pr, on_runs=lambda r: httpx.Response(403, json={"message": "no"})).pr_status(PR)
     assert (got.state, got.merge_sha, dict(got.checks), got.head_sha) == (state, merge_sha, {}, SHA)
+
+
+def test_ci_run_lookup_identifies_the_workflow_event_and_head():
+    seen = []
+    provider(runs={}, seen=seen).pr_status(PR)
+    request, = [r for r in seen if "/actions/" in r.url.path]
+    assert request.url.path == "/repos/o/r/actions/workflows/ci.yml/runs"
+    assert dict(request.url.params) == {"head_sha": SHA, "event": "pull_request", "per_page": "100", "page": "1"}
+
+
+@pytest.mark.parametrize("event,numbers", [("push", [7]), ("pull_request", [8]), ("pull_request", [])])
+def test_only_runs_associated_with_this_pull_request_are_inspected(event, numbers):
+    def runs(request):
+        run = {"id": 1, "event": event, "pull_requests": [{"number": n} for n in numbers], "head_sha": SHA}
+        return httpx.Response(200, json={"total_count": 1, "workflow_runs": [run]})
+
+    def jobs(request):
+        pytest.fail("requested jobs outside this PR")
+
+    assert checks(on_runs=runs, on_jobs=jobs) == {}
+
+
+@pytest.mark.parametrize("observed", ["d" * 40, None])
+def test_ci_lookup_requires_the_open_pr_to_report_the_approved_head(observed):
+    def runs(request):
+        pytest.fail("requested CI without a matching approved head")
+
+    state = provider(pr={"state": "open", "head": {"sha": observed}}, on_runs=runs).pr_status(PR)
+    assert state.head_sha == observed
+    assert state.checks == {}
+
+
+def test_a_rerun_during_job_pagination_discards_the_read():
+    seen_pages = []
+
+    def handle(request):
+        path = request.url.path
+        if path.endswith("/pulls/7"):
+            return httpx.Response(200, json={"state": "open", "head": {"sha": SHA}})
+        if path.endswith("/runs"):
+            run = {"id": 1, "run_attempt": 1, "head_sha": SHA, "event": "pull_request",
+                   "pull_requests": [{"number": PR.number}]}
+            return paged(request, "workflow_runs", [run])
+        if path.endswith("/1/jobs"):
+            seen_pages.append(int(request.url.params["page"]))
+            return paged(request, "jobs", [job(f"lint-{i}") for i in range(101)])
+        assert path == RUNS + "/1"
+        return httpx.Response(200, json={"id": 1, "run_attempt": 2})
+
+    git = GitHubProvider(API, "o/r", "token")
+    git._client = httpx.Client(base_url=API, transport=httpx.MockTransport(handle))
+    assert git.pr_status(PR).checks == {}
+    assert seen_pages == [1, 2]
diff --git a/docs/18-configuration.md b/docs/18-configuration.md
--- a/docs/18-configuration.md
+++ b/docs/18-configuration.md
@@ -89,7 +89,7 @@
 | `instance.git.url` | text (URL) | `<webUrl>/<repository>.git` | The URL the worker's Git layer clones and pushes (#286): `https://host/path`, `ssh://git@host[:port]/path` or `git@host:path`. cmapi refuses `http://` and `git://` (no TLS), and a user or a token in an `https` URL (`core/git/transport.py`, `parse_remote`) |
 | `instance.git.username` | text | `x-access-token` | For Git over HTTPS: the username sent with the token. The bot account's name, `cmapi-git-bot`, on GitHub |
 | `instance.git.commitEmail` | text | `cmapi-git-bot@noreply.invalid` | The email of the commits' author and committer, `cmapi-git-bot`. Set it to the bot account's no-reply address on its host |
-| `instance.git.hostChecks` | boolean | `true` | Host CI, GitHub only (#60). When `true`, the configuration repository's GitHub Actions run kubeconform and Kyverno: the worker waits for the workflow jobs `ci/kubeconform` and `ci/kyverno` of the PR head, read through the Actions API, and posts the commit status `cmapi/check` alone. It never reads a commit status as CI, since the bot's token can post one, and never calls the Checks API. The token needs Actions read and Commit statuses read and write. `false` reads no CI and posts nothing; cmapi's own checks are then the only gate. The Gitea stand-in has no runner and ignores the key |
+| `instance.git.hostChecks` | boolean | `true` | Host CI, GitHub only (#60). When `true`, the configuration repository must run `.github/workflows/ci.yml` for the `pull_request` event on this PR: the worker waits for the workflow jobs `ci/kubeconform` and `ci/kyverno` of the PR head, read through the Actions API, and posts the commit status `cmapi/check` alone. It never reads a commit status as CI, since the bot's token can post one, and never calls the Checks API. The token needs Actions read and Commit statuses read and write. `false` reads no CI and posts nothing; cmapi's own checks are then the only gate. The Gitea stand-in has no runner and ignores the key |
 | `instance.git.postStatus` | boolean | `false` | With `hostChecks: false`, still post `cmapi/check` as a commit status. On GitHub the worker never posts `ci/*`. Needs Commit statuses write |
 | `instance.directory` | mapping | none | Where to send a caller for the other environments. Each entry has `url`, `environments` and an optional `portalUrl`. cmapi puts them in every 422 answer `environment-not-served`, and leaves out a URL that the entry does not give (`environment_not_served`, `core/config.py`; #671). `environments` is a list, and `url` and `portalUrl` are absolute http(s) URLs: another shape stops the start (`_directory_problems`) |
 | `instance.cors.allowedOrigins` | list of origins | `[]` | The origins of other hosts that can call the API from a browser. With no key or an empty list, CORS is off. An origin is `https://host[:port]`, in lower case, or `http://localhost`, `http://127.0.0.1` or `http://[::1]`, with no path and no default port. A wildcard stops the start (`core/cors.py`) |
diff --git a/docs/19-setup-connections-to-git.md b/docs/19-setup-connections-to-git.md
--- a/docs/19-setup-connections-to-git.md
+++ b/docs/19-setup-connections-to-git.md
@@ -43,7 +43,7 @@
    | Actions | Read-only | Host CI (`instance.git.hostChecks`, on by default): the workflow runs of the PR head and their jobs `ci/kubeconform` and `ci/kyverno` |
    | Commit statuses | Read and write | Host CI, or `instance.git.postStatus`: posting `cmapi/check` |
 
-   Do not add Checks. A fine-grained token has no Checks permission, and cmapi does not use the Checks API (BUG-69, #279). The Actions permission covers `GET /repos/{owner}/{repo}/actions/runs` and `GET /repos/{owner}/{repo}/actions/runs/{run_id}/jobs` ([Permissions required for fine-grained personal access tokens](https://docs.github.com/en/rest/authentication/permissions-required-for-fine-grained-personal-access-tokens), "Repository permissions for Actions", read on 2026-12-01). Leave out Actions and Commit statuses only when both `hostChecks` and `postStatus` are `false`.
+   Do not add Checks. A fine-grained token has no Checks permission, and cmapi does not use the Checks API (BUG-69, #279). The Actions permission covers `GET /repos/{owner}/{repo}/actions/workflows/ci.yml/runs`, `GET /repos/{owner}/{repo}/actions/runs/{run_id}/jobs` and the run detail read used to check a paginated result ([Permissions required for fine-grained personal access tokens](https://docs.github.com/en/rest/authentication/permissions-required-for-fine-grained-personal-access-tokens), "Repository permissions for Actions", read on 2026-12-01). Leave out Actions and Commit statuses only when both `hostChecks` and `postStatus` are `false`.
 5. Click **Generate token**, and copy it. GitHub shows it only once.
 
 Load it from the clipboard on stdin, so it is on no command line, in no shell history and on no screen:
@@ -166,7 +166,7 @@
 | A Git operation is refused for the host key | The host's key is not in `known_hosts`, or it changed | Compare with the host's published fingerprints (section 4). Add a key only after that check |
 | `No user exists for uid ...` from ssh | The container runs as a UID with no `/etc/passwd` entry, outside CRI-O | cmapi sets nss_wrapper for its ssh processes when this happens. On OpenShift, CRI-O adds the entry, and `/etc/passwd` stays `0644` |
 | A PR call answers 401 or 403 | The token expired or was revoked, or a permission of section 2 is missing | A new token (section 6) |
-| Every request fails at `pr_checks` with `ci_runs: GET .../actions/runs page 1: 403 ... Resource not accessible by personal access token` | Host CI is on and the token has no Actions read | Add **Actions: Read-only** to the token (section 2) |
-| Requests wait at `pr_checks` ("waiting for ci/kubeconform, ci/kyverno from the Git host's CI") and fail at `delivery.syncTimeout` | The repository's workflow did not run on the PR, or its jobs are not named `ci/kubeconform` and `ci/kyverno` | Copy `examples/cluster-configs/.github/` into the repository. The job names are the contract |
+| Every request fails at `pr_checks` with `ci_runs: GET .../actions/workflows/ci.yml/runs page 1: 403 ... Resource not accessible by personal access token` | Host CI is on and the token has no Actions read | Add **Actions: Read-only** to the token (section 2) |
+| Requests wait at `pr_checks` ("waiting for ci/kubeconform, ci/kyverno from the Git host's CI") and fail at `delivery.syncTimeout` | The repository's workflow did not run on the PR, or its jobs are not named `ci/kubeconform` and `ci/kyverno` | Copy `examples/cluster-configs/.github/` into the repository. Keep the workflow filename, PR trigger and both job names |
 | Every request ends `failed` at push_branch, with "a head that is not cmapi's" | A person pushed to a `cmapi/*` branch | cmapi never overwrites a person's commit. Remove that branch on the host, then `:retry` the request |
 | A request stays `merge_failed` | The merge was refused after the change was applied: a conflict, a moved folder, or the host refused | The reason is on the PR and on the request's timeline. Fix the cause, then `:retry`. cmapi never rolls the cluster back |
```
