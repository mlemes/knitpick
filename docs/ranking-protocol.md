# Does shape search find more regressions?

This protocol was written before scoring the expansion. It tests case selection on synthetic data. An experiment can return a useful negative result. The live project keeps the original collection and query-only policy throughout.

## Question

If I know that one sweater broke after a model update, can I find more broken sweaters with eight inspections by looking for similar shapes? A regression means a case was correct before the update and wrong afterward. The earlier [audit](audit.json) measured accuracy after retraining. This time the models stay fixed while the search strategy changes.

## Data and models

- Freeze the generator, model and policy at [5e65eef](https://github.com/mlemes/knitpick/tree/5e65eef1281598ede3629a1caacb9a2c81ee342a). Rebuild the two default repairs offline using the original 24 training cases and the eight nearest examples selected for each preset. Save the exact IDs. For each motif start with its own repair and challenge it with the other one. Compare the shape-only model on the same inputs.
- Screen the original 192 examples first. Exclude every fitted family and known discovery case. Measure the regression rate within each motif and swapped yarn. If the rate exceeds 90%, even perfect ranking cannot meet the minimum gain against uniform sampling. The original collection is also too small for 24 disjoint blocks of at least 25 families. It can only supply development evidence.
- Allow one expansion with seed 1742. Generate 32 disjoint blocks of 32 new parent masks, alternating motifs. Assign each block one motif and the yarn opposite its original training color. Balance the two trims and cycle through eight geometric styles independently of predictions. For each style, shift the upper and lower halves horizontally by a fixed pair of offsets from the eight nonzero combinations of −1, 0 and 1. Pad with zeros. Keep only one version per parent. Reject duplicates of raw or pooled shapes, including v1 families. Reject collisions between originals and styled shapes across families. Use only the 64 normalized shape features for search. Style and trim are unavailable to the search strategy.
- The first family in each block is the anchor. Use that block only if the anchor regresses. Reserve all 31 remaining families as probes. Do not resample failed anchors or vary styles after inspecting results. Neither the anchor nor its probe families can appear in another block. Publish attempted and qualified block counts by motif.

## Equal inspection budgets

Within each qualified block, score the fraction of eight distinct probes that regress. Evaluate the same cases and predictions under four selection rules.

1. Nearest by cosine similarity to the anchor.
2. The mean over 32 uniform draws without replacement within a draw, using seed 1743 and a deterministic block order.
3. Farthest by cosine similarity.
4. Diversity by starting at the lexicographically first ID and repeatedly selecting the candidate with the greatest minimum cosine distance from the selected set.

Break ties by ID. Compute the full eligible regression rate and perfect-selection ceiling separately. Exhaustive scoring is for evaluation only. Repeated random draws do not count as independent samples.

## Decision rule

Require at least 24 independent qualifying blocks, including ten per motif. Report paired block means for nearest minus each alternative. With seed 1744, resample whole blocks with replacement within each motif 10,000 times. Use the one-sided lower percentile 0.05/3 for each difference to control the three comparisons together. A live trial is worth proposing only if every mean gain is at least 0.10 and every adjusted lower bound is positive. Also require a real adverse case and a verified safer alternative. Show results by motif and any ties. An undersized sample, a timeout or a failed threshold ends the expansion. No follow-up seed selection or tuning.

This diagnostic concerns this generator and these two fitted models. Even a positive offline result would require a separate approved import and a fresh comparison through the native connector before making a live ranking claim.
