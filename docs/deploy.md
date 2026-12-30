# Deploy Knitpick on a Fly Sprite

This guide uses one Sprites 2 computer, a current [Fly CLI](https://docs.fly.io/sprites/quickstart) and a dedicated [Pinecone Starter project](https://www.pinecone.io/pricing/). Run from the repository root. Never put a provider key in an environment file, a CLI argument, the browser app or a Sprite.

For a new installation, follow the steps below. The [side-by-side test](#review-v2-without-replacing-v1) and [rollback](#restore-the-previous-private-service) describe my original installation. The public demo now serves v2 on port 8080.

## Check cost and access first

1. Sign into Fly. Check the organization name, billing plan, credit coverage, expiration dates, existing usage and the Sprites generation in the dashboard. A spend alert does not stop an invoice. Proceed only with verified credit coverage. Do not upgrade or switch organization defaults implicitly.
2. In a new, empty Starter project, create a dedicated [project key](https://docs.pinecone.io/admin/projects/manage-api-keys). Starter keys have full project access. In Fly's **Sprites → Connectors** add [Pinecone](https://fly.io/sprites/ecosystem/#connectors/pinecone), paste the key there and turn off **Allow all sprites**. Set the prefix to `knitpick-`. Use only one matching Sprite. Check the project's remaining included quota.
3. Use the following names for a new deployment. If they already exist, inspect them before taking any action. Skip creation and seeding for an existing installation.

```sh
ORG=personal
S=knitpick-lab
fly billing -o "$ORG"
fly billing credits -o "$ORG"
fly sprites list -o "$ORG"
```

After confirming coverage, create a stopped private computer. Verify the limit before the first start.

```sh
fly sprites create "$S" -o "$ORG" --no-start --skip-console --max-cpus 1 --max-ram-gb 1 --idle-timeout 30s
fly sprites spend-limit set -o "$ORG" "$S" 1.00
fly sprites spend-limit -o "$ORG" "$S"
fly sprites url -o "$ORG" -s "$S"
fly sprites connectors find -o "$ORG" -s "$S" pinecone
```

Check that only the intended connector is authorized. Keep the URL private. Fly checks [spend limits](https://docs.fly.io/flyctl/cmd/fly_sprites_spend-limit) periodically on pre-credit usage. Allow headroom for measurement lag, storage and the UTC month reset. Neither this control nor the project code guarantees zero charges.

## Install and import

Fly copies source files as root. The service user owns the virtual environment and SQLite data in sibling directories. Transfer only the listed source and static assets.

```sh
ROOT=/home/sprite/knitpick-v2
APP="$ROOT/knitpick"
ENV=/home/sprite/knitpick-env
fly sprites file push -p -o "$ORG" -s "$S" pyproject.toml uv.lock "$ROOT/"
fly sprites file push -p -o "$ORG" -s "$S" knitpick/*.py "$APP/"
fly sprites file push -p -o "$ORG" -s "$S" knitpick/static/*.js knitpick/static/*.css knitpick/static/*.html "$APP/static/"
fly sprites file push -p -o "$ORG" -s "$S" knitpick/static/assets/* "$APP/static/assets/"
fly sprites exec -o "$ORG" -s "$S" --dir "$ROOT" --env UV_PROJECT_ENVIRONMENT="$ENV" -- uv sync --frozen --no-dev
```

On first installation only, create the 64-dimensional cosine index `knitpick-v1` in AWS us-east-1, seed 192 records, and restrict the dedicated connector. Do not seed over a shared or unknown index. The script checks count, and repeat upserts use stable IDs.

```sh
fly sprites exec -o "$ORG" -s "$S" --dir "$ROOT" -- "$ENV/bin/python" -m knitpick.seed
python3 tools/restrict.py "$ORG"
```

The operator utility narrows the [endpoint policy](https://docs.fly.io/sprites/concepts/connectors) to `/indexes/knitpick-v1/query`. It refuses ambiguous matches. The dashboard connection test can now fail because it lists indexes. Verify the real query below. Never broaden the policy from an HTTP handler.

## Start, check and recover

```sh
fly sprites services register -o "$ORG" -s "$S" http --port 8080 --restart always --cwd "$ROOT" -- "$ENV/bin/python" -B -m knitpick.server --host 0.0.0.0 --port 8080 --db /home/sprite/knitpick-data/reviews-v2.sqlite3
fly sprites proxy -o "$ORG" -s "$S" 8737:8080
```

Open [the private tunnel](http://127.0.0.1:8737/) in a fresh browser. Select **Pull the thread**. Check the live badge, the two sets of eight Pinecone IDs under **See the evidence**, the blocked decision and the download. A failed query should offer a retry without changing the saved revision. A 429 asks you to wait. Opening a saved suite also has a budget of 60 visits per source and 240 globally per minute. A full store protects saved reviews and may refuse new visits.

Stop the tunnel with Ctrl-C. Run `fly sprites stop --cold -o "$ORG" "$S"` and reconnect the tunnel. Allow a few seconds for the HTTP listener to start. Verify that the same browser recovers its review and another browser starts empty. Select **Try shape only** and check that the next comparison uses the new reference. Repeat from a fresh browser with the tree.

The live app needs two logical queries for a first comparison and one for a later color challenger. A shape-only fit needs none. Check the connector match, allowed query path, namespace, index readiness and quota when searches fail. The service log shows gateway stage and duration. See [verification](verification.md) for latency and recovery limits.

## Review v2 without replacing v1

The December 30 timing run used the [tested revision](https://github.com/mlemes/knitpick/tree/6aa45d6a96390b93d6ed71f7400533a22e048e5d) in a separate directory. The worker and directory names keep that revision ID. The [updated summary](verification.md#reading-the-cuff) is served from the same directory. For deployment, verify the files against the current reviewed checkout. The worker uses the default sequential policy. No new Sprite, public endpoint, index, connector or dependency install is needed. I stopped the private worker before the switch to v2. These commands show how I checked the original preview while v1 still served port 8080. Use them only on a private setup with the preview running.

```sh
ORG=personal
S=knitpick-lab
fly sprites config -o "$ORG" "$S"
fly sprites services status -o "$ORG" -s "$S" kp-rc-6aa45d6
fly sprites proxy -o "$ORG" -s "$S" 8737:8081
```

Confirm `url-auth: sprite`. Visit [the v2 preview](http://127.0.0.1:8737/) in a fresh private browser window. Close other private windows first. V1 and v2 share the cookie name, and browser cookies ignore port numbers. Keep a separate profile for v1. If the tunnel is still waking, reload the page once it connects. Stop the local proxy with Ctrl-C. A cold stop affects both processes.

The following registration documents how to recreate the worker if removed. Run it only if its name and port are free, after checking the source and lock hashes on the Sprite. The source directory and database belong to this review. The worker listens only on loopback. In that arrangement, v1 keeps the `http` registration on 8080.

```sh
fly sprites services register -o "$ORG" -s "$S" kp-rc-6aa45d6 --restart always --cwd /home/sprite/knitpick-rc-6aa45d6 -- /home/sprite/knitpick-env/bin/python -B -m knitpick.server --host 127.0.0.1 --port 8081 --db /home/sprite/knitpick-data/rc-6aa45d6.sqlite3
```

For an approved switch, first follow the backup steps under [restore](#restore-the-previous-private-service). Check the candidate and dependency hashes against the reviewed checkout. Stop the review worker before switching the main service so the same code runs once. Use a new database for judging. For this installation, verify that the path below is unused. Keep the URL private until the same checks pass on port 8080.

```sh
fly sprites services stop -o "$ORG" -s "$S" kp-rc-6aa45d6
fly sprites services register -o "$ORG" -s "$S" http --port 8080 --restart always --cwd /home/sprite/knitpick-rc-6aa45d6 -- /home/sprite/knitpick-env/bin/python -B -m knitpick.server --host 0.0.0.0 --port 8080 --db /home/sprite/knitpick-data/release-v2.sqlite3
fly sprites services status -o "$ORG" -s "$S" http
fly sprites proxy -o "$ORG" -s "$S" 8737:8080
```

Follow [the checks above](#start-check-and-recover). On a failed switch, close public access if open, restore the original registration and verify v1 independently. A rollback needs the matching v1 README and film if the submission itself changes.

## Restore the previous private service

The fallback is [5e65eef](https://github.com/mlemes/knitpick/tree/5e65eef1281598ede3629a1caacb9a2c81ee342a). Before changing service registration, record the existing working directory, command, port, restart policy and lock hash. Use the SQLite backup API on the original database, restore into a separate copy and run `PRAGMA integrity_check`. Keep that copy private. The v2 service uses its own directory and database. It shares the verified dependency environment and the existing read-only search path. No data import or policy change is needed for this upgrade.

For this installation, restore the old registration with the command below. It uses the original database. If the database itself is damaged, verify a separate restored database and point the old service at that file. Preserve the damaged original for diagnosis.

```sh
fly sprites services register -o "$ORG" -s "$S" http --port 8080 --restart always --cwd /home/sprite/knitpick -- /home/sprite/knitpick-env/bin/python -B -m knitpick.server --host 0.0.0.0 --port 8080 --db /home/sprite/knitpick-data/runs.sqlite3
fly sprites services status -o "$ORG" -s "$S" http
```

Verify both original repairs, cookie isolation, persistence and connector access. Run the v2 registration again only after it passes private review. Confirm the URL still requires Sprite authentication.

## Public release

Only after owner approval, update repository visibility and switch the Sprite URL using `fly sprites config update -o "$ORG" -s "$S" --url-auth public`. Test signed-out HTTPS from cold wake through a real POST. To close the URL use `--url-auth sprite`. Monitor costs through judging and stop before exhausting approved allowances. Use the [browser checks](submission.md) to confirm the deployed version.
