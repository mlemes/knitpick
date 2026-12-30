# Nine visits passed. Did a backup help?

**No backup won a live search.** On December 30, nine of ten cold visits showed the right verdict on the first click. All nine took the original connection for both searches. The only time Knitpick tried the backups, all three calls timed out.

[Fixed protocol](hedge-protocol.md) · [All visits and request timings](hedge-results.json) · [Tested revision](https://github.com/mlemes/knitpick/tree/53597f3765e6592c6bf1c8987a31ccc520e4b680)

## What visitors saw

I cold-stopped the private Sprite before each visit. I opened the red reindeer in five desktop and five phone-sized Chrome sessions through the Fly CLI tunnel. The clock started with the first navigation and included three startup retries on each visit. Each browser sent one review request.

The button was ready after a median of 8.46 seconds across all ten visits. On the nine passes, **DO NOT SHIP** appeared a median of 9.27 seconds from navigation and 0.67 seconds from the click. Even the slowest pass took 11.40 seconds from navigation, well inside the 30-second target. Public HTTPS access still needs a separate test.

## Where the calls went

Knitpick searches Pinecone for two sets of training examples, one after the other. The [gateway](../knitpick/gateway.py) can open two extra connections for each search. It accepts the first response with eight distinct, eligible examples. The private worker used `--hedge` for this test.

| Start after discovery | Calls started | Calls finished | Valid wins | Header timeouts |
|---|---:|---:|---:|---:|
| Immediately | 19 | 19 | 18 | 1 |
| 500 ms | 1 | 1 | 0 | 1 |
| 1,500 ms | 1 | 1 | 0 | 1 |

The 18 successful reads took 31–339 ms each. Visit 3 stalled on its first search after a 90-second idle period. Discovery took 74 ms. All three calls then waited about three seconds each for response headers. Knitpick returned HTTP 503 after 4.585 seconds of server time. The browser showed the error 13.624 seconds after navigation. The second search never started. Visit 6, the other long idle, passed.

Each successful review found one lost protected prediction, used two disjoint sets of eight live IDs and saved one revision. I matched all nine receipts against SQLite and replayed them offline. The failed review stayed at revision zero. Delayed checks found no late writes, duplicate decisions or cross-session leaks.

## Can a backup win under controlled conditions?

For this **offline** check, a local HTTP server returned synthetic matches and held back response headers for 3.5 seconds on selected calls. Times cover the whole review handler. I checked saved state again after the slow calls finished.

| Initial calls stalled | First search winner | Handler time | Decisions saved |
|---:|---|---:|---:|
| 0 | Original | 0.304 s | 1 |
| 1 | First backup | 0.722 s | 1 |
| 2 | Second backup | 1.835 s | 1 |
| 3 | None, HTTP 503 | 4.504 s | 0 |

The [scheduler tests](../tests/test_hedging.py) and [review tests](../tests/test_hedged_api.py) check how the race handles invalid results, late replies and the save boundary.

## Decision

Keep this option off by default. The [sequential test](retries.md) passed 8/10 in a different time window. The extra pass here meets our private target, but the two samples cannot tell us whether the change improved reliability.

The last backup starts at 1.5 seconds and can wait three more. That lets Knitpick report a persistent stall sooner than the roughly 9.3 seconds we saw with sequential retries. It also gives a slow service less time to recover and can spend extra reads. The client logs cannot tell us where the three calls stalled upstream.

I removed the temporary worker and its database after verification. At the end of that test, v1 still served the private endpoint.
