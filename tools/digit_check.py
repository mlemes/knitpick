"""Evaluate local UCI optdigits splits with 1-NN and 5-NN.

Usage: python -B -m tools.digit_check INPUT_DIR NEW_OUTPUT_DIR
"""

import hashlib
import json
import re
import sys
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

HASHES = {
    "optdigits.tra": "e1b683cc211604fe8fd8c4417e6a69f31380e0c61d4af22e93cc21e9257ffedd",
    "optdigits.tes": "6ebb3d2fee246a4e99363262ddf8a00a3c41bee6014c373ed9d9216ba7f651b8",
}
COUNTS = {"optdigits.tra": 3823, "optdigits.tes": 1797}
PIXELS = 64
ROW = re.compile(rb"(?:[0-9]{1,2},){%d}[0-9]" % PIXELS)
MAX_ROW_BYTES = PIXELS * 3 + 1 + 2  # Two-digit pixels, commas, label, and CRLF.


def _read_split(path: Path, seen: set[bytes]) -> NDArray[np.int32]:
    count = COUNTS[path.name]
    limit = count * MAX_ROW_BYTES
    if not path.is_file():
        raise ValueError(f"{path.name} must be a regular file")
    with path.open("rb") as handle:
        raw = handle.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"{path.name} exceeds its size limit")
    if hashlib.sha256(raw).hexdigest() != HASHES[path.name]:
        raise ValueError(f"{path.name} SHA-256 mismatch")

    lines = raw.splitlines()
    if len(lines) != count:
        raise ValueError(f"{path.name} row count mismatch")
    rows = np.empty((count, PIXELS + 1), dtype=np.int32)
    for i, line in enumerate(lines):
        if ROW.fullmatch(line) is None:
            raise ValueError(f"{path.name} row {i + 1} has invalid CSV fields")
        values = [int(field) for field in line.split(b",")]
        pixels = values[:-1]
        if max(pixels) > 16:
            raise ValueError(f"{path.name} row {i + 1} has a pixel outside 0–16")
        key = bytes(pixels)
        if key in seen:
            raise ValueError(f"{path.name} row {i + 1} repeats a pixel vector")
        seen.add(key)
        rows[i] = values
    return rows


def _evaluate(train: NDArray[np.int32], test: NDArray[np.int32]) -> list[dict[str, str]]:
    train_pixels = train[:, :-1]
    train_labels = train[:, -1]
    records = []
    for i, row in enumerate(test, 1):
        delta = train_pixels - row[:-1]
        distances = np.sum(delta * delta, axis=1, dtype=np.int32)
        neighbors = train_labels[np.argsort(distances, kind="stable")[:5]]
        records.append(
            {
                "id": f"test-{i:04d}",
                "expected": str(row[-1]),
                "old": str(neighbors[0]),
                "new": str(np.bincount(neighbors).argmax()),
            }
        )
    return records


def _write_results(output: Path, records: list[dict[str, str]]) -> None:
    pending: dict[str, str] = {}
    pairs: dict[str, str] = {}
    for record in records:
        case_id, expected = record["id"], record["expected"]
        first = pending.pop(expected, None)
        if first is None:
            pending[expected] = case_id
        else:
            pairs[first] = pairs[case_id] = f"pair-{first}"

    files: dict[str, list[dict[str, str]]] = {
        "all.jsonl": records,
        "manifest.jsonl": [],
        "old.jsonl": [],
        "new.jsonl": [],
    }
    for record in records:
        case_id = record["id"]
        if case_id in pairs:
            files["manifest.jsonl"].append(
                {"id": case_id, "pair": pairs[case_id], "expected": record["expected"]}
            )
            for version, model in (("old", "1nn"), ("new", "5nn")):
                files[f"{version}.jsonl"].append(
                    {"id": case_id, "model": model, "label": record[version]}
                )

    output.mkdir(parents=True, exist_ok=False)
    for name, rows in files.items():
        with (output / name).open("x", encoding="utf-8", newline="\n") as handle:
            for row in rows:
                handle.write(json.dumps(row) + "\n")


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print("Usage: python -B -m tools.digit_check INPUT_DIR NEW_OUTPUT_DIR", file=sys.stderr)
        return 2
    input_dir, output = map(Path, args)
    try:
        seen: set[bytes] = set()
        train = _read_split(input_dir / "optdigits.tra", seen)
        test = _read_split(input_dir / "optdigits.tes", seen)
        if len(train) < 5:
            raise ValueError("5-NN requires at least five training rows")
        _write_results(output, _evaluate(train, test))
    except (OSError, ValueError) as error:
        print(f"digit_check: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
