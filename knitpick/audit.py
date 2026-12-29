"""Evaluate the frozen policy on a separate set and check sensitivity to random draws."""

import json
import random
from statistics import median

from . import engine
from .model import train
from .patterns import DATA, SEED


def audit():
    rows = []
    shape_only = train(DATA["train"], shape_only=True)
    shape_score = engine.score({"shape": shape_only}, "audit")["shape"]
    for sample in (0, 1):
        run = engine.run(sample)
        models = engine.fit_models(run["retrieval"]["ids"], sample)
        report = engine.score(models, "audit")
        rows.append(
            {"sample": sample, "status": run["status"], "shape_only": shape_score, **report}
        )
    controls = {}
    for offset in range(32):
        control = random.Random(SEED + offset).sample(list(engine.POOL.values()), engine.K)
        controls[str(offset)] = train((*DATA["train"], *control))
    scores = engine.score(controls, "audit")
    counts = [scores[k] for k in controls]
    return {
        "results": rows,
        "random_32": {"min": min(counts), "median": median(counts), "max": max(counts)},
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))
