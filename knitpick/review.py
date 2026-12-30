"""Compare and replay the bundled models using bounded, standalone receipts."""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from . import engine
from .model import predict, train
from .patterns import DATA, SEED

# Policy 1 uses the v1 corpus, flip selection, fit budget and repair quality gate.
POLICY = 1
PAIR_SAMPLES = (0, 1)
MODES = ("offline", "live")
ACTIONS = ("compare", "shape-only")


@dataclass
class _Fit:
    sample: int
    mode: str
    weights: Any
    run: dict | None = None

    def describe(self):
        return {
            "kind": "shape-only" if self.run is None else "repair",
            "sample": self.sample,
            "ids": [] if self.run is None else list(self.run["retrieval"]["ids"]),
        }


def _repair(run):
    if run["status"] not in ("keep", "reject"):
        raise ValueError("The repair has no discovery pair")
    sample = run["sample"]
    weights = engine.fit_models(run["retrieval"]["ids"], sample)["matched"]
    return _Fit(sample, run["mode"], weights, run)


def _shape_only(sample):
    return _Fit(sample, "offline", train(DATA["train"], shape_only=True))


def _transitions(before, after):
    return (
        sum(not old and new for old, new in zip(before, after, strict=True)),
        sum(old and not new for old, new in zip(before, after, strict=True)),
    )


def _evaluate(reference, challenger):
    cases = []
    protected_before: list[bool] = []
    protected_after: list[bool] = []
    for sample in PAIR_SAMPLES:
        original = DATA["examples"][sample]
        swapped = engine.find_flip(original)
        if swapped is None:
            raise RuntimeError("Missing bundled discovery pair")
        before = [predict(swatch, reference.weights)[0] for swatch in (original, swapped)]
        after = [predict(swatch, challenger.weights)[0] for swatch in (original, swapped)]
        expected = original.motif
        cases.append({"sample": sample, "expected": expected, "before": before, "after": after})
        protected_before.extend(label == expected for label in before)
        protected_after.extend(label == expected for label in after)
    gained, lost = _transitions(protected_before, protected_after)

    validation_before = [
        predict(swatch, reference.weights)[0] == swatch.motif for swatch in DATA["validation"]
    ]
    validation_after = [
        predict(swatch, challenger.weights)[0] == swatch.motif for swatch in DATA["validation"]
    ]
    validation_gained, validation_lost = _transitions(validation_before, validation_after)
    validation = {
        "before": sum(validation_before),
        "after": sum(validation_after),
        "total": len(validation_before),
        "gained": validation_gained,
        "lost": validation_lost,
    }

    target_sample = 1 - reference.sample if challenger.run is None else challenger.sample
    target = next(case for case in cases if case["sample"] == target_sample)
    correct_pair = [target["expected"]] * 2
    if lost:
        verdict, reason = "block", "The challenger regressed a protected prediction."
    elif challenger.run is not None and challenger.run["status"] != "keep":
        verdict, reason = "keep", challenger.run["reason"]
    elif validation["after"] < validation["before"]:
        verdict, reason = "keep", "The challenger lowered validation accuracy."
    elif target["before"] == correct_pair or target["after"] != correct_pair:
        verdict, reason = "keep", "The challenger did not fix the intended discovery pair."
    else:
        verdict = "promote"
        reason = "The challenger fixed the target pair with no protected losses."
    return {
        "validation": validation,
        "cases": cases,
        "gained": gained,
        "lost": lost,
        "verdict": verdict,
        "reason": reason,
    }


def _receipt(sample, action, mode, pin, reference, challenger):
    if reference.run is None:
        original = DATA["examples"][reference.sample]
        swapped = engine.find_flip(original)
        if swapped is None:
            raise RuntimeError("Missing bundled discovery pair")
        frames = {
            "original": engine.frame(original, engine.BASELINE),
            "changed": engine.frame(swapped, engine.BASELINE),
            "repaired": engine.frame(swapped, reference.weights),
        }
    else:
        frames = {key: reference.run[key] for key in ("original", "changed", "repaired")}
    receipt = dict(
        version=2,
        policy=POLICY,
        seed=SEED,
        sample=sample,
        action=action,
        mode=mode,
        pin=pin.describe(),
        pin_mode=pin.mode,
        reference=reference.describe(),
        reference_mode=reference.mode,
        challenger=challenger.describe(),
        **frames,
        **_evaluate(reference, challenger),
    )
    # A consistency checksum also covers input edits that leave predictions unchanged.
    # It is reproducible by anyone rebuilding the evidence.
    canonical = json.dumps(receipt, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return dict(receipt, fingerprint=hashlib.sha256(canonical.encode()).hexdigest())


def _check_request(sample, action):
    if type(sample) is not int or not 0 <= sample < len(DATA["examples"]):
        raise ValueError("Unknown sample")
    if type(action) is not str or action not in ACTIONS:
        raise ValueError("Unknown review action")


def _run(sample, query):
    if query is None:
        return engine.run(sample)

    def checked_query(vector, filters, k):
        ids = query(vector, filters, k)
        if type(ids) is not list or len(ids) != k or any(type(match) is not str for match in ids):
            raise engine.InvalidMatch("Unverified retrieval")
        return ids

    return engine.run(sample, query=checked_query)


def compare(sample, action, previous, query=None):
    """Build a review, or return the v1 outcome when a first repair cannot pass."""
    _check_request(sample, action)
    mode = "offline" if query is None else "live"
    if previous is None:
        if action == "shape-only":
            raise ValueError("Shape-only requires a saved reference")
    else:
        rebuilt, pin, reference, challenger = _rebuild(previous)
        if rebuilt["verdict"] == "promote":
            reference = challenger
        if action == "shape-only":
            return _receipt(sample, action, mode, pin, reference, _shape_only(pin.sample))

    if previous is None or sample not in PAIR_SAMPLES:
        run = _run(sample, query)
        if run["status"] != "keep":
            return run
        if sample not in PAIR_SAMPLES:
            raise RuntimeError("Passing repair outside the bundled discovery pairs")
        pin = reference = _repair(run)

    target = sample if reference.run is None else 1 - reference.sample
    challenger = _repair(_run(target, query))
    return _receipt(sample, action, mode, pin, reference, challenger)


def _same(actual, expected):
    """Check JSON values with exact types and bounded traversal of untrusted data."""
    if type(actual) is not type(expected):
        return False
    if type(expected) is dict:
        return (
            actual.keys() == expected.keys()
            and all(type(key) is str for key in actual)
            and all(_same(actual[key], value) for key, value in expected.items())
        )
    if type(expected) is list:
        return len(actual) == len(expected) and all(
            _same(a, b) for a, b in zip(actual, expected, strict=True)
        )
    return actual == expected


def _read_fit(data, mode, fits):
    if type(mode) is not str or mode not in MODES:
        raise ValueError("Invalid fit mode")
    if type(data) is not dict or data.keys() != {"kind", "sample", "ids"}:
        raise ValueError("Invalid fit descriptor")
    kind, sample, ids = data["kind"], data["sample"], data["ids"]
    if type(sample) is not int or sample not in PAIR_SAMPLES:
        raise ValueError("Invalid fit sample")
    if type(kind) is not str or type(ids) is not list:
        raise ValueError("Invalid fit descriptor")
    if kind == "shape-only" and mode == "offline" and ids == []:
        return _shape_only(sample)
    if (
        kind != "repair"
        or len(ids) != engine.K
        or any(type(match) is not str or match not in engine.POOL for match in ids)
        or len(set(ids)) != engine.K
    ):
        raise ValueError("Invalid repair IDs")
    key = (mode, sample, tuple(ids))
    if key not in fits:
        # The engine checks the live IDs against the discovery pair's filters.
        # An offline fit is reconstructed from the canonical local ordering.
        query = None if mode == "offline" else lambda _vector, _filters, _k: ids
        run = engine.run(sample, query=query)
        if run["retrieval"]["ids"] != ids:
            raise ValueError("Repair IDs differ from deterministic retrieval")
        fits[key] = _repair(run)
    return fits[key]


def _check_saved_at(value):
    if type(value) is not str or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
        r"(?:\.[0-9]{1,6})?(?:Z|\+00:00)",
        value,
    ):
        raise ValueError("Invalid saved_at timestamp")
    datetime.fromisoformat(value)


def _rebuild(receipt):
    if type(receipt) is not dict:
        raise ValueError("Expected a Knitpick review")
    if (
        not _same(receipt.get("version"), 2)
        or not _same(receipt.get("policy"), POLICY)
        or not _same(receipt.get("seed"), SEED)
    ):
        raise ValueError("Unknown review version, policy or corpus")
    sample, action, mode = receipt.get("sample"), receipt.get("action"), receipt.get("mode")
    _check_request(sample, action)
    if type(mode) is not str or mode not in MODES:
        raise ValueError("Invalid review mode")
    if "saved_at" in receipt:
        _check_saved_at(receipt["saved_at"])

    fits: dict[tuple, _Fit] = {}
    pin = _read_fit(receipt.get("pin"), receipt.get("pin_mode"), fits)
    reference = _read_fit(receipt.get("reference"), receipt.get("reference_mode"), fits)
    if pin.run is None or pin.run["status"] != "keep":
        raise ValueError("The pinned reference must be a passing repair")
    if reference is not pin:
        expected_sample = pin.sample if reference.run is None else 1 - pin.sample
        if reference.sample != expected_sample:
            raise ValueError("Invalid retained reference sample")
        if _evaluate(pin, reference)["verdict"] != "promote":
            raise ValueError("The retained reference fails the pinned protection checks")

    if action == "shape-only":
        challenger = _read_fit(receipt.get("challenger"), "offline", fits)
        if challenger.run is not None or challenger.sample != pin.sample:
            raise ValueError("Invalid shape-only challenger")
    else:
        challenger = _read_fit(receipt.get("challenger"), mode, fits)
        target = sample if reference.run is None else 1 - reference.sample
        if challenger.run is None or sample not in PAIR_SAMPLES or challenger.sample != target:
            raise ValueError("Invalid repair challenger")

    rebuilt = _receipt(sample, action, mode, pin, reference, challenger)
    if "saved_at" in receipt:
        rebuilt["saved_at"] = receipt["saved_at"]
    if not _same(receipt, rebuilt):
        raise ValueError("Review receipt differs from deterministic replay")
    return rebuilt, pin, reference, challenger


def replay(receipt):
    """Validate and rebuild the evidence without retrieval or prior receipts."""
    return _rebuild(receipt)[0]
