"""Recompute a browser case without trusting its claims or contacting a provider."""

import argparse
import json
from dataclasses import replace
from pathlib import Path

from . import engine
from .model import predict, train
from .patterns import DATA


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


def model_predictions(run, model):
    """Evaluate the two verified swatches locally, in the order they were shown."""
    original = DATA["examples"][run["sample"]]
    changed = run["changed"]
    swapped = replace(original, yarn=changed["yarn"], trim=changed["trim"])
    if model == "baseline":
        weights = engine.BASELINE
    elif model == "shape-only":
        weights = train(DATA["train"], shape_only=True)
    else:
        weights = engine.fit_models(run["retrieval"]["ids"], run["sample"])["matched"]
    return [predict(swatch, weights) for swatch in (original, swapped)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    checks = parser.add_mutually_exclusive_group()
    checks.add_argument(
        "--predictions",
        metavar="LABEL",
        nargs=2,
        choices=["tree", "reindeer"],
        help="check another model's original and swapped labels",
    )
    checks.add_argument(
        "--model",
        choices=["baseline", "shape-only", "retrained"],
        help="predict on the verified sample's original and flipped swatches",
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
        original = DATA["examples"][run["sample"]]
        filters = {"motif": original.motif, "yarn": run["changed"]["yarn"]}
        local = engine.local_query(original.shape, filters, engine.K)
        if local == run["retrieval"]["ids"]:
            print("Local search returned the same IDs in the same order.")
        else:
            print("Local ranking differs. Replay used the recorded IDs.")
    if not (args.model or args.predictions):
        return
    if not run["changed"]:
        parser.error("This run did not produce a regression pair")
    labels = args.predictions
    if args.model:
        pair = model_predictions(run, args.model)
        labels = [label for label, _ in pair]
        print(f"{args.model} (original, swapped)")
        print("  →  ".join(f"{label} {score:.0%}" for label, score in pair))
    motif = run["original"]["motif"]
    if labels != [motif, motif]:
        raise SystemExit(f"Regression: both sweaters should be {motif}.")
    print("Pass. Both predictions match the design.")


if __name__ == "__main__":
    main()
