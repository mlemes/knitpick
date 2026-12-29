"""Owner-only, before restricting the gateway to the single search endpoint."""

import time

from . import engine, gateway


def main():
    records = engine.vectors()
    name = gateway.INDEX
    names = {i["name"] for i in gateway.request("/indexes")["indexes"]}
    if names - {name}:
        raise SystemExit("Use an isolated Pinecone project for Knitpick.")
    if name not in names:
        gateway.request(
            "/indexes",
            {
                "name": name,
                "dimension": 64,
                "metric": "cosine",
                "spec": {"serverless": {"cloud": "aws", "region": "us-east-1"}},
            },
        )
    for _ in range(30):
        info = gateway.request(f"/indexes/{name}")
        if info["dimension"] != 64 or info["metric"] != "cosine":
            raise SystemExit("Incompatible index. Nothing written.")
        if info["status"]["ready"]:
            break
        time.sleep(2)
    else:
        raise SystemExit("Index still starting. Retry seeding later.")
    for start in range(0, len(records), 16):
        batch = records[start : start + 16]
        response = gateway.request(
            f"/indexes/{name}/vectors/upsert",
            {
                "namespace": gateway.NAMESPACE,
                "vectors": batch,
            },
        )
        if response.get("upsertedCount") != len(batch):
            raise SystemExit("Partial upsert. Retry seeding before opening the service.")
    for _ in range(25):
        stats = gateway.request(f"/indexes/{name}/describe_index_stats", {})
        count = stats["namespaces"].get(gateway.NAMESPACE, {}).get("vectorCount", 0)
        if count == len(records):
            print(f"{count} synthetic repair vectors in {name}.")
            return
        time.sleep(1)
    raise SystemExit("Vector count mismatch. Check project and namespace before serving.")


if __name__ == "__main__":
    main()
