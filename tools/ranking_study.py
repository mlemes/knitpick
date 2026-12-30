"""Frozen, offline-only matched ranking study. Run with ``python -m tools.ranking_study``."""

import json
import random
from collections import Counter
from itertools import groupby
from statistics import mean
from typing import TypedDict

import numpy as np

from knitpick import engine
from knitpick.model import predict, train
from knitpick.patterns import DATA, MOTIFS, TRIMS, YARNS, Swatch, draw, pooled

K = 8
EXPANSION_SEED = 1742
RANDOM_SEED = 1743
BOOTSTRAP_SEED = 1744
BLOCKS = 32
PARENTS_PER_BLOCK = 32
DRAW_ATTEMPTS = 1000
STYLE_OFFSETS = tuple((a, b) for a in (-1, 0, 1) for b in (-1, 0, 1) if (a, b) != (0, 0))
MIN_BLOCKS = 24
MIN_PER_MOTIF = 10
MIN_GAIN = 0.10
RANDOM_DRAWS = 32
BOOTSTRAPS = 10_000
LOWER_QUANTILE = 0.05 / 3
CONTROLS = ("random", "farthest", "diverse")
ARMS = ("nearest", *CONTROLS)
SWAPPED_YARN = dict(zip(MOTIFS, reversed(YARNS), strict=True))
OTHER_MOTIF = dict(zip(MOTIFS, reversed(MOTIFS), strict=True))


class BlockResult(TypedDict):
    block: int
    motif: str
    anchor_id: str
    eligible: int
    eligible_regressions: int
    eligible_regression_rate: float
    ceiling: float
    yield_by_arm: dict[str, float]
    diffs: dict[str, float]
    regression_ids: list[str]
    inspection_ids: dict[str, list[list[str]]]
    ties: dict[str, list[list[str]]]


class AnchorOutcome(TypedDict):
    block: int
    id: str
    motif: str
    rows: tuple[str, ...]
    yarn: str
    trim: str
    before: str
    after: str
    shape_only: str
    regressed: bool
    shape_only_recovered: bool


def _repairs():
    """Rebuild the two default fits without scoring their validation or audit cases."""
    rows: list[dict[str, object]] = []
    models: dict[str, np.ndarray] = {}
    fit_families = {s.rows for s in DATA["train"]}
    for sample in (0, 1):
        s = DATA["examples"][sample]
        original, changed = engine.observe(sample)
        if changed is None:
            status = "baseline_error" if original["prediction"] != s.motif else "no_flip"
            rows.append({"sample": sample, "motif": s.motif, "status": status, "ids": []})
            continue
        filters = {"motif": s.motif, "yarn": changed.yarn}
        ids = engine.local_query(s.shape.tolist(), filters, K)
        status = "insufficient_fit_ids"
        if len(set(ids)) == len(ids) == K:
            matches = [engine.POOL[i] for i in ids]
            models[s.motif] = train((*DATA["train"], *matches))
            fit_families.update(match.rows for match in matches)
            status = "fit"
        rows.append(
            {
                "sample": sample,
                "motif": s.motif,
                "swapped_yarn": changed.yarn,
                "ids": ids,
                "status": status,
            }
        )
    return rows, models, fit_families


def _screen_v1(models, fit_families, shape_model):
    """Screen the original pool as development evidence."""
    excluded = fit_families | {s.rows for s in DATA["examples"]}
    out = {}
    for motif, yarn in SWAPPED_YARN.items():
        eligible = [
            s
            for s in DATA["pool"]
            if s.motif == motif and s.yarn == yarn and s.rows not in excluded
        ]
        old, new = models.get(motif), models.get(OTHER_MOTIF[motif])
        regressions = None
        if old is not None and new is not None:
            regressions = sum(
                predict(s, old)[0] == motif and predict(s, new)[0] != motif for s in eligible
            )
        rate = regressions / len(eligible) if regressions is not None and eligible else None
        out[f"{motif}:{yarn}"] = {
            "eligible_families": len(eligible),
            "regressions": regressions,
            "rate": rate,
            "saturated_over_90_percent": rate > 0.90 if rate is not None else None,
            "shape_only_correct": sum(predict(s, shape_model)[0] == motif for s in eligible),
        }
    return out


def _style(rows, upper, lower):
    grid = np.array([list(r) for r in rows], dtype=np.uint8)
    result = np.zeros_like(grid)
    for y in range(24):
        shift = upper if y < 12 else lower
        for x in range(24):
            nx = x + shift
            if 0 <= nx < 24:
                result[y, nx] = grid[y, x]
    return tuple("".join(map(str, row.tolist())) for row in result)


def _expand():
    """Generate fixed styled blocks with a bounded rejection loop per slot."""
    rng = random.Random(EXPANSION_SEED)
    raw_seen = {s.rows for split in DATA.values() for s in split}
    embed_seen = {pooled(rows).tobytes() for rows in raw_seen}
    blocks: list[list[Swatch]] = []
    attempts = 0
    collisions = 0
    for bi in range(BLOCKS):
        motif = MOTIFS[bi % len(MOTIFS)]
        yarn = SWAPPED_YARN[motif]
        trim = TRIMS[(bi // len(MOTIFS)) % len(TRIMS)]
        block = []
        for pi in range(PARENTS_PER_BLOCK):
            style = STYLE_OFFSETS[(bi * PARENTS_PER_BLOCK + pi) % len(STYLE_OFFSETS)]
            for _ in range(DRAW_ATTEMPTS):
                attempts += 1
                rows = draw(motif, rng)
                styled = _style(rows, *style)
                embeddings = (pooled(rows).tobytes(), pooled(styled).tobytes())
                if (
                    rows in raw_seen
                    or styled in raw_seen
                    or any(embedding in embed_seen for embedding in embeddings)
                ):
                    collisions += 1
                    continue
                block.append(Swatch(f"x-{bi:02}-{pi:02}", motif, styled, yarn, trim))
                raw_seen.update((rows, styled))
                embed_seen.update(embeddings)
                break
            else:
                return blocks, {
                    "attempts": attempts,
                    "collisions": {"duplicate_raw_or_embedding": collisions},
                    "generation_failed": True,
                    "failed_slot": {"block": bi, "parent": pi, "motif": motif},
                }
        blocks.append(block)
    return blocks, {
        "attempts": attempts,
        "collisions": {"duplicate_raw_or_embedding": collisions},
        "generation_failed": False,
        "failed_slot": None,
    }


def _cosine(a, b):
    return float(np.dot(a.shape, b.shape))


def _select(anchor, probes, arm):
    if arm in ("nearest", "farthest"):
        similarities = {s.id: _cosine(anchor, s) for s in probes}
        direction = -1 if arm == "nearest" else 1
        ranked = sorted(probes, key=lambda s: (direction * similarities[s.id], s.id))
        ties = []
        for _, group in groupby(ranked, key=lambda s: similarities[s.id]):
            ids = [s.id for s in group]
            if len(ids) > 1:
                ties.append(ids)
        return ranked[:K], ties

    selected = [min(probes, key=lambda s: s.id)]
    remaining = {s.id: s for s in probes if s.id != selected[0].id}
    ties = []
    while len(selected) < K:
        distances = {s.id: min(1 - _cosine(s, q) for q in selected) for s in remaining.values()}
        best = max(distances.values())
        ids = sorted(sid for sid, distance in distances.items() if distance == best)
        if len(ids) > 1:
            ties.append(ids)
        selected.append(remaining.pop(ids[0]))
    return selected, ties


def _bootstrap(block_diffs):
    means = {
        arm: mean(row["diffs"][arm] for row in block_diffs) if block_diffs else None
        for arm in CONTROLS
    }
    if not block_diffs:
        return means, dict.fromkeys(CONTROLS)

    rng = np.random.default_rng(BOOTSTRAP_SEED)
    sample_sums = np.zeros((BOOTSTRAPS, len(CONTROLS)))
    for motif in MOTIFS:
        rows = [row["diffs"] for row in block_diffs if row["motif"] == motif]
        if rows:
            values = np.array([[d[arm] for arm in CONTROLS] for d in rows])
            indices = rng.integers(0, len(rows), size=(BOOTSTRAPS, len(rows)))
            sample_sums += values[indices].sum(axis=1)
    bounds = np.quantile(sample_sums / len(block_diffs), LOWER_QUANTILE, axis=0)
    return means, {arm: float(bound) for arm, bound in zip(CONTROLS, bounds, strict=True)}


def _study(models, blocks, shape_model):
    rng = random.Random(RANDOM_SEED)
    block_rows: list[BlockResult] = []
    anchor_outcomes: list[AnchorOutcome] = []
    for bi, block in enumerate(blocks):
        anchor, *probes = block
        motif = anchor.motif
        old, new = models[motif], models[OTHER_MOTIF[motif]]
        before = predict(anchor, old)[0]
        after = predict(anchor, new)[0]
        shape_only = predict(anchor, shape_model)[0]
        regressed = before == motif and after != motif
        anchor_outcomes.append(
            {
                "block": bi,
                "id": anchor.id,
                "motif": motif,
                "rows": anchor.rows,
                "yarn": anchor.yarn,
                "trim": anchor.trim,
                "before": before,
                "after": after,
                "shape_only": shape_only,
                "regressed": regressed,
                "shape_only_recovered": regressed and shape_only == motif,
            }
        )
        if not regressed:
            continue

        regressions = {
            s.id for s in probes if predict(s, old)[0] == motif and predict(s, new)[0] != motif
        }
        scores: dict[str, float] = {}
        inspection_ids: dict[str, list[list[str]]] = {}
        ties: dict[str, list[list[str]]] = {}
        for arm in ARMS:
            if arm == "random":
                draws = [rng.sample(probes, K) for _ in range(RANDOM_DRAWS)]
                ties[arm] = []
            else:
                selected, ties[arm] = _select(anchor, probes, arm)
                draws = [selected]
            ids = [[s.id for s in selection] for selection in draws]
            scores[arm] = mean(len(regressions.intersection(selection)) / K for selection in ids)
            inspection_ids[arm] = ids

        block_rows.append(
            {
                "block": bi,
                "motif": motif,
                "anchor_id": anchor.id,
                "eligible": len(probes),
                "eligible_regressions": len(regressions),
                "eligible_regression_rate": len(regressions) / len(probes),
                "ceiling": min(K, len(regressions)) / K,
                "yield_by_arm": scores,
                "diffs": {a: scores["nearest"] - scores[a] for a in CONTROLS},
                "regression_ids": sorted(regressions),
                "inspection_ids": inspection_ids,
                "ties": ties,
            }
        )
    return block_rows, anchor_outcomes


def _summarize_blocks(rows: list[BlockResult]):
    eligible = sum(row["eligible"] for row in rows)
    regressions = sum(row["eligible_regressions"] for row in rows)
    return {
        "arms": {
            arm: float(mean(row["yield_by_arm"][arm] for row in rows)) if rows else 0.0
            for arm in ARMS
        },
        "eligible_families": eligible,
        "eligible_regressions": regressions,
        "eligible_regression_rate": regressions / eligible if eligible else None,
        "perfect_selection_ceiling": mean(row["ceiling"] for row in rows) if rows else None,
    }


def run():
    fits, models, fit_families = _repairs()
    shape_model = train(DATA["train"], shape_only=True)
    models_ready = all(motif in models for motif in MOTIFS)
    v1 = {
        "model_fit_ids": fits,
        "original_training_ids": [s.id for s in DATA["train"]],
        "screen": _screen_v1(models, fit_families, shape_model),
        "expansion_allowed": models_ready,
        "note": "Development screen only. The original pool cannot supply 24 disjoint blocks.",
    }

    parents: list[list[Swatch]] = []
    generation = None
    if models_ready:
        parents, generation = _expand()
    expanded = (
        generation is not None and not generation["generation_failed"] and len(parents) == BLOCKS
    )
    attempted = len(parents) + int(generation is not None and bool(generation["generation_failed"]))
    block_rows, anchor_outcomes = _study(models, parents if expanded else [], shape_model)
    means, lower = _bootstrap(block_rows)

    attempted_by_motif = Counter(MOTIFS[bi % len(MOTIFS)] for bi in range(attempted))
    by_motif = {}
    for motif in MOTIFS:
        rows = [row for row in block_rows if row["motif"] == motif]
        by_motif[motif] = {
            "attempted_blocks": attempted_by_motif[motif],
            "qualified_blocks": len(rows),
            **_summarize_blocks(rows),
            "paired_nearest_minus_control": {
                arm: mean(row["diffs"][arm] for row in rows) if rows else None for arm in CONTROLS
            },
        }

    adverse = [row for row in anchor_outcomes if row["regressed"]]
    recovered = [row["id"] for row in adverse if row["shape_only_recovered"]]
    shape_test = [s for block in parents for s in block] if expanded else []
    shape_correct = sum(predict(s, shape_model)[0] == s.motif for s in shape_test)
    checks = {
        "repairs_fitted": models_ready,
        "generation_complete": expanded,
        "minimum_qualifying_blocks": len(block_rows) >= MIN_BLOCKS,
        "minimum_qualifying_blocks_by_motif": all(
            sum(row["motif"] == motif for row in block_rows) >= MIN_PER_MOTIF for motif in MOTIFS
        ),
        "adverse_case_observed": bool(adverse),
        "shape_only_recovery_verified": bool(recovered),
    }
    paired = {}
    for arm in CONTROLS:
        gain, bound = means[arm], lower[arm]
        checks[f"minimum_gain_vs_{arm}"] = gain is not None and gain >= MIN_GAIN
        checks[f"positive_lower_bound_vs_{arm}"] = bound is not None and bound > 0
        paired[arm] = {"mean": gain, "simultaneous_lower_95": bound}

    eligible = sum(row["eligible"] for row in block_rows)
    return {
        "version": 1,
        "mode": "offline",
        "v1": v1,
        "expanded": expanded,
        "generation": generation,
        "fit_family_count": len(fit_families),
        "expansion_styles": [list(style) for style in STYLE_OFFSETS],
        "blocks": len(block_rows),
        "attempted_blocks": attempted,
        "by_motif": by_motif,
        "candidate_denominator": PARENTS_PER_BLOCK - 1,
        **_summarize_blocks(block_rows),
        "paired_nearest_minus_control": paired,
        "block_evidence": block_rows,
        "anchor_outcomes": anchor_outcomes,
        "adverse_case": {
            "observed": bool(adverse),
            "confirmed_anchor_blocks": len(adverse),
            "anchor_ids": [row["id"] for row in adverse],
        },
        "shape_only": {
            "correct": shape_correct,
            "total": len(shape_test),
            "rate": shape_correct / len(shape_test) if shape_test else None,
            "verified_recovery": bool(recovered),
            "recovered_anchor_ids": recovered,
        },
        "inspection_costs": {
            "eight_per_arm_per_qualified_block": K,
            "random_evaluations_per_qualified_block": K * RANDOM_DRAWS,
            "exhaustive_scored_families": eligible,
        },
        "controls": {
            "expansion_seed": EXPANSION_SEED,
            "random_seed": RANDOM_SEED,
            "random_draws_per_block": RANDOM_DRAWS,
            "bootstrap_seed": BOOTSTRAP_SEED,
            "bootstrap_replicates": BOOTSTRAPS,
            "adjusted_lower_quantile": LOWER_QUANTILE,
        },
        "checks": checks,
        "decision": "trial" if all(checks.values()) else "cut",
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
