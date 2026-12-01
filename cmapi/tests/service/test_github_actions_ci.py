"""GitHub's PR adapter reads host CI from the config repository's Actions: the workflow jobs of the PR head, by name, through
the Actions API (#60). Not the commit statuses, which the bot's own token can post, and not the Checks API, which a
fine-grained token cannot call (BUG-69, #279). Host CI is on by default. The provider runs on a MockTransport shaped by GitHub's
REST docs, "Workflow runs" and "Workflow jobs" (fetched 2026-12-01), and by the answers measured on cmapi-cluster-configs that
day (run 45649310281: jobs ci/kubeconform and ci/kyverno, each the check run of the same name and id, app github-actions)."""
from __future__ import annotations

import httpx
import pytest

from cmapi.core.git.base import GitUnavailable, IncompleteList
from cmapi.core.git.github import GitHubProvider
from cmapi.core.ports import PrRef
from cmapi.jobs.pr_checks import CONTEXT_KUBECONFORM, CONTEXT_KYVERNO

SHA = "c" * 40
API = "https://github.test"
PR = PrRef(7, "https://github.test/o/r/pull/7", "cmapi/CRC/r1", SHA)
RUNS = "/repos/o/r/actions/runs"
RUN_LOOKUP = "/repos/o/r/actions/workflows/ci.yml/runs"


def run_of(run_id=1, **fields):
    """One pull_request run of this PR as GitHub lists it. pull_requests is empty, as measured on cmapi-cluster-configs."""
    return {"id": run_id, "run_attempt": 1, "head_sha": SHA, "event": "pull_request", "head_branch": PR.branch,
            "head_repository": {"full_name": "o/r"}, "pull_requests": [], **fields}


def job(name, conclusion="success", status="completed"):
    return {"name": name, "status": status, "conclusion": conclusion, "head_sha": SHA}


def paged(request, key, items):
    per_page, page = min(int(request.url.params.get("per_page", 30)), 100), int(request.url.params.get("page", 1))
    chunk = items[(page - 1) * per_page:page * per_page]
    headers = {}
    if page * per_page < len(items):
        headers["Link"] = f'<{API}{request.url.path}?per_page={per_page}&page={page + 1}>; rel="next"'
    return httpx.Response(200, json={"total_count": len(items), key: chunk}, headers=headers)


def provider(runs=None, *, seen=None, pr=None, on_runs=None, on_jobs=None, **kw):
    """runs: {run id: [jobs]} on SHA."""
    runs = {1: [job(CONTEXT_KUBECONFORM), job(CONTEXT_KYVERNO)]} if runs is None else runs

    def handle(request):
        if seen is not None:
            seen.append(request)
        path = request.url.path
        assert "check-runs" not in path and "check-suites" not in path, "the Checks API is never called"
        assert "/status" not in path, "a commit status is never read as CI: the bot's token can post one (#60)"
        if path == "/repos/o/r/pulls/7":
            return httpx.Response(200, json=pr or {"state": "open", "merged": False, "head": {"sha": SHA, "ref": PR.branch}})
        if path in (RUN_LOOKUP, RUNS):
            if on_runs:
                return on_runs(request)
            assert request.url.params["head_sha"] == SHA
            return paged(request, "workflow_runs", [run_of(i) for i in runs])
        if path.startswith(RUNS + "/") and path.endswith("/jobs"):
            if on_jobs:
                return on_jobs(request)
            assert request.url.params["filter"] == "latest", "a re-run's newest attempt alone"
            return paged(request, "jobs", runs[int(path.split("/")[-2])])
        if path.startswith(RUNS + "/") and path.split("/")[-1].isdigit():
            return httpx.Response(200, json={"run_attempt": 1})
        return httpx.Response(404, json={"message": f"not routed: {path}"})
    git = GitHubProvider(API, "o/r", "token", **kw)
    git._client = httpx.Client(base_url=API, transport=httpx.MockTransport(handle))
    return git


def checks(**kw):
    return dict(provider(**kw).pr_status(PR).checks)


def test_state_only_read_skips_the_actions_api():
    seen = []

    status = provider(seen=seen).pr_status(PR, ci=False)

    assert status.state == "open" and status.checks == {}
    assert [r.url.path for r in seen] == ["/repos/o/r/pulls/7"]


def test_host_ci_is_on_by_default_and_the_worker_posts_cmapi_check_alone():
    git = GitHubProvider(API, "o/r", "token")
    assert (git.external_ci, git.post_statuses, git.posts_ci) == (True, True, False)


def test_host_ci_off_reads_nothing_and_posts_nothing():
    seen = []
    git = provider(seen=seen, host_checks=False)
    assert git.pr_status(PR).checks == {} and not git.external_ci and not git.post_statuses and not git.posts_ci
    assert [r.url.path for r in seen] == ["/repos/o/r/pulls/7"]


def test_post_status_without_host_ci_still_posts_no_ci_context():
    git = GitHubProvider(API, "o/r", "token", host_checks=False, post_status=True)
    assert git.post_statuses and not git.posts_ci and not git.external_ci


def test_the_two_jobs_of_the_workflow_read_as_the_two_ci_contexts():
    assert checks() == {CONTEXT_KUBECONFORM: "success", CONTEXT_KYVERNO: "success"}


@pytest.mark.parametrize("status,conclusion,expected", [
    ("completed", "success", "success"),
    ("completed", "failure", "failure"),
    ("completed", "cancelled", "failure"),
    ("completed", "timed_out", "failure"),
    ("completed", "action_required", "failure"),
    ("completed", "skipped", "failure"),          # validated nothing: not a pass here, though branch protection passes it
    ("completed", "neutral", "failure"),
    ("completed", None, "pending"),               # completed before its conclusion is there (#87, e6300b8c)
    ("queued", None, "pending"),
    ("in_progress", None, "pending"),
    ("waiting", None, "pending"),
    ("requested", None, "pending"),
    ("pending", None, "pending"),
    ("in_progress", "success", "pending"),        # unfinished, whatever the conclusion field says
])
def test_each_job_state_reads_as_a_check_state(status, conclusion, expected):
    assert checks(runs={1: [job(CONTEXT_KYVERNO, conclusion, status)]}) == {CONTEXT_KYVERNO: expected}


@pytest.mark.parametrize("other", ["success", "failure"])
def test_one_name_in_two_runs_of_the_ci_workflow_reads_as_the_worse(other):
    got = checks(runs={1: [job(CONTEXT_KYVERNO, "failure")], 2: [job(CONTEXT_KYVERNO, other)]})
    assert got == {CONTEXT_KYVERNO: "failure"}


def test_a_name_that_no_job_carries_is_not_invented():
    assert checks(runs={1: [job(CONTEXT_KUBECONFORM)]}) == {CONTEXT_KUBECONFORM: "success"}
    assert checks(runs={}) == {}


def test_a_run_of_another_commit_says_nothing_about_this_one():
    def runs(request):
        return paged(request, "workflow_runs", [run_of(head_sha="d" * 40)])

    def jobs(request):
        raise AssertionError("the jobs of another commit's run are not read")
    assert checks(on_runs=runs, on_jobs=jobs) == {}


def test_it_asks_for_the_runs_of_the_pr_head_and_the_latest_attempt_of_each_job():
    seen = []
    provider(seen=seen).pr_status(PR)
    runs = [r for r in seen if r.url.path == RUN_LOOKUP]
    jobs = [r for r in seen if r.url.path.endswith("/jobs")]
    assert [r.url.params["head_sha"] for r in runs] == [SHA]
    assert [(r.url.path, r.url.params["filter"]) for r in jobs] == [(f"{RUNS}/1/jobs", "latest")]


def test_a_failure_on_a_later_page_of_jobs_counts():
    got = checks(runs={1: [job(f"other-{i}") for i in range(150)] + [job(CONTEXT_KYVERNO, "failure")]})
    assert len(got) == 151 and got[CONTEXT_KYVERNO] == "failure"


def test_a_run_on_a_later_page_of_runs_is_read():
    runs = {i: [] for i in range(1, 151)}
    runs[150] = [job(CONTEXT_KYVERNO, "failure")]
    assert checks(runs=runs) == {CONTEXT_KYVERNO: "failure"}


def test_as_many_runs_as_github_can_list_for_one_commit_is_not_read_as_complete():
    """"This endpoint will return up to 1,000 results for each search when using ... head_sha" (REST docs, 2026-12-01)."""
    with pytest.raises(IncompleteList, match="1000"):
        provider(runs={i: [] for i in range(1, 1001)}).pr_status(PR)


def test_the_next_link_is_a_signal_and_is_never_followed_to_another_host():
    """The Authorization header goes with every request on this client, so a URL from a response is never called."""
    seen = []

    def evil(request):
        if request.url.params.get("page", "1") == "1":
            return httpx.Response(200, json={"workflow_runs": []}, headers={"Link": '<https://evil.test/steal?page=2>; rel="next"'})
        return httpx.Response(200, json={"workflow_runs": []})
    provider(on_runs=evil, seen=seen).pr_status(PR)
    assert {r.url.host for r in seen} == {"github.test"}


def test_a_host_that_never_stops_paging_is_an_error_not_a_partial_read():
    calls = []

    def endless(request):
        calls.append(request)
        return httpx.Response(200, json={"jobs": [job(CONTEXT_KYVERNO)]}, headers={"Link": f'<{API}/x?page=9>; rel="next"'})
    with pytest.raises(GitUnavailable, match="pages"):
        provider(on_jobs=endless).pr_status(PR)
    assert len(calls) == GitHubProvider.MAX_PAGES


@pytest.mark.parametrize("which", ["runs", "jobs"])
@pytest.mark.parametrize("code", [401, 403, 404, 422])
def test_a_refused_read_raises_instead_of_reading_as_no_ci(code, which):
    """403 is what a token without Actions read gets ("Resource not accessible by personal access token", #279): the request
    records it at each attempt and fails, never a wait read as CI that has not reported."""
    refuse = lambda r: httpx.Response(code, json={"message": "Resource not accessible by personal access token"})  # noqa: E731
    with pytest.raises(GitUnavailable, match=f"{code}.*Resource not accessible"):
        provider(**{f"on_{which}": refuse}).pr_status(PR)


@pytest.mark.parametrize("code", [429, 502])
def test_a_5xx_or_429_is_retryable(code):
    with pytest.raises(GitUnavailable):
        provider(on_runs=lambda r: httpx.Response(code, text="busy")).pr_status(PR)


def test_a_refused_later_page_of_runs_raises():
    def runs(request):
        if request.url.params.get("page", "1") == "1":
            return httpx.Response(200, json={"workflow_runs": [{"id": 1, "head_sha": SHA}]},
                                  headers={"Link": f'<{API}{request.url.path}?page=2>; rel="next"'})
        return httpx.Response(403, json={"message": "Resource not accessible"})
    with pytest.raises(GitUnavailable, match="403"):
        provider(on_runs=runs).pr_status(PR)


@pytest.mark.parametrize("pr,state,merge_sha", [
    ({"state": "closed", "merged": True, "merge_commit_sha": "d" * 40, "head": {"sha": SHA}}, "merged", "d" * 40),
    ({"state": "closed", "merged": False, "merge_commit_sha": "e" * 40, "head": {"sha": SHA}}, "closed", None),
])
def test_a_finished_pr_needs_no_read_of_its_ci(pr, state, merge_sha):
    got = provider(pr=pr, on_runs=lambda r: httpx.Response(403, json={"message": "no"})).pr_status(PR)
    assert (got.state, got.merge_sha, dict(got.checks), got.head_sha) == (state, merge_sha, {}, SHA)


def test_ci_run_lookup_identifies_the_workflow_event_and_head():
    seen = []
    provider(runs={}, seen=seen).pr_status(PR)
    request, = [r for r in seen if "/actions/" in r.url.path]
    assert request.url.path == "/repos/o/r/actions/workflows/ci.yml/runs"
    assert dict(request.url.params) == {"head_sha": SHA, "event": "pull_request", "per_page": "100", "page": "1"}


@pytest.mark.parametrize("fields", [
    {"event": "push"},
    {"head_branch": "cmapi/CRC/r2"},                                    # another branch at the same commit
    {"head_branch": None},
    {"head_repository": {"full_name": "fork/r"}},                       # a fork's PR on the same commit and branch name
    {"head_repository": None},                                          # the fork was deleted
    {"head_repository": {"full_name": "fork/r"}, "pull_requests": [{"number": PR.number}]},
], ids=["push", "another-branch", "no-branch", "fork", "no-repository", "fork-listing-this-pr"])
def test_a_run_that_is_not_this_pull_requests_is_not_inspected(fields):
    def jobs(request):
        pytest.fail("requested the jobs of a run that is not this PR's")

    got = checks(on_runs=lambda request: httpx.Response(200, json={"total_count": 1, "workflow_runs": [run_of(**fields)]}),
                 on_jobs=jobs)
    assert got == {}


@pytest.mark.parametrize("pull_requests", [[], None, [{"number": 8}]], ids=["empty", "null", "another-number"])
def test_this_prs_run_is_credited_whatever_pull_requests_holds(pull_requests):
    """pull_requests lists open PRs that match by head_sha or head_branch, "not necessarily" the one that triggered the run
    (github/rest-api-description, fetched 2026-12-01), and it was [] on every pull_request run measured on
    cmapi-cluster-configs that day. The run's repository, branch, commit, event and workflow identify it."""
    got = checks(on_runs=lambda request: httpx.Response(200, json={
        "total_count": 1, "workflow_runs": [run_of(pull_requests=pull_requests)]}))
    assert got == {CONTEXT_KUBECONFORM: "success", CONTEXT_KYVERNO: "success"}


def test_the_repository_name_is_compared_without_case():
    got = checks(on_runs=lambda request: httpx.Response(200, json={
        "total_count": 1, "workflow_runs": [run_of(head_repository={"full_name": "O/R"})]}))
    assert got == {CONTEXT_KUBECONFORM: "success", CONTEXT_KYVERNO: "success"}


@pytest.mark.parametrize("observed", ["d" * 40, None])
def test_ci_lookup_requires_the_open_pr_to_report_the_approved_head(observed):
    def runs(request):
        pytest.fail("requested CI without a matching approved head")

    state = provider(pr={"state": "open", "head": {"sha": observed}}, on_runs=runs).pr_status(PR)
    assert state.head_sha == observed
    assert state.checks == {}


def test_a_rerun_during_job_pagination_discards_the_read():
    seen_pages = []

    def handle(request):
        path = request.url.path
        if path.endswith("/pulls/7"):
            return httpx.Response(200, json={"state": "open", "head": {"sha": SHA}})
        if path.endswith("/runs"):
            return paged(request, "workflow_runs", [run_of()])
        if path.endswith("/1/jobs"):
            seen_pages.append(int(request.url.params["page"]))
            return paged(request, "jobs", [job(f"lint-{i}") for i in range(101)])
        assert path == RUNS + "/1"
        return httpx.Response(200, json={"id": 1, "run_attempt": 2})

    git = GitHubProvider(API, "o/r", "token")
    git._client = httpx.Client(base_url=API, transport=httpx.MockTransport(handle))
    assert git.pr_status(PR).checks == {}
    assert seen_pages == [1, 2]


def test_a_list_answer_without_its_key_reads_as_empty():
    assert checks(on_runs=lambda request: httpx.Response(200, json={"total_count": 0})) == {}


def test_the_ci_workflow_file_is_ci_yml_unless_configured():
    from cmapi.core.git import make_provider

    assert GitHubProvider(API, "o/r", "token").ci_workflow == "ci.yml"
    assert make_provider("github", API, "o/r", "token").ci_workflow == "ci.yml"
    assert make_provider("github", API, "o/r", "token", ci_workflow="validate.yaml").ci_workflow == "validate.yaml"
    seen = []

    def handle(request):
        seen.append(request.url.path)
        if request.url.path == "/repos/o/r/pulls/7":
            return httpx.Response(200, json={"state": "open", "merged": False, "head": {"sha": SHA, "ref": PR.branch}})
        if request.url.path == "/repos/o/r/actions/workflows/validate.yaml/runs":
            return httpx.Response(200, json={"total_count": 1, "workflow_runs": [run_of(5)]})
        if request.url.path == RUNS + "/5/jobs":
            return httpx.Response(200, json={"total_count": 1, "jobs": [job(CONTEXT_KYVERNO)]})
        return httpx.Response(404, json={"message": "Not Found"})

    git = GitHubProvider(API, "o/r", "token", ci_workflow="validate.yaml")
    git._client = httpx.Client(base_url=API, transport=httpx.MockTransport(handle))
    assert dict(git.pr_status(PR).checks) == {CONTEXT_KYVERNO: "success"}
    assert "/repos/o/r/actions/workflows/validate.yaml/runs" in seen and RUN_LOOKUP not in seen


@pytest.mark.parametrize("value,ok", [("ci.yml", True), ("validate.yaml", True), (None, True),
                                      (".github/workflows/ci.yml", False), ("ci", False), ("../ci.yml", False),
                                      ("ci.yml?event=push", False), ("", False), (7, False), (True, False)])
def test_the_configured_ci_workflow_is_a_file_name(value, ok):
    """GET .../actions/workflows/{workflow_id}/runs takes "the workflow file name" (REST docs, fetched 2026-12-01): one path
    segment. A path, or text that would change the URL, stops the start."""
    from cmapi.core.config import _git_problems

    problems = _git_problems({} if value is None else {"ciWorkflow": value})
    assert (problems == []) is ok, problems
    assert ok or "git.ciWorkflow" in problems[0]
