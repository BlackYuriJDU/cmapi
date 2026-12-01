# PR #769 review: #60, host CI is read from the config repository's Actions

The owner's decisions, 2026-12-01:
- On #60: "GitHub Actions runs the checks".
- On #227: "Stay free, accept the risk". There is no branch protection on cmapi-cluster-configs, so this PR is `Part of #60`. #60 and #764 stay open as accepted lab risks.

Who did what:
- Implementer: Opus 5.5 at high.
- Reviewer 1: Codex (gpt-6.2-astra, xhigh). Its [report](reviewer-1-codex.md) has 2 High findings, 1 Medium and 1 Low.
- Reviewer 2: Fable. Its [report](reviewer-2-fable.md) covers two rounds and is the applied [final.diff](final.diff).
- Coordinator: Opus 5.5. It read final.diff line by line and applied it.

| Finding | Ruling |
|---|---|
| C1, High: a job of that name in any workflow or event counted | Accepted, amended. The workflow file is `instance.git.ciWorkflow` (default `ci.yml`, a file name only), with `event=pull_request`. A run is this PR's run when its `head_sha`, `head_branch` and `head_repository.full_name` match. In round 2, `pull_requests` was dropped (see below) |
| C2, High: CI was read for a different head than the approved one | Accepted. A REST head other than the approved one fails the request, with a `head_moved` event |
| C3, Medium: job pages could span two attempts | Accepted, amended. Codex's change to `_pages` was reverted |
| C4, Low: the fake ignored pagination | Accepted |
| R2-1 to R2-5 | Accepted: `pull_requests: null` raised a TypeError; the workflow name was hard-coded; a 200 answer with no key raised a KeyError; a head mismatch had no `head_moved` event; the docs |

**Why the run is not matched on `pull_requests`.** The coordinator measured it on 2026-12-01: all five recent `pull_request` runs of cmapi-cluster-configs' `ci.yml` had `pull_requests: []`, even though the PRs were merged. The schema says the list holds only open PRs and is "not necessarily" the PR that triggered the run, and no open PR existed to prove it gets filled. Requiring it could have left every request waiting until `syncTimeout`. The same runs carry `head_branch` equal to the PR's branch and `head_repository.full_name` equal to `ephico2real2/cmapi-cluster-configs`; for example, PR #30 at head `0093fbf7` and its run.

**Tests** (on the Mac, PostgreSQL 16):
- After, on the tree tested by reviewer 2, which is byte-identical to this commit: `test_github_actions_ci.py` 67 passed, `test_delivery_states_review.py` 10 passed, `test_git_layer.py` 89 passed, `test_review_288_f5.py` 11 passed. The coordinator re-ran `test_github_actions_ci.py`: 67 passed.
- Before, on the PR head's production code: 19 and 1 failed.
- Nothing has run against GitHub with the bot token, or on CRC.

**Before the deploy:** the `cmapi-git-bot` token needs **Actions: Read** (owner action). Without it, `pr_checks` gets a 403.

Filed from this review: #775 (Low, Backlog).

**After the merge attempt.** CI's `reference-code` job failed on `7f716f69`: `tests/core/test_config_repo_ci.py` imported `cmapi.core.git.github`, which needs structlog, and that job's environment does not install it. The coordinator changed the test to read `CI_WORKFLOW` from `github.py`'s source, the pattern the same file already uses for `pr_checks.py`. With the reference venv, which also lacks structlog: 5 passed, 18 skipped (those need the Kyverno CLI).
