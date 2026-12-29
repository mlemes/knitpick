# Knitpick

**Does my model see a reindeer, or just red?** Change the yarn to green and it calls the very same reindeer a tree.

I built Knitpick to catch mistakes like this before I ship a classifier. Click **Pull the thread** and it finds the smallest change that fools the model. It tries a fix with eight examples from Pinecone, checks what still breaks and saves the pair so I can test my next model.

[Open the Sprite](https://knitpick-lab-b3xej.sprites.app/) · [Watch the demo](docs/knitpick.mp4) · [Architecture and model card](docs/architecture.md) · [Deployment](docs/deploy.md)

The hosted preview is private while I test it. The video shows a live run on a Fly Sprite. You can try the offline version or replay a saved run without an account. All the sweaters are synthetic.

![Knitpick showing a model's first guess on a red reindeer sweater](docs/sweater.png)

## Try it locally

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and run these commands from a fresh checkout. The first sync downloads the locked packages. The app labels this mode **Offline sample**. It searches the generated examples locally using cosine similarity.

```sh
uv sync --frozen
uv run --frozen python -m knitpick.server --offline
```

Visit [localhost](http://127.0.0.1:8080) and click **Pull the thread**. Compare **Original**, **Swapped** and **Retrained**. Try either of the last two sweaters to see what Knitpick does when the first guess is already wrong.

## Catch the same mistake in another model

Choose the first sweater and download its JSON file under **See the evidence**. Save it as `my-run.json`. The two patterns use exactly the same antlers. A new model should call both of them reindeer.

The first command replays the experiment. The second checks two labels you supply from another model. Try replacing the last `reindeer` with `tree`. The check fails, just as it would in a test suite.

```sh
uv run --offline python -m knitpick.verify my-run.json
uv run --offline python -m knitpick.verify my-run.json --predictions reindeer reindeer
```

You can also use the [sample download](docs/example.json). For a live case the verifier trains on the recorded IDs and separately checks whether a local search would return them in the same order. A replay checks the math. It cannot authenticate a download.

## What changed when I swapped the yarn

The red sweater got a 93% reindeer score. In green it got an 89% tree score. On the Sprite, Knitpick used the native Pinecone connector to find eight green reindeer with similar shapes. After retraining, the green sweater got a 64% reindeer score. These scores are uncalibrated.

![Live repair comparison on a green reindeer](docs/repair.png)

On 96 validation sweaters the original model and a model trained with eight random examples each got 48 right. Knitpick got 72. It fixed every green reindeer in this test and still missed all 24 red trees.

**Did the nearest shapes matter?** In a [separate audit](docs/audit.json) I sampled eight examples at random after filtering by motif and yarn color. All 32 draws for each repair tied the nearest matches at 72/96. The filter mattered here. The similarity ranking showed no extra accuracy gain. Training on shape alone got 96/96, so I’d drop color and trim for this task. Each visitor starts with the original model.

## Verify

```sh
uv run --frozen python -m unittest discover -s tests -v
uv run --frozen ruff check knitpick tests tools
uv run --frozen ruff format --check knitpick tests tools
uv run --frozen mypy knitpick tools
uv run --frozen python -m knitpick.audit
```

[Verification notes](docs/verification.md) cover negative tests, the real connector, clean checkout and cold restart. [Design decisions](docs/decisions.md) explain the competition lessons. The typefaces are Bricolage Grotesque and DM Sans, distributed with their [respective](knitpick/static/assets/bricolage-grotesque-LICENSE.txt) [licenses](knitpick/static/assets/dm-sans-LICENSE.txt).
