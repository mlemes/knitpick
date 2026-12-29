# Verification and limits

December 29, 2026. These are observations from the private review deployment and a development machine. Public release and the first anonymous HTTPS run remain pending.

## Clean checkout smoke test

From a fresh clone, these commands install the locked dependencies and start disposable local servers on loopback. The tests do not need provider credentials. Run in a writable environment with uv, Python 3.11–3.14 and Node for the optional JavaScript syntax checks.

```sh
uv sync --frozen
uv run --frozen python -m unittest discover -s tests -v
uv run --frozen ruff check knitpick tests tools
uv run --frozen ruff format --check knitpick tests tools
uv run --frozen mypy knitpick tools
node --check knitpick/static/app.js
node --check knitpick/static/assets/knit.js
uv run --frozen python -m knitpick.verify docs/example.json --predictions reindeer reindeer
uv run --frozen python -m knitpick.audit
```

Compare the last command with [the frozen audit](audit.json). Only the explicitly selected offline mode performs local similarity search. The sanitized [example receipt](example.json) comes from a real Sprite browser download with the opaque run ID removed. Its 24-bit rows encode the central figure. Replay independently regenerates the nearest IDs and all decision fields, excluding timing and identity.

The 24 tests include HTTP startup, agreement between preview and experiment on all four presets, persisted receipts, isolation, retention, rate limiting across fresh cookies and source changes, concurrent visits, HTTPS origin, duplicate JSON fields, invalid inputs, actual missing connector with no fallback, query timeout recovery, malformed provider results, split isolation, separate fits, rejection, baseline errors and tampering. The rate-limit test sends 120 requests within a 60-second window. It uses the preset that stops before retrieval or retraining. A heavily loaded test machine may miss the window.

## Live checks

- The Sprite listed an empty Pinecone project through the native gateway. The owner-only import created 192 synthetic vectors. After restricting the endpoint, listing indexes returned HTTP 403. A real query returned eight IDs. The agent retrained successfully for both motifs.
- The first reindeer run through the Fly CLI tunnel spent 200 ms in the service. A saved receipt was identical byte for byte after a forced cold stop. The tunnel needed two connection retries while the service started, with recovery in 8.89 seconds. A request without its cookie returned 404.
- One forced cold start returned HTTP 503 on the first live repair after 8.93 seconds. The next visit succeeded. Two more cold starts reached the service in 11.27 and 10.07 seconds through the tunnel, then completed the first POST in 0.81 and 0.77 seconds. The receipt survived the second restart. The exact failure cause is unknown. We subsequently extended the second query timeout from four to nine seconds and tested the timeout branch with a simulated transport failure. Another cold run still returned 503 after 13.96 seconds. A separate in-Sprite probe connected quickly and timed out waiting for response headers. The interface now shows the measured prediction flip while waiting. A provider outage still prevents retraining.
- In a separate browser recovery check, blocking the POST displayed a retry button with no result. Retrying reached the live service. Both repairs downloaded and replayed successfully. Both incorrect starting predictions skipped retrieval.
- Signed-out visits to both the private Sprite and service URLs returned redirects to authentication. Playwright used a private Fly tunnel and a clean Chrome context. No browser sign-in was needed inside that tunnel.
- In a warm browser check at 1440 × 900, the page reached an enabled button in 2.06 seconds and displayed the result 2.16 seconds after the click. At 390 × 844 and 320 × 660, with reduced motion enabled, the corresponding pairs were 1.59/0.35 and 1.63/0.32 seconds. Each measurement is one run. The checks included receipt IDs, recovery on reload and horizontal overflow. [Mobile preview](mobile.png).
- The [video](knitpick.mp4) captures the live browser, with [captions](knitpick.srt) added afterward. The browser shows the wrong prediction for at least 1.8 seconds before a successful result unless reduced motion is enabled. The recording predates the added early preview for slow requests.

The 10-second understanding and 30-second payoff targets guided the interface. Only task timing was measured. No human judging result or memorability score is claimed. Gateway cold-start latency, browser performance and quotas can change.
