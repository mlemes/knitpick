# A longer deadline still missed three first clicks

**Keep the ten-second deadline and hold v2.** I wanted nine out of ten cold starts to show a correct decision within 30 seconds. Ten seconds passed six times. Sixteen seconds passed seven. The longer setting gave a failed search about 3.6 more seconds to finish. Every retry still timed out.

[Protocol and run order](validation-protocol.md) · [All 20 browser and gateway records](timing-results.json) · [Earlier sample](verification.md#cold-start-sample)

## What a visitor would have seen in this test

| Across ten cold starts per setting | 10 s | 16 s |
|---|---:|---:|
| Correct block on the first click within 30 s | 6 | 7 |
| Failed reviews (HTTP 503) | 4 | 3 |
| Median time until the button was ready | 7.27 s | 7.72 s |
| Median time to a visible block on success | 8.01 s | 8.84 s |
| Slowest successful block | 11.52 s | 9.88 s |
| Median time until an error appeared on failure | 18.09 s | 20.43 s |
| Failed navigation attempts before page load | 28 | 29 |
| Logical searches / attempts / retries | 16 / 20 / 4 | 17 / 20 / 3 |
| Late saves observed after a failure | 0 | 0 |

The clock started at first navigation through a private Fly CLI tunnel. **Every trial needed two to four navigation retries** while the page came up. The harness waited 500 ms between failed attempts and kept the clock running. All 20 pages eventually loaded. Each sent exactly one review POST. The timings include that startup cost. This cannot tell us whether an anonymous visitor would reach the public page on the first try.

Both settings passed in three matched pairs. Only ten seconds passed in three pairs and only sixteen passed in four. At least one setting passed in every pair. The exact two-sided sign test on the seven split pairs gives *p* = 1.00. One extra pass gives little reason to change the deadline. These ten pairs on one Sprite cannot establish that the settings are equivalent.

I noticed a pattern after looking at the data. The first run in a pair passed 4/10 times and the second 9/10. The first five pairs all failed first and passed second. Later runs broke that pattern. The order of deadlines was balanced, but nearby trials may share conditions. Treat this as a lead for investigation. Keep the earlier 8/10 run separate.

## Where the failed reviews stopped

The [gateway client](../knitpick/gateway.py) completed discovery on all 33 searches. For each failed review the first search then stalled while waiting for HTTP response headers, once on the initial attempt and once on retry. The app never reached the second search. Every successful review completed both searches on their first attempt. These counts come from the app. It cannot tell which requests reached Pinecone or where the delay began.

The [server](../knitpick/server.py) reserves up to 250 ms to save. Each search gets at most four seconds on the first try, a 250 ms pause and at most nine seconds on retry. The shorter deadline cut retries off at 5.35–5.41 seconds. The longer one let them run for about nine seconds. Median server time to failure went from 9.76 to 13.35 seconds. Increasing the shared budget again would leave that single-search limit in place.

**Next check.** Compare the gateway’s arrival, forwarding and response timestamps for a failed search and a successful one. The app logs alone cannot assign the delay to Fly or Pinecone. I kept v1 on the private endpoint during this experiment. The [later release check](release-check.md) covers the next build.

## How I checked the result

- On December 29–30, 2026 (Brasília), I used the same [v2 revision](https://github.com/mlemes/knitpick/tree/7112f22cbb566dcd1e06b72c8f9651e9327236c9), environment, Sprite and native Pinecone connector. I verified the deployed files against their checksums. Before each cold stop, a temporary loopback worker set `gateway.QUERY_BUDGET` to the scheduled value before loading `knitpick.server`. It used a separate SQLite file. The v1 service configuration, browser deadline and retry policy stayed fixed.
- I followed the [frozen schedule](validation-protocol.md) with the red reindeer and fresh Chrome contexts, five desktop and five emulated phone visits per setting. A pass required a visible **DO NOT SHIP**, two disjoint sets of eight retrieved IDs, one lost protected case and one saved revision.
- All 13 saved decisions matched the receipts from the browser. Each replayed locally as a block. All seven failures left revision zero and no receipt, including a second read at least three seconds later. An unrelated browser saw an empty suite each time. The final SQLite integrity check passed and the database held exactly those 13 decisions.
- I removed the worker and its test database. The original v1 files matched the fallback revision. Its private preview responded and a signed-out request to the Sprite URL redirected to authentication.
- The [offline tests](verification.md#local-results) cover stalled workers, contention and recovery after a lost response. These live runs were sequential. They give no estimate of how many simultaneous visitors the Sprite could serve.

The protocol file’s SHA-256 at freeze was `e31062d56be9ff3938fbd06889363a212ae73ae2bc5d73d1a4273fbb3177432b`. The JSON uses seconds from first navigation for `page`, `ready`, `response`, `visible` and `alert`. The separate `click_to_verdict` starts at the click. Gateway durations are in milliseconds. Each successful trial’s `decision` includes the two lists of retrieved IDs, the held-out scores and the number of protected losses from the saved receipt. A failed trial has `decision: null`.
