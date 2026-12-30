"""Strict, local comparison of protected cases and two prediction snapshots."""

import json
from os.path import lexists
from pathlib import Path

MAX_BYTES = 1_048_576
MAX_ROWS = 10_000
MAX_LINE = 4096
MAX_STRING = 128


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def _constant(_):
    raise ValueError("non-finite JSON number")


def _read(path, keys):
    try:
        with Path(path).open("rb") as handle:
            raw = handle.read(MAX_BYTES + 1)
    except OSError as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc
    if len(raw) > MAX_BYTES:
        raise ValueError("file exceeds size limit")
    try:
        lines = raw.decode("utf-8").removesuffix("\n").split("\n")
    except UnicodeDecodeError as exc:
        raise ValueError("file is not UTF-8") from exc
    if not lines or len(lines) > MAX_ROWS:
        raise ValueError("file must have between 1 and 10000 rows")
    records = []
    for line in lines:
        line = line.removesuffix("\r")
        if not line.strip() or len(line.encode("utf-8")) > MAX_LINE:
            raise ValueError("empty or oversized JSONL line")
        try:
            row = json.loads(line, object_pairs_hook=_pairs, parse_constant=_constant)
        except (json.JSONDecodeError, RecursionError) as exc:
            raise ValueError("invalid JSONL") from exc
        if type(row) is not dict or set(row) != set(keys):
            raise ValueError("record has unknown or missing fields")
        records.append(row)
    return records


def _string(value, label):
    if (
        type(value) is not str
        or not value.strip()
        or len(value) > MAX_STRING
        or not value.isprintable()
    ):
        raise ValueError(f"invalid {label}")
    return value


def load_manifest(path):
    rows = _read(path, ("id", "pair", "expected"))
    by_id = {}
    groups: dict[str, list[tuple[str, str]]] = {}
    for row in rows:
        cid = _string(row["id"], "case id")
        pair = _string(row["pair"], "pair id")
        expected = _string(row["expected"], "expected label")
        if cid in by_id:
            raise ValueError("duplicate case id")
        by_id[cid] = (pair, expected)
        groups.setdefault(pair, []).append((cid, expected))
    if any(len(cases) != 2 or cases[0][1] != cases[1][1] for cases in groups.values()):
        raise ValueError("each pair must contain exactly two cases with the same expected label")
    return by_id


def load_predictions(path):
    rows = _read(path, ("id", "model", "label"))
    result, models = {}, set()
    for row in rows:
        cid = _string(row["id"], "case id")
        model = _string(row["model"], "model version")
        label = _string(row["label"], "prediction label")
        if cid in result:
            raise ValueError("duplicate prediction id")
        result[cid] = label
        models.add(model)
    if len(models) != 1:
        raise ValueError("prediction file must contain one model version")
    return result


def compare(manifest_path, old_path, new_path):
    manifest = load_manifest(manifest_path)
    old, new = load_predictions(old_path), load_predictions(new_path)
    expected_ids = set(manifest)
    if set(old) != expected_ids or set(new) != expected_ids:
        raise ValueError("prediction IDs do not exactly match manifest IDs")
    gains, regressions, persistent = [], [], []
    for cid, (_pair, expected) in manifest.items():
        was, now = old[cid] == expected, new[cid] == expected
        if not was and now:
            gains.append(cid)
        elif was and not now:
            regressions.append(cid)
        elif not was and not now:
            persistent.append(cid)
    return {"gains": gains, "regressions": regressions, "persistent_errors": persistent}


def export_receipt(receipt, directory):
    cases = receipt["cases"]
    manifest, before, after = [], [], []
    for case in cases:
        pair = f"sample-{case['sample']}"
        for side in range(2):
            cid = f"{pair}-{side}"
            manifest.append({"id": cid, "pair": pair, "expected": case["expected"]})
            before.append({"id": cid, "model": "receipt-before", "label": case["before"][side]})
            after.append({"id": cid, "model": "receipt-after", "label": case["after"][side]})
    target = Path(directory)
    payloads = {
        target / "manifest.jsonl": manifest,
        target / "before.jsonl": before,
        target / "after.jsonl": after,
    }
    for path in payloads:
        if lexists(path):
            raise FileExistsError(f"Export destination already exists: {path}")
    target.mkdir(parents=True, exist_ok=True)
    for path, rows in payloads.items():
        with path.open("x", encoding="utf-8", newline="\n") as handle:
            for row in rows:
                handle.write(json.dumps(row, separators=(",", ":")) + "\n")
