# Private validation protocol

Freeze point is before examining predictions or collecting timed reviews. The base is [7112f22](https://github.com/mlemes/knitpick/tree/7112f22cbb566dcd1e06b72c8f9651e9327236c9). Preserve the original [8/10 timing sample](verification.md#cold-start-sample) separately. Run both studies regardless of the other result. Neither study authorizes a release.

## One more chance to finish a live review

Does a shared 16-second server deadline get more first-click verdicts within 30 seconds than the existing 10 seconds? Keep v1 registered on the private Sprite and the existing index and connector policy unchanged. Use the same v2 files and dependency environment for both arms. Change only the process-local `gateway.QUERY_BUDGET` before starting the server in a separate loopback worker with its own SQLite database. Use no external endpoint for that worker. Stop and remove the worker afterward.

The 20-second browser timer, four slots, one POST, two logical queries and at most one retry per query stay fixed. A query’s first attempt gets up to 4 seconds, the retry up to 9, with a 250 ms pause. The request reserves 250 ms to save. The 16-second arm does not grant a full 16 seconds to a single lookup.

Run the following ten matched pairs in order. Use red reindeer, desktop defaults, reduced motion for phones and fresh browser contexts. Stop the whole Sprite cold before each observation. Delay the indicated minimum time after stop before reopening a private tunnel. The longer pauses test the effect of inactivity without assuming the upstream provider has gone cold.

| Pair | Chrome viewport | First budget | Second budget | Idle seconds per arm |
|---|---|---:|---:|---:|
| 1 | 1440 × 850 | 10 | 16 | 5 |
| 2 | 320 × 568 | 16 | 10 | 5 |
| 3 | 1440 × 850 | 16 | 10 | 90 |
| 4 | 375 × 667 | 10 | 16 | 5 |
| 5 | 1440 × 850 | 16 | 10 | 5 |
| 6 | 390 × 844 | 10 | 16 | 90 |
| 7 | 1440 × 850 | 10 | 16 | 5 |
| 8 | 320 × 568 | 16 | 10 | 5 |
| 9 | 1440 × 850 | 10 | 16 | 5 |
| 10 | 375 × 667 | 16 | 10 | 5 |

Start the clock at first navigation. Record all pre-listener connection retries. Never retry a POST for a score. Require one live review, a visible correct block, two sets of eight distinct IDs, exactly one lost protected case and a single durable revision within 30 seconds. Record client timing, gateway attempts, failure stage and any change after a failure. Verify the same session after completion and a fresh session for isolation. Keep all failures. If the harness prevents measurement, report it separately. No substitution of a recorded or offline result.

Report first-click passes, failed navigations, paired wins and losses, latency for successes and startup overhead. Compare discordant pairs with an exact two-sided sign test. At this size treat differences as descriptive. Only consider 16 if at least 9 of 10 pass, it beats 10 on first-click passes and there is no safety regression. Prefer 10 in a qualifying tie. Hold if neither qualifies, isolation fails or a failed request saves a result. The private tunnel cannot establish anonymous HTTPS behavior. No inference about the upstream cause from timeouts alone.

## Would a change to my digit reader break cases that already work?

Use [Alpaydin and Kaynak, Optical Recognition of Handwritten Digits, UCI, 1998](https://doi.org/10.24432/C50P49), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Keep the authors’ writer split. Each 8 × 8 image contains 64 counts from 0 to 16. Train on the 3,823 rows in `optdigits.tra`. Hold the 1,797 rows of `optdigits.tes` apart. No external model, training service or upload.

Freeze the unmodified file SHA-256 values.

- `optdigits.tra` — `e1b683cc211604fe8fd8c4417e6a69f31380e0c61d4af22e93cc21e9257ffedd`
- `optdigits.tes` — `6ebb3d2fee246a4e99363262ddf8a00a3c41bee6014c373ed9d9216ba7f651b8`

Reject malformed rows and duplicates, including cross-split pixel overlap. Compare 1-nearest-neighbor against a five-neighbor vote on the same training set using squared Euclidean distance on raw counts. Resolve equal distances by earlier training row and equal vote counts by smaller digit. No parameter or example selection from outcomes.

Use the original one-based test row for the case ID. Pair consecutive rows within each true digit, in source order. The last row in an odd class stays in the full evaluation but cannot form a pair. This gives 896 pairs of distinct real images. The grouping satisfies the existing CLI contract. It makes no claim that two different people wrote equivalent images.

Report both full and paired accuracies, changes in both directions, persistent mistakes, affected digits and every omitted row. Independently check predictions and compare the CLI’s lost IDs with the cases the first classifier got right and the second got wrong. Count false positives among actual non-regressions, missed regressions and the unchanged-model control. Separately check rollback to the original prediction file. Report the fate of each original regression and any losses if switching back from the challenger. CLI agreement checks the release rule against supplied labels. It cannot adjudicate a questionable label or prove that every flagged change merits blocking a real release.
