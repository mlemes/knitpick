# Inside Knitpick

Knitpick compares two small classifiers on examples I want them to keep getting right. A **reference** is the model I trust today. A **challenger** is the proposed replacement. A **regression** is a previously correct prediction that becomes wrong. One regression on a protected example stops an update.

## Where things run

```mermaid
flowchart TD
  B["Browser · four synthetic sweaters"] -->|"preset, revision, action"| A["Fly Sprite · FastAPI"]
  A -->|"opaque session hash"| S[("SQLite on persistent disk")]
  A --> R["Review policy · CPU"]
  S -->|"latest decision and model IDs"| R
  R --> E["Find a mistake · train · evaluate"]
  E -->|"shape, motif, target yarn"| G["Native Pinecone connector"]
  G -->|"query only"| P[("knitpick-v1 / repairs")]
  P -->|"eight IDs per fit via connector"| E
  E -->|"paired predictions and validation scores"| R
  R -->|"save if revision still matches"| S
  A -->|"decision and receipt"| B
  B -->|"optional JSON download"| C["Local replay and comparison"]
  D["UCI digits · public train and test split"] -->|"offline only"| K["Local 1-NN and 5-NN"]
  K -->|"three paired JSON Lines files"| C
  U["User prediction files"] -->|"JSON Lines, local only"| C
```

The [browser](../knitpick/static/app.js) draws the mask on a canvas. The [server](../knitpick/server.py) checks requests and budgets. The [engine](../knitpick/engine.py) finds the smallest useful edit and trains models. The [review policy](../knitpick/review.py) decides which one to keep. The [store](../knitpick/suite.py) keeps a single decision per browser. The [gateway](../knitpick/gateway.py) discovers the native connector on the Sprite. The only live search runs through Fly’s internal gateway. The app never handles the Pinecone key.

## Trace one review

1. The page requests a preview and `GET /api/v2/suite`. A new browser gets an opaque HttpOnly cookie and revision 0. Clicking the button sends one `POST /api/v2/reviews` with `{"sample":0,"revision":0,"action":"compare"}`.
2. The original red reindeer scores 93% for reindeer. The engine tries every nonempty edit of yarn and trim. It prefers fewer edits, then the most confident mistake. Changing just the yarn makes the classifier say tree at 89%. The 24 × 24 mask stays fixed. These rounded model scores have no calibration guarantee.
3. The server supplies the original shape vector, the true motif and the swapped yarn to Pinecone. It requires eight distinct IDs from its own generated catalog that match both filters. It refits on the original 24 plus those eight. A repair must classify both colors correctly, beat the baseline and one equally sized **unfiltered** random draw on validation, and avoid reducing either motif’s score against baseline.
4. The first passing repair becomes the pinned reference. It says reindeer at 64% on the changed input. The agent builds a second repair for the other motif. Both get 72 of 96 validation cases right. The challenger fixes 24 and loses 24. Of the four protected predictions, one improves and one breaks. The cuff shows one missing stitch. The verdict is **block**. The server saves the reference, the competing training IDs, predictions, decision and time in one transaction.
5. **Try shape only** trains on the original 24 without the two color features and makes no connector call. It scores 96/96, fixes the other pair and breaks none of the four checks. The verdict is **promote**. On the next review the Sprite reconstructs that model from the latest receipt. The first repair remains pinned for replay.
6. Choose **Try another** and the red reindeer again. The new repair calls a red tree a reindeer. The agent blocks the update and keeps the shape-only model. The picture still shows the reference reindeer. The cuff counts losses across both saved pairs. The [summary and case list](../knitpick/static/app.js) use the actual expected and proposed labels from the broken prediction.

Each preset is an input to the experiment. After a model is saved, it stays the reference until promotion or reset. While a color repair is retained, the next repair targets the other motif. The two already misclassified presets stop before retrieval. Baseline errors, absent flips and a rejected first fit leave the saved suite alone. A missing improvement or lower validation score keeps the reference. See the [blocked](review.json) and [promoted](recovery.json) receipts.

## Trust, state and failure

- The server accepts a preset from 0 to 3, an integer revision and one of `compare`, `shape-only` or `reset`. It checks origin and fetch metadata when supplied, content type, length (1 KiB), exact keys, types and duplicates. There is no endpoint for credentials, user code, uploads, arbitrary vectors or URLs.
- The server stores a hash of the session token. Cookies use SameSite=Lax and Secure on the hosted origin. Access follows possession of the cookie. Losing it loses access. Save a copy before clearing browser data. An unrelated browser starts empty.
- SQLite uses write-ahead logging on the Sprite’s disk. It stores the latest review, including two fixed pairs, for up to 30 days since last use. It admits up to 2,000 active suites. Full capacity can prevent new visits. Each save checks the revision atomically. Reset clears the decision and advances the revision. A stale tab gets 409 and must refresh. A lost response can be resolved by reading the latest suite again.
- GET requests to the suite are limited to 60 per source and 240 globally per minute. One server process shares four worker slots across the old and new POST endpoints. Per minute it permits 120 starts, up to 12 successes per browser or 30 per source, with separate failure budgets of 24 and 60. A source is a short-lived hash of a valid Fly client address. Unknown sources share one budget. These controls help share capacity. They cannot establish identity.
- The service gives a review ten seconds, reserving up to 250 ms for the save. Both fits share the deadline. The [sequential v2 policy](retry-protocol.md) gives each read-only search up to three attempts of at most three seconds each. A retryable failure can trigger a new connection after a random delay of 100–250 ms. The server shortens attempts or stops as the shared deadline approaches. Standalone v1 searches keep their four- and nine-second caps, with a fixed 250 ms pause. Administrative writes get one attempt. Discovery, connection, reads and retry delay consume that time. A late worker holds its slot until it finishes. A deadline or bad response cannot silently turn into a pass. A 429 asks the browser to wait. A 503 asks it to retry. The live app never switches to local search. The explicitly selected offline server uses local cosine search.
- A receipt is at most 64 KiB. Replay checks the generator seed, policy, IDs, shapes, predictions, scores and decision. The fingerprint catches inconsistent edits. It is reproducible, so it cannot prove who generated the file or that Pinecone served those IDs. The timestamp is metadata. A signed-out test of the public service remains a separate release check.
- The v1 preview, one-repair endpoint and [receipt](example.json) stay compatible. The v1 receipt cache keeps up to 12 per session and 2,000 overall. Evicting one never removes a saved v2 decision. The deployment keeps the original v1 directory and database separate for [rollback](deploy.md).

### Private release configuration

The [December 30 candidate](release-check.md) runs on the same Sprite as v1, bound to 127.0.0.1 on port 8081 with its own database. The v1 service owns port 8080. Both share the same read-only connector and locked dependencies. The review worker uses the sequential policy. A cold stop affects both services. Follow the [preview and rollback instructions](deploy.md#review-v2-without-replacing-v1) before switching.

### Private hedging experiment

The [opt-in test](hedge-protocol.md) uses the server flag `--hedge` on a separate loopback worker. Only the live v2 path changes. The engine still asks for the reference repair first and the challenger second. For each search, the gateway discovers the connector once and sends the same read up to three times. A backup can start 500 ms after discovery and another at 1,500 ms. Each gets at most three seconds within the shared deadline. These reads replace the sequential retry loop for that search.

The first response to pass count, uniqueness, pool membership and filter checks wins. The engine checks it again before training. A permanent HTTP refusal stops further launches. A losing read can run to completion, but it has no access to the save operation. Each worker holds a permit until it finishes. The process can have at most twelve hedge attempts outstanding across the four review slots, including reads from earlier visits. If capacity is full, the scheduler skips that launch. Overlapping calls can use extra read units. The browser cannot enable this mode. In the [private trial](hedges.md), all 18 successful searches finished on their first connection.

### Private timing check

The earlier [deadline experiment](timing.md) ran the two-attempt version of this server in a temporary loopback process with a separate SQLite file. The launcher set `gateway.QUERY_BUDGET` before server startup. The browser cannot choose a deadline. Both settings queried the same live Pinecone index through the native connector. The ten-second default stays in the code. The [three-attempt test](retries.md) used the default deadline in a separate process and missed the release target. The private endpoint still serves v1.

## Local comparisons

The [command](../knitpick/verify.py) replays a receipt with the same model code. A successful replay exits 0 even for a correctly recorded **block**. Use `--export DIR` on a v2 receipt to write three new files without overwriting an existing export. The separate `--compare OLD NEW` command accepts your own UTF-8 JSON Lines, with one object per line.

| File | Example line |
|---|---|
| Manifest | `{"id":"a","pair":"invoice","expected":"billing"}` |
| Old predictions | `{"id":"a","model":"router-v1","label":"billing"}` |
| New predictions | `{"id":"a","model":"router-v2","label":"access"}` |

Supply two distinct IDs with the same expected label per pair. Repeat each ID once in each prediction file. Each file uses one model version. [Validation](../knitpick/manifests.py) rejects missing or extra IDs, duplicates, blank or nonprintable values, and unexpected fields. Limits are 128 characters per field, 4 KiB per line, 10,000 rows and 1 MiB per file. All three files stay local. Exit 1 means at least one regression. Exit 0 means no regression, even if some cases still fail. Exit 2 means bad input. The [README](../README.md#use-it-on-the-next-release) has runnable examples.

## Models and evidence

**Sweaters.** [Knitpick logistic regression](../knitpick/model.py), local NumPy 2.3.5, policy 1, generator seed 1741. [Generation](../knitpick/patterns.py) separates raw masks and pooled shapes across splits. The two classes are reindeer and tree. Each 3 × 3 patch contributes its mean to a normalized 64-value shape vector. Signed yarn and trim features and a bias complete the input. Training starts from zero and uses 240 full-batch steps at 0.6 with 0.03 regularization on non-bias weights. A score of 0.5 or above predicts reindeer. No hosted language model or embedding model runs in the app.

- Training deliberately confounds red with reindeer and green with tree. The pool holds 192 designs. The two discovery pairs are separate from the 96 validation cases used to choose repairs. Another 96 cases form the [audit](audit.json). On that audit, the baseline scores 48, either repair 72 and shape alone 96. The first repair gets 48 reindeer and 24 trees right. The other reverses those counts. All 32 **filtered** random draws per motif tie the corresponding repair. The audit has been inspected and is unsuitable as a fresh blind test.
- The [offline ranking study](ranking-protocol.md) tests discovery of failures with fixed models. All 80 eligible original probes regressed. The expansion used 1,024 new families, of which 26 of 32 blocks qualified. Nearest selection found 98.08% regressions versus 96.77% for filtered random. The adjusted lower bound on the difference was −0.51 percentage points. See the [full report](ranking-results.json). No expansion went into Pinecone.

**Ticket routing.** [Local multinomial naive Bayes](../tools/personal_check.py) uses the Python standard library, word counts and add-one smoothing. It predicts billing, access or bug. The three versions use the original batch, a refresh with mislabeled billing phrases and a corrected refresh. On six disjoint held-out utterances they score 6, 5 and 6. The invoice case regresses then recovers. This small constructed example illustrates the release check.

**Handwritten digits.** The independent [local evaluation](digit-check.md) uses [two NumPy nearest-neighbor classifiers](../tools/digit_check.py) labeled `1nn` and `5nn`. Both use NumPy 2.3.5 and the same 3,823 public UCI training images. Each takes 64 raw counts, computes squared Euclidean distances and predicts a digit. The first training row wins a distance tie. The smaller digit wins a tie in the five-neighbor vote. On 1,797 test images from different writers, they got 1,761 and 1,759 right respectively. The local comparison uses 1,792 cases that formed same-label pairs and flagged 17 regressions. The full result includes the five unpaired examples. This small test measures consistency with the published labels. It cannot establish accuracy on other handwriting. Check the input and output hashes and [per-digit counts](digit-results.json) before drawing conclusions about later versions. The Sprite never receives these files or serves either model.

The app logs gateway stages, elapsed time and errors without response bodies. To monitor behavior after changes, compare both motifs, inspect lost IDs, replay the old receipts and run the audit again. A different task needs its own held-out labels and independent evaluation. [Decisions](decisions.md) cover the tradeoffs behind this design.
