"""Knitpick v1. Find a minimal style change, retrieve counterexamples and test a repair."""

import random
from dataclasses import replace
from itertools import product

from .model import predict, train
from .patterns import DATA, MOTIFS, SEED, TRIMS, YARNS

K = 8
POOL = {s.id: s for s in DATA["pool"]}
BASELINE = train(DATA["train"])


class InvalidMatch(ValueError):
    """Untrusted retrieval IDs failed a membership or filter check."""


def frame(s, model):
    label, score = predict(s, model)
    return {
        "motif": s.motif,
        "rows": list(s.rows),
        "yarn": s.yarn,
        "trim": s.trim,
        "prediction": label,
        "confidence": round(score, 6),
    }


def observe(sample):
    s = DATA["examples"][sample]
    original = frame(s, BASELINE)
    return original, find_flip(s) if original["prediction"] == s.motif else None


def preview(sample):
    original, changed = observe(sample)
    return {"original": original, "changed": frame(changed, BASELINE) if changed else None}


def vectors():
    return [
        {
            "id": s.id,
            "values": s.shape.tolist(),
            "metadata": {"motif": s.motif, "yarn": s.yarn, "trim": s.trim},
        }
        for s in POOL.values()
    ]


def local_query(vector, filters, k):
    eligible = [s for s in POOL.values() if matches(s, filters)]
    return [s.id for s in sorted(eligible, key=lambda s: -float(s.shape @ vector))[:k]]


def matches(s, filters):
    return all(getattr(s, key) == value for key, value in filters.items())


def valid_matches(ids, filters):
    """Check a complete retrieval against the local pool and requested filters."""
    return (
        isinstance(ids, list)
        and len(ids) == K
        and all(isinstance(i, str) and i in POOL and matches(POOL[i], filters) for i in ids)
        and len(set(ids)) == K
    )


def find_flip(s):
    choices = []
    for yarn, trim in product(YARNS, TRIMS):
        edits = int(s.yarn != yarn) + int(s.trim != trim)
        if edits:
            other = replace(s, yarn=yarn, trim=trim)
            label, score = predict(other, BASELINE)
            if label != s.motif:
                choices.append((edits, -score, other))
    return min(choices, key=lambda t: t[:2])[2] if choices else None


def score(models, split):
    cases = DATA[split]
    scores = {
        name: {
            motif: sum(predict(s, w)[0] == motif for s in cases if s.motif == motif)
            for motif in MOTIFS
        }
        for name, w in models.items()
    }
    return dict(
        total=len(cases), by_motif=scores, **{key: sum(row.values()) for key, row in scores.items()}
    )


def fit_models(ids, sample):
    control = random.Random(SEED + sample).sample(list(POOL.values()), K)
    return {
        "baseline": BASELINE,
        "random": train((*DATA["train"], *control)),
        "matched": train((*DATA["train"], *(POOL[i] for i in ids))),
    }


def run(sample, query=None):
    if type(sample) is not int or not 0 <= sample < 4:
        raise ValueError("Unknown sample")
    s = DATA["examples"][sample]
    original, changed = observe(sample)
    receipt = {
        "version": 1,
        "mode": "offline" if query is None else "live",
        "sample": sample,
        "original": original,
        "changed": None,
        "repaired": None,
        "scores": None,
        "retrieval": {"source": "none", "ids": []},
    }
    if original["prediction"] != s.motif:
        return dict(
            receipt,
            status="baseline_error",
            reason="Already misclassified. Flagged for review before testing a shortcut.",
        )
    if not changed:
        return dict(
            receipt,
            status="no_flip",
            reason="No prediction change across the three available yarn and trim edits.",
        )
    filters = {"motif": s.motif, "yarn": changed.yarn}
    ids = (query or local_query)(s.shape.tolist(), filters, K)
    if not valid_matches(ids, filters):
        raise InvalidMatch("Unverified retrieval")
    models = fit_models(ids, sample)
    scores = score(models, "validation")
    repaired = frame(changed, models["matched"])
    groups = scores["by_motif"]
    if repaired["prediction"] != s.motif or predict(s, models["matched"])[0] != s.motif:
        reason = "The candidate failed to classify both colors correctly."
    elif scores["matched"] <= max(scores["random"], scores["baseline"]):
        reason = "The candidate did not beat both comparison models."
    elif any(groups["matched"][m] < groups["baseline"][m] for m in MOTIFS):
        reason = "Accuracy dropped for one motif."
    else:
        reason = ""
    return dict(
        receipt,
        changed=frame(changed, BASELINE),
        repaired=repaired,
        scores=scores,
        status="reject" if reason else "keep",
        reason=reason
        or "Both colors pass. The repair beats random examples without losing accuracy on either motif.",
        retrieval={"source": "offline" if query is None else "pinecone", "ids": ids},
    )
