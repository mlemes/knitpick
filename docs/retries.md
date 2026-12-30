# Two live searches stalled. Neither recovered.

**Eight of ten cold starts passed.** I needed nine. I left v1 running on the private Sprite and kept the three-attempt change on the experiment branch.

[Fixed schedule and scoring rule](retry-protocol.md) · [All ten visits and their search results](retry-results.json) · [Tested code](https://github.com/mlemes/knitpick/tree/d1baa01a4ceca35f44c10eda10e0968dec9cc29d)

## What happened on the first click

Each successful review needed two Pinecone searches. All 16 finished on their first attempt in 31–234 ms each. On visits 7 and 9 the first search timed out three times. The app returned 503 and never started the second search. Across 18 searches, the four extra attempts recovered zero reviews.

| Visit | Chrome width | Minimum idle | Time from navigation | Visible result |
|---:|---:|---:|---:|---|
| 1 | 1440 px | 5 s | 11.091 s | Block |
| 2 | 320 px | 5 s | 8.739 s | Block |
| 3 | 1440 px | 90 s | 11.074 s | Block |
| 4 | 375 px | 5 s | 8.942 s | Block |
| 5 | 1440 px | 5 s | 10.646 s | Block |
| 6 | 390 px | 90 s | 7.514 s | Block |
| 7 | 1440 px | 5 s | 18.761 s | Error |
| 8 | 320 px | 5 s | 7.365 s | Block |
| 9 | 1440 px | 5 s | 16.909 s | Error |
| 10 | 375 px | 5 s | 9.274 s | Block |

I used fresh Chrome sessions through a private Fly CLI tunnel on December 30, 2026. Each visit needed three navigation retries as the page came up. I counted that time and submitted one review per visit. The median successful verdict took **9.108 seconds** from first navigation and **0.605 seconds** from click. Phone widths used mobile emulation. The results don't measure signed-out public access.

The older ten-second policy [passed 6/10](timing.md) in a different session. Conditions could have changed. No successful visit in this run needed a retry, so the difference doesn't show that retries helped. With two failures we also can't say how often a third attempt would work in general.

## What timed out

The [gateway client](../knitpick/gateway.py) opened a fresh connection for each read attempt and waited 100–250 ms between attempts. Discovery took 80 and 81 ms in the two failed visits. All six timeouts occurred while reading response headers. Server time to failure was 9.318 and 9.356 seconds within the same ten-second deadline. These events show where the client stopped waiting. Fly's forwarding times and Pinecone's response times for those requests remain unknown.

## What the Sprite saved

Each live block used two disjoint sets of eight IDs, lost one protected prediction and saved revision one. All eight decisions replayed as blocks and matched the final SQLite records. Both failed visits stayed at revision zero without receipts on the delayed check. A fresh browser saw an empty suite every time. Database integrity passed. No duplicate or late decision appeared.

I verified the 24 temporary files, removed the loopback worker, files and test database, and rechecked all 18 v1 application files against the fallback. Only the authenticated v1 service remained.

## Controlled recovery, offline

I used a local HTTP server to withhold headers past the three-second limit. After two stalls the third connection succeeded, the next search completed and the handler saved one decision in 7.365 seconds. Three stalls returned 503 in 9.284 seconds and saved nothing. Both states stayed unchanged after three more seconds. This used synthetic matches and local SQLite. It contributes zero visits to the live score.

The [nine new tests](../tests/test_retries.py) cover retry limits, transient and permanent HTTP errors, timeouts, deadline clipping and the unchanged v1 and administrative paths. The [full checks](verification.md#local-results) passed on a fresh checkout.
