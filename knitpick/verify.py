"""Recompute a browser case without trusting its claims or contacting a provider."""

import argparse
import json
from pathlib import Path

from . import engine


def verify(receipt):
    if not isinstance(receipt, dict) or receipt.get("mode") not in ("live", "offline"):
        raise ValueError("Expected a Knitpick run")
    expected = engine.run(receipt.get("sample"))
    if receipt["mode"] == "live":
        expected["mode"] = "live"
        if expected["retrieval"]["ids"]:
            expected["retrieval"]["source"] = "pinecone"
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
        run = verify(json.loads(raw))
    except (OSError, ValueError, RecursionError) as error:
        parser.error(str(error))
    print(
        f"Local replay agrees with the {run['status']} decision. This checks behavior, not remote provenance."
    )
    if args.predictions:
        if not run["changed"]:
            parser.error("This run did not produce a regression pair")
        if args.predictions != [run["original"]["motif"]] * 2:
            raise SystemExit("Regression: the supplied predictions did not both match the motif.")
        print("Both supplied predictions match the motif.")


if __name__ == "__main__":
    main()
