# Knitpick

**Does my model see a reindeer, or just red?** Pull the thread to find the smallest change that fools it. My personal testing agent retrieves counterexamples, retrains two tiny classifiers and saves a case I can replay before shipping.

[Open the Sprite](https://knitpick-lab-b3xej.sprites.app/) · [Watch the demo](docs/knitpick.mp4) · [Architecture and model card](docs/architecture.md) · [Deployment](docs/deploy.md)

The hosted preview currently requires the owner's Fly sign-in. All data is synthetic. No credentials are needed for local replay.

![Knitpick showing a model's first guess on a red reindeer sweater](docs/sweater.png)

## Try it locally

Install [uv](https://docs.astral.sh/uv/getting-started/installation/). Run these commands from a fresh checkout. The first sync downloads the locked packages. The offline sample uses a local cosine search over the same generated records and labels itself on screen.

```sh
uv sync --frozen
uv run --frozen python -m knitpick.server --offline
```

Visit [localhost](http://127.0.0.1:8080), select **Pull the thread**, then toggle **Original**, **Swapped** and **Retrained**. Pick the third sweater to see why the agent sometimes declines to retrain. Use **See the evidence** to download a run.

## Use a case in my own workflow

Replay a downloaded case without network access. The second command checks predictions I obtained from another classifier on the original and swapped patterns in the JSON. A wrong label makes the command exit unsuccessfully.

```sh
uv run --offline python -m knitpick.verify my-run.json
uv run --offline python -m knitpick.verify my-run.json --predictions reindeer reindeer
```

A replay checks the decisions and numbers. It cannot certify where a receipt came from.

## What actually changed

On the Sprite, the same reindeer went from a 93% reindeer score in red to an 89% tree score in green. The native Pinecone connector returned eight green reindeer. The repaired model called the green design a reindeer. Its score was 64%. These are model outputs, not calibrated probabilities.

![Live repair comparison on a green reindeer](docs/repair.png)

The base model and the random repair each classified 48 of 96 validation sweaters correctly. The targeted repair got 72. It still missed the red trees. On a [separate audit](docs/audit.json), dropping style features entirely got 96/96. For these generated patterns, I would remove the shortcut features before shipping. The demo preserves the original model for every visitor.

## Verify

```sh
uv run --frozen python -m unittest discover -s tests -v
uv run --frozen ruff check knitpick tests tools
uv run --frozen ruff format --check knitpick tests tools
uv run --frozen mypy knitpick tools
uv run --frozen python -m knitpick.audit
```

[Verification notes](docs/verification.md) cover negative tests, the real connector, clean checkout and cold restart. [Design decisions](docs/decisions.md) explain the competition lessons. The typefaces are Bricolage Grotesque and DM Sans, distributed with their [respective](knitpick/static/assets/bricolage-grotesque-LICENSE.txt) [licenses](knitpick/static/assets/dm-sans-LICENSE.txt).
