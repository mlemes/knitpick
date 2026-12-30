# Knitpick

**My model fixed 24 mistakes and made 24 new ones. The score stayed the same.** I built Knitpick to catch those regressions before I ship a classifier.

[Try Knitpick on a Fly Sprite](https://knitpick-lab-b3xej.sprites.app/) · [Watch the 75-second demo](https://youtu.be/Zmz8uw6RIyI) · [Architecture and models](docs/architecture.md) · [Test evidence](docs/verification.md) · [Deploy](docs/deploy.md)

Choose **Pull the thread**. When I change the yarn from red to green, will my model still see a reindeer?

![A red sweater with a knitted reindeer and one button to test the model](docs/sweater.png)

## Why I kept the old model

In green, the reindeer looks like a tree to my classifier. The Sprite uses its native Pinecone connector to find two sets of eight examples for two different repairs. It trains both models and tests them on the same 96 synthetic sweaters.

Both score **72/96**. The second model gets 24 more answers right and loses 24 others, including one I had saved as a check. Each broken stitch on the cuff marks a failed check. Knitpick blocks the update and keeps the first model. Choose **Try shape only** to ignore color, then reload the page to see what the Sprite saved.

![Two repairs with the same score and one broken stitch](docs/repair.png)

## Run it locally

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run these commands from a checkout. The first sync downloads the locked dependencies.

```sh
uv sync --frozen
uv run --frozen python -m knitpick.server --offline
```

Open [localhost](http://127.0.0.1:8080/). **Offline sample** searches a generated collection locally. The hosted build fails visibly if Pinecone is unavailable.

## Use it on the next release

Download a review under **See the evidence** or try the [saved comparison](docs/review.json). The first command rebuilds the models and checks the decision. The second compares their predictions on the protected pairs. It exits **1** when a previously correct answer breaks, even if other answers improve.

```sh
uv run --frozen python -m knitpick.verify docs/review.json --export sweater-check
python3 -m knitpick.verify sweater-check/manifest.jsonl --compare sweater-check/before.jsonl sweater-check/after.jsonl
```

For your own classifier, supply [three local JSON Lines files](docs/architecture.md#local-comparisons). No model or data goes to the server. Here’s a second example you can run with Python 3.11+ alone. A mislabeled training batch sends an invoice question to the wrong queue. Correcting the labels fixes it.

```sh
python3 -m tools.personal_check tickets
python3 -m knitpick.verify tickets/manifest.jsonl --compare tickets/old.jsonl tickets/new.jsonl
python3 -m knitpick.verify tickets/manifest.jsonl --compare tickets/new.jsonl tickets/fixed.jsonl
```

Use fresh output directories. Expect exit codes 1 and 0 for the ticket comparisons. Exit 2 means the input was invalid.

## A test with real handwriting

I changed a digit reader from one nearest neighbor to a vote among five. It got only two fewer answers right across 1,797 handwritten digits. Knitpick showed me the **17 new mistakes** behind that small difference, along with 15 fixes. [See the digits and reproduce the comparison](docs/digit-check.md).

## What the demo proves

The connector’s returned IDs determine the training set. On a separate 96-case audit, random examples with the same motif and yarn filters tied the nearest matches at 72. Shape alone scored 96. A [second, offline study](docs/ranking-protocol.md) also failed to establish a useful ranking advantage. These tiny synthetic tasks demonstrate how to catch a regression. They tell us little about accuracy on real clothing or support tickets.

[Check my result](docs/submission.md) · [Download the video](docs/knitpick.mp4) · [Why I built it](docs/decisions.md) · [Mobile view](docs/mobile.png) · [Captions](docs/knitpick.srt) · [Offline study results](docs/ranking-results.json)
