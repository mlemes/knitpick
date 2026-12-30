# Two fewer correct answers hid 17 new mistakes

I changed how my digit reader votes. The old version used the closest training example. The new one took a vote among the five closest. On 1,797 handwritten digits, accuracy went from **98.00% to 97.89%**. I wanted to know which examples I could no longer trust.

Knitpick blocked the change. It found **17 regressions**, including four sevens that the new model read as nines. It also found 15 fixes. Five of those fixes were nines. Reverting from the new version would recover the sevens and give up those five fixes.

[Inspect all 32 changed outcomes](digit-cases.png) · [Check the row IDs and results](digit-results.json) · [Read the protocol](validation-protocol.md)

## What the check caught

| Evaluation | Cases | 1-NN correct | 5-NN correct | Fixed | Broke | Wrong in both |
|---|---:|---:|---:|---:|---:|---:|
| Full test split | 1,797 | 1,761 | 1,759 | 15 | 17 | 21 |
| Knitpick pairs | 1,792 | 1,756 | 1,754 | 15 | 17 | 21 |

The [UCI dataset](https://archive.ics.uci.edu/dataset/80/optical+recognition+of+handwritten+digits) separates 30 training writers from 13 test writers. I used the published split and checked that no two rows shared an identical pixel grid. Neither version used any test image for training.

Knitpick requires two examples with the same expected label in each pair. I paired consecutive test rows within each digit. Five digits had an odd count. Their last rows, 1771, 1774, 1784, 1786 and 1792, stayed in the full evaluation. Both classifiers got those five right. The `by_digit` counts in the results file cover the 1,792 paired rows. The two images in a pair are different examples. No image was recolored or shifted for prediction.

I recomputed all 1,797 predictions for each version independently with Python’s `math.dist`, `heapq.nsmallest` and a vote count. Every prediction matched the NumPy implementation. I then compared the CLI’s case IDs against the supplied labels.

| From → to | Gains | Regressions | False alarms | Missed | Exit |
|---|---:|---:|---:|---:|---:|
| 1-NN → 5-NN | 15 | 17 | 0 of 1,775 | 0 of 17 | 1 |
| 5-NN → 1-NN | 17 | 15 | 0 of 1,777 | 0 of 15 | 1 |
| 1-NN → itself | 0 | 0 | 0 of 1,792 | — | 0 |
| 5-NN → itself | 0 | 0 | 0 of 1,792 | — | 0 |

A false alarm here means a case flagged as lost when the supplied labels show no such loss. The check cannot tell if someone mislabeled a digit. Both directions trigger the release rule. I would inspect the mistakes and set priorities for my application before choosing a model. The small accuracy difference gives little reason to prefer one classifier in general.

## Reproduce the result

From a fresh checkout with uv, curl and unzip, use an empty working directory for data. Only the download needs access to UCI. The tool checks the SHA-256 digests of both input files and refuses to overwrite an existing output directory.

```sh
uv sync --frozen --python 3.12
base=$(mktemp -d)
mkdir "$base/input"
curl -fLsS --max-filesize 2000000 \
  'https://archive.ics.uci.edu/static/public/80/optical+recognition+of+handwritten+digits.zip' \
  -o "$base/source.zip"
unzip -p "$base/source.zip" optdigits.tra > "$base/input/optdigits.tra"
unzip -p "$base/source.zip" optdigits.tes > "$base/input/optdigits.tes"
uv run --frozen python -m tools.digit_check "$base/input" "$base/run"
D="$base/run"
python3 -m knitpick.verify "$D/manifest.jsonl" --compare "$D/old.jsonl" "$D/new.jsonl"
```

Expect exit 1 on the last line. To confirm the unchanged control and reverse comparison, run these separately. Expect 0 and 1.

```sh
python3 -m knitpick.verify "$D/manifest.jsonl" --compare "$D/old.jsonl" "$D/old.jsonl"
python3 -m knitpick.verify "$D/manifest.jsonl" --compare "$D/new.jsonl" "$D/old.jsonl"
```

The output directory contains the full predictions in `all.jsonl` and three paired files for the [existing local CLI](architecture.md#local-comparisons). Compare their SHA-256 digests with [the evidence file](digit-results.json). Use the test row number in each ID to look up the original 8 × 8 grid.

This is a local test of Knitpick’s release check. It makes no requests to Fly or Pinecone and gives no evidence about retrieval quality.

**Source.** E. Alpaydin and C. Kaynak, [Optical Recognition of Handwritten Digits](https://doi.org/10.24432/C50P49), UCI Machine Learning Repository, 1998. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The figure enlarges and recolors the original counts and adds predictions. I rendered the labeled SVG in Chrome at its native size and captured the full page as a PNG. All 2,048 cell colors in the SVG match the 32 original grids.

![All 17 newly incorrect and 15 newly correct digits with original test row, correct label and predictions](digit-cases.png)
