# Why a tie can stop a release

[Open Knitpick](https://knitpick-lab-b3xej.sprites.app/) · [Watch the 75-second run](https://youtu.be/Zmz8uw6RIyI) · [Download the recording](knitpick.mp4) · [Read the captions](knitpick.srt)

## Follow one decision

1. Open the demo in a fresh browser session. Leave the red reindeer selected and click **Pull the thread**. The classifier sees a tree when the yarn turns green. The shape stays the same.
2. Look at the cuff. Both repairs got 72 of 96 sweaters right. The challenger fixed 24 mistakes and made 24 new ones. One missing stitch marks the one protected prediction it broke. Knitpick keeps the first repair.
3. Open **See the evidence**. The Fly Sprite used its native Pinecone connector to find eight examples for each repair. The IDs tell you which synthetic sweaters went into training. Download the review to [replay it locally](../README.md#use-it-on-the-next-release).
4. Choose **Try shape only**. This model ignores color and needs no search. It gets all 96 right without breaking a saved check. Reload in the same browser. The Sprite remembers the promoted model on disk.

The hosted demo requires no account. I tested the public HTTPS route from a signed-out desktop browser and a phone-sized browser. Both returned the blocked decision on the first click. Reloading restored it. An unrelated session started empty.

## What I use at home

For a real model change, I compare two sets of predictions on cases I want to protect. I ran the [local checker on handwritten digits](digit-check.md). My new classifier got just two fewer answers right out of 1,797. It took a closer look to see the 15 fixes and **17 new errors**. Those are the examples I want to review before shipping.

## If a search stalls

Use **Retry review** if it appears. An interrupted search leaves the saved model in place. Reload to check the last decision if the response was lost. The [timing tests](verification.md) include earlier failures. The hosted demo never substitutes offline matches for Pinecone.

The sweaters are synthetic. The [architecture guide](architecture.md) explains the two models, the scoring rules and the limits of replay. I can reproduce the decision from the downloaded IDs. The file alone can’t prove which service returned them.
