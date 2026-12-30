# Submit Knitpick to Hack-mas

**Private review only.** During private review, main contains v1 and the regular Sprite address serves it. The [v2 release check](release-check.md) covers a private worker. Keep both links below out of a submission until they show v2 to a signed-out visitor.

Aim to finish by **Friday, January 1 at 21:00 Brasília time**. The [official form](https://docs.google.com/forms/d/e/1FAIpQLSfyfa0GMCBakU0rt54H54aFKYaVroS7R0yL96fNtbItREuRxg/viewform) closes January 1, 2027 at 23:59 Pacific, which is **Saturday, January 2 at 04:59 in Brasília**. That leaves 7 hours and 59 minutes. Save the confirmation.

## 1. Verify the entry

- Check the [event rules](https://fly.io/hackmas/) and [Fly terms](https://fly.io/legal/terms-of-service/) again before release. Confirm your identity, Fly account and eligibility, including residence and where the submission originates. Brazil was outside the published exclusion list on December 30. Fly makes the final determination.
- Knitpick’s first commit was December 29, within the December 26–January 1 build window. The agent runs on a Sprite. The native [Pinecone connector](https://fly.io/sprites/ecosystem/#connectors/pinecone) supplies the examples used for training. The shape-only model and local replay work without a query.
- Target the overall prizes ($2,500 and $1,500), Ugliest Sweater ($1,000) and Pinecone (AirPods Pro 3). Check [Fly’s announcements](https://www.linkedin.com/company/flydotio/) for any later partner instructions. On December 30 the form had one connector field and no separate prize selector. Claim only Pinecone. I found no published partner scoring formula.
- Recheck Fly credits, monthly spend limit and Pinecone quota, especially after the UTC month changes. Keep the demo available through the January 4–7 prize announcements within approved allowances. Stop and get approval if the remaining credit cannot cover it.

## 2. Open the right build after approval

1. Check the [private result and stop conditions](release-check.md). Preserve [the v1 revision](https://github.com/mlemes/knitpick/tree/5e65eef1281598ede3629a1caacb9a2c81ee342a), original database and service settings. Verify the latest reviewed v2 source, film and README together. Review the files and history for secrets before changing visibility.
2. Use the reviewed pull request to put v2 on the default branch. Follow the [deployment guide](deploy.md#review-v2-without-replacing-v1) to serve that same build on port 8080 with its own clean database. Check the private version first. Remove the private preview notice when opening access. Only then make the repo and Sprite public with the owner’s permission.
3. In a fresh, signed-out browser, open the two form links below. Confirm a public clone works and the page shows **Pull the thread** without sign-in. Verify HTTPS accepts the review, the service gets a usable client address for rate limiting and another session cannot see the first review. Check desktop and phone.
4. Try the red reindeer. Expect **DO NOT SHIP**. Under **See the evidence**, check both groups of eight IDs and download the review. **Try shape only** should show **PROMOTE**. Reload after a cold stop, check the saved result and [replay the download](../README.md#use-it-on-the-next-release).
5. Our release targets are four of five first-time viewers explaining the premise in ten seconds and nine of ten cold visits seeing the right first-click verdict within 30 seconds from navigation. Count the first click even if a retry works. We chose these thresholds for our own testing. On a miss, pause sharing. If needed, close public access and [restore v1](deploy.md#restore-the-previous-private-service). Do not submit v2 copy with a v1 demo.

## 3. Share a short demo after approval

Use the [74.52-second v2 film](knitpick.mp4) and [captions](knitpick.srt). Verify that it shows two 72/96 scores and the blocked release. The earlier unlisted YouTube upload shows v1. For a v2 unlisted copy, upload this film only after separate approval and check playback signed out. The video shows a real private Sprite run, a local comparison and synthetic sweaters. It includes an original Christmas instrumental.

I’d post the MP4 directly on X so the tag is easy to verify. Fly also accepts Bluesky, LinkedIn and Reddit. Verify the tag resolves to Fly, the demo opens and the post plays to the end while signed out. Copy the **public post permalink**. A YouTube URL alone cannot fill that field. Fly says video has no scoring weight.

### Draft post

Both models scored 72/96. The new one fixed 24 mistakes and made 24 new ones. I built Knitpick for @flydotio #Hackmas to catch that before I ship.

Pull the thread on the red reindeer. Then try training without color. 🧶

https://knitpick-lab-b3xej.sprites.app/

## 4. Fill in the [official form](https://docs.google.com/forms/d/e/1FAIpQLSfyfa0GMCBakU0rt54H54aFKYaVroS7R0yL96fNtbItREuRxg/viewform)

| Field in form order | What to enter |
|---|---|
| Name and contact email | Your name and a monitored email address |
| Fly account email | Fill only if different |
| Agent name | Knitpick |
| Description | Use the two sentences below |
| Sprites connector | Pinecone |
| Public GitHub repository | [github.com/mlemes/knitpick](https://github.com/mlemes/knitpick) |
| Public demo | [knitpick-lab-b3xej.sprites.app](https://knitpick-lab-b3xej.sprites.app/) |
| Tagged post | Paste the verified permalink from step 3 |
| Anything else for judges | Optional note below |

### Description

Knitpick is my personal release check for classifiers. On a Fly Sprite, it trains two repairs with examples from Pinecone and blocks a model update when it breaks a prediction I’ve saved, even if the overall score stays the same.

### Optional note for judges

Click Pull the thread on the red reindeer. Both repairs score 72/96, but the second breaks 24 predictions and fixes 24 others. One broken prediction is on my protected list. Try shape only, then reload to see what the Sprite kept. The sweaters are synthetic. In a separate handwriting test, the score fell by just two. Knitpick found all 17 new mistakes in the paired examples.

## 5. Submit once after final approval

Read the three links back from the form and open each signed out. Check the contact details and connector spelling. After the owner approves the completed entry, submit once. Keep a private copy of the answers, confirmation screen, submission time and deployed commit. Leave the demo and code available for judging and watch the contact inbox.
