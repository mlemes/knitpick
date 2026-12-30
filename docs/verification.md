# How to check Knitpick

**V2 passed its [private release check](release-check.md).** All ten first clicks worked with sequential reads. We still need a signed-out HTTPS test and a study with first-time viewers. This is a small sample. The earlier [sequential test](retries.md) passed 8/10 and the [parallel test](hedges.md) passed 9/10. The [matched test](timing.md) reached 6/10 with ten seconds and 7/10 with sixteen seconds. The [December 29 sample](#cold-start-sample) reached 8/10. The [independent digit study](digit-check.md) checks the local comparison command.

## Reproduce locally

Use a fresh checkout, uv and Python 3.12. I used a separate Playwright install with Chrome for browser checks. The first sync needs the packages in the lock file or network access. The app and tests need no credentials.

```sh
uv sync --frozen --python 3.12
uv run --frozen ruff check knitpick tests tools
uv run --frozen ruff format --check knitpick tests tools
uv run --frozen mypy knitpick tools
node --check knitpick/static/app.js
node --check knitpick/static/cuff.js
node --check knitpick/static/assets/knit.js
uv run --frozen python -m unittest discover -s tests -v
uv run --frozen python -m knitpick.verify docs/review.json
uv run --frozen python -m knitpick.verify docs/recovery.json
uv run --frozen python -m knitpick.audit > audit-replay.json
cmp docs/audit.json audit-replay.json
uv run --frozen python -m tools.ranking_study > ranking-replay.json
cmp docs/ranking-results.json ranking-replay.json
```

The two verification commands should confirm **block** and **promote**. Replay checks the internal evidence. Only a fresh live request tests the connector.

Start `uv run --frozen python -m knitpick.server --offline --port 8722` and run `uv run --frozen --with playwright python tools/browser_smoke.py` in a second terminal with Chrome installed. Use the [README commands](../README.md#use-it-on-the-next-release) for the local comparisons.

## Local results

- All 93 tests passed on a fresh checkout, including eight [parallel read tests](../tests/test_hedging.py), two [save and deadline tests](../tests/test_hedged_api.py), six [digit checks](../tests/test_digit_check.py), nine [retry checks](../tests/test_retries.py) and 11 [limit and failure tests](../tests/test_v2_limits.py). Tests that set their own shorter deadlines still use those overrides. The suite covers invalid and duplicate fields, stale updates, concurrent saves, cookies, legacy receipts, expiry, full storage, invalid matches, a stalled worker, second-query failure, the shared deadline, bad exports and altered receipts. A focused rate-limit test fixes the subprocess clock and skips writes because real disk contention can exceed its one-minute window. Other HTTP and storage tests use real SQLite.
- Chrome passed at 1440 × 850, 320 × 568, 375 × 667 and 390 × 844. The three smaller viewports use reduced motion. The 320-wide view left 49 pixels under the first button. The tests include a lost response after a real offline commit. Recovery showed revision 1 without creating revision 2. Clearing the cookie reopened an empty suite.
- The blocked export lost `sample-0-1` and gained `sample-1-1`. The shape-only export gained the latter without losing any case. The independent six-case ticket example flagged `bill-invoice` and exited 1. Correcting the training labels recovered it and exited 0.
- The [audit](audit.json) and [offline ranking study](ranking-results.json) reproduced byte for byte. The ranking [protocol](ranking-protocol.md) was frozen before scoring. Its original SHA-256 was `d4e83cbeaacb2846be46f480d46e87ea67d4c5fdf1d81c5d06f73b281b86cb38`. Append one blank line at EOF to reproduce that hash. The original pool yielded 40/40 regressions per motif. In the expanded data 10 of 16 reindeer blocks and 16 of 16 tree blocks qualified. There were 779 regressions among 806 eligible probes. Nearest lost to filtered random on reindeer by 1.29 percentage points and won on trees by 2.93. Its overall gain of 1.31 points missed the 10-point threshold. Against farthest and diverse selection the gains were both 6.25 points. The expansion stopped offline.

## Reading the cuff

The [browser checks](../tools/browser_smoke.py) exercise both starting motifs before and after **Try shape only** at all four sizes. The summary names the failed example and its wrong label. After promotion, repeating the red reindeer breaks a red tree, and repeating the green tree breaks a green reindeer. The cuff counts broken saved predictions across both pairs. The model and verdict are unchanged.

## Private live checks

The Fly Sprite ran Python 3.14.8 with the locked environment, its own v2 SQLite file and the existing native Pinecone connector. The connector allows only the query path. No expansion data was imported. Both color repairs used eight distinct IDs each. See the [live evidence panel](proof.png), [download](review.json), [shape-only result](promote.png) and [recovery download](recovery.json).

With the private tunnel ready, fresh Chrome contexts at the four sizes above showed a live block in 3.79, 2.17, 2.43 and 2.49 seconds from navigation respectively. Those four runs all replayed. After a forced cold stop the same cookie recovered the identical decision. A new context had none. The next shape-only fit reached 96/96 with zero fresh searches. A subsequent live repair scored 72/96 and was blocked. The server kept the stronger model. I checked a consistent v1 database backup by restoring it into memory and comparing the contents. I switched back to the original service and verified both repairs and receipt isolation.

### Cold-start sample

For each trial I stopped the Sprite with `fly sprites stop --cold`, started a private tunnel and navigated in a fresh Chrome context. Timing starts at the first navigation. The harness retried initial tunnel connections until the page loaded, then clicked once. Each page needed three or four navigation attempts while the listener woke. The two failed POSTs were left as failures. Phone sizes are emulations. The tunnel and the public URL take different routes.

| Trial | Width | Page ready, seconds | First verdict, seconds |
|---|---:|---:|---:|
| 1 | 1440 | 7.45 | HTTP 503 |
| 2 | 320 | 7.61 | HTTP 503 |
| 3 | 1440 | 8.11 | 9.65 |
| 4 | 375 | 7.15 | 8.10 |
| 5 | 390 | 6.05 | 7.05 |
| 6 | 1440 | 7.85 | 9.46 |
| 7 | 320 | 6.56 | 7.15 |
| 8 | 1440 | 6.51 | 8.13 |
| 9 | 375 | 6.23 | 7.02 |
| 10 | 390 | 6.70 | 7.48 |

Discovery succeeded on both failures. The gateway timed out waiting for headers on both attempts within the same 10-second review budget. These logs cannot identify the upstream cause. A separate failed private request preserved revision 0. A manual retry after five seconds reached a live decision 15.38 seconds after the first request began. The v1 service also experienced this symptom. After a cosmetic error-badge correction, all four warm runs passed again in 2.23–3.48 seconds. The original service is back on the private URL while this candidate awaits review.

## Film and remaining checks

The [74.5-second demo](knitpick.mp4) records a successful live run through the private Fly tunnel. From about 41 to 61 seconds it displays formatted stdout and exit codes from local commands run on the actual downloads and synthetic tickets. Those commands and the shape-only fit do no fresh retrieval. The film returns to the same saved suite for the final challenge. It uses the original Christmas instrumental made with Sound and [English captions](knitpick.srt). FFmpeg decoded the file and Chrome played the local file to the end. The recording predates the wording change that names the wrong prediction and explains the cuff count.

The [release checklist](submission.md) covers the public link, independent viewers, partner checks and posting approvals. No public availability or prize outcome is implied.
