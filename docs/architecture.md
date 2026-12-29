# Inside Knitpick

Knitpick tests a model I trained on a biased catalog. Every training reindeer is red and every tree is green. The agent tries to break the model by changing the style while keeping the picture fixed. If successful, it looks up useful examples, tries a correction and compares it with ordinary sampling. It preserves the experiment even when the correction loses.

## Components and boundaries

```mermaid
flowchart LR
  B[Browser] -->|Choose preset 0 through 3| W
  subgraph S[Fly Sprite 2]
    W[FastAPI and static interface] -->|Run| A[Python decision logic]
    A -->|Fit and compare| M[Local logistic regression]
    A -->|Encode mask| D[Generated corpus]
    W -->|Session receipt| DB[(SQLite on persistent disk)]
  end
  A -->|64 numbers and two filters| G[Native Fly Pinecone connector]
  G -->|Query only| P[(Pinecone repair index)]
  P -->|Eight IDs via gateway| A
  W -->|Predictions and evidence| B
```

The browser never supplies vectors, URLs, models, training labels or code. The [HTTP service](../knitpick/server.py) accepts a single integer sample, enforces size, origin and media type checks, and runs up to four experiments at once. Each process allows 12 runs per browser, 30 per source and 120 total in a rolling minute. The source is an in-memory digest of [Fly-Client-IP](https://docs.fly.io/networking/request-headers) when provided. Absent, malformed or duplicate headers share one bucket. The private tunnel uses a shared bucket. Public Sprite header behavior still needs checking. These are fairness limits. Cookies can be cleared, addresses may be shared or change, and untrusted headers can be spoofed. The global cap applies independently of headers and cookies. A separate Sprite spending limit bounds exposure subject to metering delays.

The [gateway](../knitpick/gateway.py) discovers the native connector using sprite-env. It requires an internal Fly address, follows no redirects and allows one retry on temporary query failures. Per-operation query socket timeouts are four seconds and then nine seconds. The browser stops waiting after 20 seconds. The dedicated credential stays with Fly. The project owner imports the corpus privately and then restricts access to the query path. The live server returns 503 on invalid retrieval or unavailability. It never substitutes offline results. The explicitly selected offline mode performs cosine similarity locally.

## A run from click to receipt

1. The browser requests `GET /api/preview?sample=0`. This measures the initial prediction and any style change that fools the model on the Sprite, without retrieval, retraining or storage. [Canvas knitting](../knitpick/static/assets/knit.js) draws the original mask as stitches with decorative cuffs and sleeves.
2. Clicking sends `POST /api/runs` with `{"sample":0}`. The [agent](../knitpick/engine.py) repeats the observation independently of the browser. It checks the known label. For a correct initial prediction it tries the three alternate combinations of yarn and trim. The smallest number of edits wins, with wrong-label confidence breaking ties. After 800 ms of waiting or on failure, the browser can already show the measured flip from the preview. A failed POST displays a retry button and no repair score.
3. In the red reindeer case the switch to green produces a tree prediction. The agent requests the eight nearest shapes filtered to green reindeer from the 192-record repair pool. It checks membership, class, color, uniqueness and count before using IDs to select local examples.
4. Two fresh fits start from the same 24 training sweaters. One adds the eight matches. The other adds eight uniform samples without replacement from the pool. On 96 validation sweaters the matched fit must beat the original and random fit, avoid losing correct answers on either motif compared with the original, and classify both colors of the selected case correctly.
5. A keep decision retains a reconstruction recipe, not a global model change. Other outcomes are reject, an incorrect starting prediction, or no flip within the checked edits. The server records masks, predictions, decision, scores, mode, retrieval IDs and duration. It returns JSON and an HttpOnly browser cookie. The database stores only a digest of that cookie. `GET /api/runs/{id}` returns the stored receipt to that browser, otherwise 404. Keep up to 12 receipts per browser and 2,000 total. Heavy traffic can evict older receipts before a cookie expires. The browser saves the most recent ID. The cookie expires after 30 days.
6. On sleep or cold restart the process can disappear. Fly restarts the HTTP service, which recreates the baseline and opens the same SQLite database. A failed storage operation returns an error. Users can retry or download a receipt for independent replay.

## Model card

| Property | Implemented behavior |
|---|---|
| Identity | Knitpick v1, original [binary logistic regression](../knitpick/model.py) trained locally with NumPy. No hosted inference, LLM or external embedding model. |
| Inputs | Original [24 × 24 masks](../knitpick/patterns.py) pooled over 3 × 3 cells to 64 L2-normalized shape values, plus signed yarn and trim values and an intercept. Decoration is excluded. Pinecone uses the 64 shape values alone. |
| Training | Zero initialization, 240 full-batch gradient steps, learning rate 0.6, L2 gradient coefficient 0.03 excluding the intercept. Seed 1741 determines geometry. Seed plus preset selects the random comparison. |
| Outputs | Reindeer or tree, with the winning sigmoid score. The toy classifier makes no claims about photographs or other domains. |
| Splits | 24 training masks, 192 retrieval masks, four discovery presets, 48 validation masks and 48 separate audit masks. Validation and audit each show both colors per mask. Raw masks and pooled shapes are disjoint across splits. Related variants share the same generator. |
| Evaluation | [Audit](audit.json) after freezing the policy. Each targeted candidate gets 72/96. Original 48/96. The 32 random repairs range from 48 to 60, median 48. A shape-only version trained with both style columns zeroed scores 96/96. |
| Interpretation | Deliberate bias makes this a shortcut demonstration. The random control compares two acquisition policies. It cannot isolate vector ranking from the benefit of selecting a specific label and color. The two colorways per shape are paired, and the audit is synthetic. |
| Monitoring | Inspect saved decisions and elapsed time, check Fly spend and Pinecone usage, rerun the audit after changes. A failed live search is visible. The demo has no autonomous production deployment or background training. |

## Decisions and tradeoffs

The Sprite combines a supervised HTTP service, durable files and protected service access. A static page could show a recording but could not perform this connector-backed run. A compact CPU model makes each fit reproducible without GPU or model-service charges. A network index is unnecessary at this toy scale. Its role is to keep the retrieval corpus separately searchable by the agent, and the local comparison makes its behavior independently testable. The same user interface displays both modes. See the [decision log](decisions.md).
