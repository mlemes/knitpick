# Three attempts in a ten-second review

Can a fresh connection rescue the first live search after two failed attempts? I will keep the v2 server deadline at ten seconds and the browser deadline at twenty. The [previous run](timing.md) completed six of ten reviews with a four-second first attempt and one retry. That run provides context only. Conditions may have changed since then.

## What changes

Only the two read-only searches in a v2 review get up to three attempts each. Each attempt has at most three seconds. After a retryable failure, draw a new delay between 100 and 250 ms. Stop without another attempt if time is up or the delay would consume the remaining budget. Each attempt opens a fresh connection.

Both searches share one deadline, including discovery, retry delays and reads. The server reserves up to 250 ms for saving. Never repeat the browser POST or an administrative write. Keep the v1 endpoint, index, policy and data as they are. Use a temporary v2 process on loopback with separate SQLite storage.

## How I will score it

Repeat the ten-second arm of the [original schedule](validation-protocol.md), once per pair in order. Use red reindeer, five desktop and five phone-sized Chrome visits, reduced motion for phones, and a fresh session each time. Stop the Sprite cold for each observation. Wait at least 90 seconds on runs 3 and 6 and five seconds on the rest. Count from the first navigation, including any startup connection retries. No replacement trials.

A pass requires one review POST, a visible **DO NOT SHIP** within 30 seconds, two disjoint sets of eight live Pinecone IDs, one lost protected prediction and a single saved revision. Check the receipt again, replay it locally, check a fresh session for isolation and match the final database to the browser receipts. After a failure, wait at least three seconds and until at least twelve seconds after the click before the second state check.

Require at least **9/10** and no duplicate decisions, late saves or isolation failures. Report initial search successes, recoveries by attempt, timeouts, navigation failures and time to verdict. If no third attempt succeeds, give it no credit for any improvement in the pass count. A private tunnel cannot establish public HTTPS behavior. This test does not authorize changing the active service.
