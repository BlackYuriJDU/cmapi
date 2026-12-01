# PR #772 review: #264, clusters.yaml refuses keys that do nothing

Who did what:
- Implementer: Opus 5.5 at high.
- Reviewer 1: Codex (gpt-6.2-astra, xhigh). Its [report](reviewer-1-codex.md) has 2 High findings, 4 Medium and 1 Low.
- Reviewer 2: Fable. [report](reviewer-2-fable.md); the applied [final.diff](final.diff) was made against the pristine head `05148043`.
- Coordinator: Opus 5.5. It read the production hunks line by line, checked that no shipped config writes an empty `writes:` (now refused), and confirmed the applied tree is byte-identical to reviewer 2's tested `verify/`.

| Codex finding | Ruling |
|---|---|
| High: `writes: "false"` loads as writable (predates the PR) | Accepted: `writes` must be a boolean |
| High: a key written twice keeps its last value, so a cluster named twice loses `writes: false` | Accepted; reviewer 2 replaced the fix: a 14-line walk over `yaml.compose` nodes (public API). Merge keys still override |
| Medium: the `examples/local` file broke `test_git_trust.py` | Accepted, amended: both served environments, and the float comparison kept |
| Medium: collect every problem of an entry | Rejected: the start is refused either way. A `clusterTokens` problem is now listed with the others |
| Medium: field types | Accepted, simplified |
| Medium: `{}`, `null` and malformed YAML | First half rejected: an empty file means no cluster, and no write. Malformed YAML is accepted as a ConfigError with its line |
| Low: docs | docs/18 and docs/20 accepted. The docs/02 rewrite was rejected; the design is kept, with "built / not built" notes |

Tests, one file at a time on the Mac:

| File | Head | Head + final.diff |
|---|---|---|
| `test_clusters_review_772.py` | 28 failed, 10 passed | 38 passed (coordinator re-ran it: 38 passed) |
| `test_git_trust.py` | 1 failed, 4 passed | 5 passed |

Also passing with final.diff: `test_clusters_keys_264` 26, `test_ob3_capacity_302` 11, `test_environment_not_served_417` 5, `test_usage_review_707` 28, `test_crc_environment` 6, `test_token_renew_398` 89. Nothing ran on CRC or kind.

Follow-ups filed from this review: the other config files read duplicate keys silently (Medium, security), and two Lows.
