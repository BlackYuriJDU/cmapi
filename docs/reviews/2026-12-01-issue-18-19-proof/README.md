# PR #784 review: the story-proof tests for #18 (audit of decisions, and only approved requests get bot PRs)

The PR adds tests only. The implementer was Opus 5.5 at high, and reviewer 1 was Codex (gpt-6.2-astra, xhigh): [report](reviewer-1-codex.md). There was one reviewer: the PR changes no production code.

Codex's three Medium findings strengthen the tests, and all three are accepted:
- A refusal must leave the requests, events, approvals, audit and jobs tables unchanged.
- An approval that leaves a request pending (the first of two) is audited.
- A rejected request's push job must push nothing before the hand push.

Codex's sandbox could not reach PostgreSQL. It showed each new assertion catching its fault with isolated doubles. The coordinator ran the patched file on the Mac against PostgreSQL 16: 3 passed in 16.8 s.

The gaps found by this work are filed as #779 (reject skips the group check, security), #780 (a rejection writes no approvals row) and #783 (the webhook receivers are not built, which #19's duplicate-delivery criterion needs).
