"""Operator step after initial import. Restrict the dedicated Pinecone connector."""

import json
import subprocess
import sys

if len(sys.argv) != 2:
    raise SystemExit("Usage: python tools/restrict.py FLY_ORGANIZATION")
api = ["fly", "sprites", "api", "-o", sys.argv[1]]
path = "/v1/oauth/connections"


def connection():
    result = json.loads(subprocess.check_output([*api, path]))
    matches = [
        item
        for item in result["connections"]
        if item["provider"] == "pinecone"
        and (item.get("access_policy") or {}).get("name_prefix") in ("knitpick", "knitpick-")
    ]
    if len(matches) != 1 or matches[0]["sprite_count"] != 1:
        raise SystemExit("Expected one dedicated Pinecone connector with one authorized Sprite.")
    return matches[0]


item = connection()
policy = {"name_prefix": "knitpick-", "allowed_endpoints": ["/indexes/knitpick-v1/query"]}
if item["access_policy"] != policy:
    if set(item["access_policy"]) != {"name_prefix"}:
        raise SystemExit("Existing policy has other rules. Inspect it first.")
    subprocess.run(
        [
            *api,
            f"{path}/{item['id']}",
            "-X",
            "PATCH",
            "-H",
            "Content-Type: application/json",
            "-d",
            json.dumps({"access_policy": policy}),
        ],
        stdout=subprocess.DEVNULL,
        check=True,
    )
if connection()["access_policy"] != policy:
    raise SystemExit("Could not confirm query-only policy.")
print("Verified query-only Pinecone access for the knitpick- prefix.")
