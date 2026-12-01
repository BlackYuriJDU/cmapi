# PR #788 review: #781, one reader for every config file; a key written twice stops the start

Who did what:
- Implementer: Opus 5.5 at high.
- Reviewer 1: Codex (gpt-6.2-astra, xhigh). Its [report](reviewer-1-codex.md) has 6 findings.
- Reviewer 2: Fable. [report](reviewer-2-fable.md); the applied [final.diff](final.diff) is reviewer 2's final.diff plus its optional non-UTF-8 diff.
- Coordinator: Opus 5.5. It read the production hunks line by line and confirmed the applied tree is byte-identical to reviewer 2's tested `r2-low/`.

The guarantees kept:
- (a) A key written twice never silently changes what loads.
- (b) A config error never prints file text, which could hold a secret value, into a log.
- (c) A malformed file is a ConfigError naming the file and the line.

| # | Codex finding | Ruling |
|---|---|---|
| 1 | Chained exceptions print the file's text | Accepted, simplified to `from None` (b). Measured: both entry points printed the line before the fix and do not after |
| 2 | A tagged mapping key or a `!!pairs` key escapes the check | Rejected as over-build. No cmapi file has such keys; (a) holds for scalar keys |
| 3 | A plain `=` key is refused | Rejected. It is still a refusal with the file and line |
| 4 | An alias key reports the anchor's line | Rejected (Low) |
| 5 | Three inputs left as an error that is not a ConfigError | Accepted, simplified (c). One of them was a regression from #772 |
| 6 | `examples/local` read with `safe_load` | Accepted as written |

Reviewer 2's own findings:
- M1 (Medium, security): an unquoted value starting with `*` or `!` (for example `password: *hunter2`) was printed inside the ConfigError's message. Those PyYAML messages are now cut before the name (b).
- M2 (Low, taken): a file that is not UTF-8 raised a UnicodeDecodeError naming no file. It is now a ConfigError with the file and the line.

Tests: the new core file `test_configfile_review_781.py` failed 13 of 13 on the head and passes 14 with both diffs (the coordinator re-ran it). 84 duplicate-key cases and 13 more loader files passed. A fuzz of 150,000 generated YAML texts gave 0 errors that were not a ConfigError and 0 tracebacks holding a marker value; on the head the counts were 3,868 and 7,272. Nothing ran on kind or CRC.
