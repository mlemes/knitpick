# V2 passed ten private cold starts

On December 30, 2026, each of ten fresh visitors saw **DO NOT SHIP** after one click. The median was **9.44 seconds from first navigation** and **1.00 second from the click**. The slowest verdict appeared after 11.43 seconds.

[Review this build privately](deploy.md#review-v2-without-replacing-v1) · [Tested source](https://github.com/mlemes/knitpick/tree/6aa45d6a96390b93d6ed71f7400533a22e048e5d) · [Ten visits and search results](release-results.json) · [Submission guide](submission.md)

The timings and receipts below belong to the linked revision. The [later wording fix](verification.md#reading-the-cuff) changes the browser summary only.

## What I measured

I used the [sequential test plan](retry-protocol.md) and its ten-second deadline on a separate worker on the same Fly Sprite. Parallel reads were off. Five Chrome sessions used desktop dimensions and five used phone dimensions. I stopped the Sprite cold before each visit, waited at least 90 seconds on visits 3 and 6 and at least five seconds on the rest. Every session used the red reindeer. I kept all ten observations.

The browser reached the service through an authenticated Fly CLI tunnel. It retried navigation 31 times in total while the listener started. Those waits count toward the times above. The button was ready after a median of 8.41 seconds. Each browser sent exactly one review request. These results measure private access. The public HTTPS route may behave differently.

Knitpick made 20 searches through the native Pinecone connector. Every search returned eight eligible examples on its first attempt in 62–251 ms. Each review used two disjoint sets. Both models scored 72/96. The update fixed 24 validation errors, made 24 new ones and broke one of the protected predictions.

I matched all ten receipts in the review responses to SQLite and replayed them offline. Each visitor kept one decision at revision 1. No delayed check found an extra write. A separate browser context for every visit saw revision 0 and no saved decision.

## What I tried next

These follow-up actions are separate from the ten timed visits.

| Action | Observed result |
|---|---|
| Review the red reindeer | Block at 72/96. The first model stays in place. |
| Choose **Try shape only** | Promote at 96/96. No protected predictions broke. |
| Cold-stop the Sprite, then reopen in the same browser | The identical promoted receipt returns at revision 2. |
| Open a fresh phone-sized browser and review the green tree | The new session begins empty and blocks at revision 1. The first browser still has revision 2. |
| Download all three reviews from the evidence panel | The files match the responses. Local replay confirms block, promote and block. |

The [clean checkout checks](verification.md#local-results) passed, including 93 tests and four offline browser sizes. The local ticket example caught the invoice regression and passed after correction. All four [handwriting comparisons](digit-check.md) reproduced the stored outputs from the saved prediction files. Chrome played the 74.52-second [film](knitpick.mp4) to the end. FFmpeg decoded the audio and video.

## What remains open

I kept sequential reads. Neither this test nor the [earlier run](retries.md) observed a successful retry. The [parallel experiment](hedges.md) saw no backup wins. These were different time windows. This pass cannot explain the earlier header timeouts or rule out another one. If a live request stalls, look for **Retry review** and verify the saved state before retrying. Count a missed first click as a miss.

The service on 8080 still runs v1. After testing I checked all 18 original files, the original registration and a successful v1 preview. The v2 worker on loopback port 8081 matched all 24 expected files and uses a separate SQLite database. Its integrity check passed. GitHub remained private and anonymous access to the regular Sprite URL redirected to authentication.

Keep publication on hold. The remaining checks require a signed-out clone, a public HTTPS test and independent first-time viewers. The [submission guide](submission.md) lists the order and approvals.
