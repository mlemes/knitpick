"""Recompute a browser case without trusting its claims or contacting a provider."""

import argparse
import json
from pathlib import Path

from . import engine


def verify(receipt):
    if not isinstance(receipt, dict) or receipt.get("mode") not in ("live", "offline"):
        raise ValueError("Expected a Knitpick run")
    if receipt["mode"] == "offline":
        expected = engine.run(receipt.get("sample"))
    else:
        retrieval = receipt.get("retrieval")
        ids = retrieval.get("ids") if isinstance(retrieval, dict) else None

        def replay_query(_vector, _filters, _k):
            return ids

        expected = engine.run(receipt.get("sample"), query=replay_query)
    for key, value in expected.items():
        # Preserve JSON types (e.g. true is not a count). Ignore server ID and timing.
        if (
            json.dumps(receipt.get(key), sort_keys=True) != json.dumps(value, sort_keys=True)
            or key not in receipt
        ):
            raise ValueError(f"Mismatch in {key}")
    return expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument(
        "--predictions",
        metavar="LABEL",
        nargs=2,
        choices=["tree", "reindeer"],
        help="check another model's original and swapped labels",
    )
    args = parser.parse_args()
    try:
        with args.receipt.open("rb") as handle:
            raw = handle.read(65537)
        if len(raw) > 65536:
            raise ValueError("Receipt exceeds 64 KiB")
        receipt = json.loads(raw)
        run = verify(receipt)
    except (OSError, ValueError, RecursionError) as error:
        parser.error(str(error))
    print(f"Replay confirmed the decision ({run['status']}).")
    if run["mode"] == "live" and run["retrieval"]["ids"]:
        original = engine.DATA["examples"][run["sample"]]
        filters = {"motif": original.motif, "yarn": run["changed"]["yarn"]}
        local = engine.local_query(original.shape, filters, engine.K)
        if local == run["retrieval"]["ids"]:
            print("Local search returned the same IDs in the same order.")
        else:
            print("Local ranking differs. Replay used the recorded IDs.")
    if args.predictions:
        if not run["changed"]:
            parser.error("This run did not produce a regression pair")
        if args.predictions != [run["original"]["motif"]] * 2:
            raise SystemExit(f"Regression: both sweaters should be {run['original']['motif']}.")
        print("Pass. Both predictions match the design.")


if __name__ == "__main__":
    main()
