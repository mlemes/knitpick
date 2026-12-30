# Knitpick

**My new model got the same score and forgot 24 things it knew yesterday.** Knitpick is my personal testing agent. It catches old mistakes before I ship a classifier.

[Private v1 Sprite](https://knitpick-lab-b3xej.sprites.app/) · [Watch the v2 demo](docs/knitpick.mp4) · [Architecture and models](docs/architecture.md) · [Test evidence](docs/verification.md) · [Deploy](docs/deploy.md)

**Private v2 preview.** [Try v2 through the Fly tunnel](docs/deploy.md#review-v2-without-replacing-v1) or run the offline sample below. All [ten private cold starts](docs/release-check.md) showed the correct verdict on the first click. The regular Sprite link still serves v1. Public access is pending.

![A red sweater with a knitted reindeer and one button to test the model](docs/sweater.png)

## Pull the thread in v2

Click once. Change the yarn from red to green and a reindeer becomes a tree in my model’s eyes. The Fly Sprite asks its native Pinecone connector for eight examples to repair each of two mistakes. It trains two models, then checks them on the same sweaters.

Both score **72/96**. One fixes 24 mistakes and breaks 24 other predictions. The cuff loses one stitch for each saved prediction that broke. Here, the update called a green reindeer a tree. Knitpick blocks the update and keeps the previous model. Choose **Try shape only** to test a simpler model that ignores color. Come back in the same browser to see what the Sprite kept.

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

[Submission guide](docs/submission.md) · [Why I built it](docs/decisions.md) · [Mobile view](docs/mobile.png) · [Captions](docs/knitpick.srt) · [Offline study results](docs/ranking-results.json)
