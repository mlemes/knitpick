# Can a second connection save the first click?

I will test a private v2 worker on the same Sprite and Pinecone index as the [sequential experiment](retries.md). The old result is context. A different test window could change the outcome even with identical code.

## What races

A review makes at most two different searches, in sequence. For each search, start one read right away. If it still needs a valid result, start identical reads at 500 ms and 1,500 ms after discovery. Never retry a group as another group. Each connection gets at most three seconds. Both searches share the ten-second review deadline, including discovery and the time reserved for saving.

Accept only eight distinct IDs in the local catalog with the required motif and yarn. The first fully valid response wins. Stop scheduling more calls. Count every outstanding read against a process limit of twelve until it finishes, even if the review has moved on. Only the review can commit. V1, administrative writes, offline mode and the normal v2 launch keep their current behavior.

## How I will score the visits

Use the ten-second arm of the [original schedule](validation-protocol.md) in order. Each visit starts after a cold stop. Wait at least 90 seconds for visits 3 and 6 and five seconds otherwise. Use the red reindeer in five desktop and five mobile-sized Chrome contexts. Start the clock at first navigation through the private tunnel, including startup retries. Send one review POST per visit. No replacement visits.

A pass requires a visible **DO NOT SHIP** within 30 seconds, one lost protected prediction, two disjoint sets of eight live IDs and exactly one saved revision. Read state again after slower requests have had time to finish. Check an unrelated session, compare all decisions against SQLite and replay each saved receipt.

Require at least **9/10** with no late writes, duplicate decisions, isolation failures or unaccounted requests. Report starts, winners and completions by attempt. Count a backup win separately from a recovery. If a backup wins and the original later succeeds, report the speed difference without counting a rescued failure. If no backup wins, the pass count cannot show that hedging helped.

This is a private test. It does not authorize switching the endpoint or releasing the project.
