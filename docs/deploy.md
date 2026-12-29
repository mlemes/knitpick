# Deploy a private review build

This guide uses one Sprites 2 computer, a current [Fly CLI](https://docs.fly.io/sprites/quickstart) and a dedicated [Pinecone Starter project](https://www.pinecone.io/pricing/). Run from the repository root. Never put a provider key in an environment file, a CLI argument, the browser app or a Sprite.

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
ROOT=/home/sprite/knitpick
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
fly sprites services register -o "$ORG" -s "$S" http --port 8080 --restart always --cwd "$ROOT" -- "$ENV/bin/python" -B -m knitpick.server --host 0.0.0.0 --port 8080 --db /home/sprite/knitpick-data/runs.sqlite3
fly sprites exec -o "$ORG" -s "$S" -- curl -fsS -H 'Content-Type: application/json' -d '{"sample":0}' http://127.0.0.1:8080/api/runs
fly sprites proxy -o "$ORG" -s "$S" 8737:8080
```

Open [the private tunnel](http://127.0.0.1:8737/). Check the live badge, the prediction flip and the receipt's eight Pinecone IDs. Use a second browser with no cookie to verify receipt isolation. Stop the tunnel with Ctrl-C. For a persistence check use `fly sprites stop --cold -o "$ORG" "$S"`, reopen the tunnel and select **Last saved run** in the original browser. During cold startup the tunnel can precede the HTTP listener. Retry after a few seconds.

- If a search fails, check the connector match, allowed path, namespace, index readiness and included quota. Retry from the UI after resolving it. A new visit can replay the last saved receipt without another search.
- If an update fails, redeploy the previous reviewed revision with its lock file and restart the service. Preserve the SQLite directory. Before an incompatible storage change, take and verify a backup and plan a restore. No schema migration is required for v1.
- For public release only after owner approval, switch the web URL to public with `fly sprites config update -o "$ORG" -s "$S" --url-auth public`. Confirm signed-out HTTPS and a real POST after cold wake. To close access, use the same command with `--url-auth sprite`. Recheck usage and quotas through judging. Stop the Sprite when idle and remove unused resources only with the owner's permission.
