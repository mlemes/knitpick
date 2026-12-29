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
        # These are the same filters used for this sample's retrieved examples.
        filters = {"motif": run["changed"]["motif"], "yarn": run["changed"]["yarn"]}
        eligible = [swatch for swatch in engine.POOL.values() if engine.matches(swatch, filters)]
        rows.append(
            {
                "sample": sample,
                "status": run["status"],
                "shape_only": shape_score,
                "filtered_random_32": random_draws(eligible),
                **report,
            }
        )
    return {"results": rows, "random_32": random_draws(list(engine.POOL.values()))}


def random_draws(pool):
    controls = {}
    for offset in range(32):
        draw = random.Random(SEED + offset).sample(pool, engine.K)
        controls[str(offset)] = train((*DATA["train"], *draw))
    scores = engine.score(controls, "audit")
    counts = [scores[key] for key in controls]
    return {"min": min(counts), "median": median(counts), "max": max(counts)}


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))
