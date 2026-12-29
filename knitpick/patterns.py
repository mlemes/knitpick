"""Original 24-stitch designs. A family is one silhouette in every colorway."""

import random
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

MOTIFS = ("reindeer", "tree")
YARNS = ("red", "green")
TRIMS = ("light", "dark")
SEED = 1741


@dataclass(frozen=True)
class Swatch:
    id: str
    motif: str
    rows: tuple[str, ...]
    yarn: str
    trim: str

    @property
    def shape(self):
        return pooled(self.rows)


@lru_cache(maxsize=512)
def pooled(rows):
    pixels = np.array([list(row) for row in rows], dtype=float)
    grid = pixels.reshape(8, 3, 8, 3).mean(axis=(1, 3)).ravel()
    return grid / np.linalg.norm(grid)


def draw(motif, rng):
    a = np.zeros((24, 24), dtype=int)
    offset = rng.choice([-1, 0, 1])
    middle = 12 + offset

    def band(y, start, end):
        a[y, middle + start : middle + end] = 1

    if motif == "reindeer":
        # Stag head, mirrored branched antlers, pointed ears, eyes and muzzle.
        span = rng.randint(5, 7)
        height = rng.randint(1, 3)
        fork = rng.randint(3, 5)
        reach = rng.randint(1, 3)
        for y in range(height, 7):
            band(y, span, span + 2)
        band(fork, span + 1, span + reach + 1)
        band(fork - 1, span + reach, span + reach + 1)
        band(6, span - 3, span + 2)
        band(5, span - 3, span - 2)
        band(4, span - 3, span - 2)
        band(7, 3, span + 1)
        band(8, 3, 5)
        ear = rng.randint(8, 10)
        band(9, 7, ear + 1)
        band(10, 5, ear + 1)
        band(11, 5, ear)
        band(12, 5, 7)
        width = rng.randint(5, 6)
        for y, w in enumerate([4, 5, width, width, width, width, 5, 5, 4, 4, 4, 3, 2], 9):
            band(y, 0, w)
        eye = rng.randint(2, 3)
        a[13:15, middle + eye] = 0
        a[18:20, middle : middle + rng.randint(1, 2)] = 0
        a[:, middle - 11 : middle] = a[:, middle : middle + 11][:, ::-1]
    else:
        tip = rng.choice([1, 2])
        for y, w in enumerate([1, 2, 1], tip):
            band(y, -w, w)
        for start, end, width in [
            (5, 10, rng.randint(4, 6)),
            (10, 15, rng.randint(6, 8)),
            (15, 20, rng.randint(8, 10)),
        ]:
            for y in range(start, end):
                w = width - (end - y - 1)
                band(y, -w, w)
            x = rng.randint(1, width - 2) * rng.choice([-1, 1])
            a[end - 2, middle + x] = 0
        trunk = rng.randint(1, 2)
        a[20:23, middle - trunk : middle + trunk] = 1
    return tuple("".join(map(str, row)) for row in a)


def generate():
    rng = random.Random(SEED)
    seen = set()
    shapes = set()
    splits = {}
    for split, count in [
        ("train", 12),
        ("pool", 96),
        ("examples", 2),
        ("validation", 24),
        ("audit", 24),
    ]:
        samples = []
        for n in range(count):
            for label, motif in enumerate(MOTIFS):
                for _ in range(1000):
                    rows = draw(motif, rng)
                    shape = pooled(rows).tobytes()
                    if rows not in seen and shape not in shapes:
                        break
                else:
                    raise RuntimeError("Ran out of unique patterns")
                seen.add(rows)
                shapes.add(shape)
                # The lab deliberately simulates a training set collected from two color catalogs.
                colors = [label] if split == "train" else [label ^ (n % 2)]
                if split in ("audit", "validation"):
                    colors = [0, 1]
                for color in colors:
                    samples.append(
                        Swatch(
                            f"{split}-{label}-{n:03}-{color}",
                            motif,
                            rows,
                            YARNS[color],
                            TRIMS[(n // 2) % 2],
                        )
                    )
        splits[split] = tuple(samples)
    return splits


DATA = generate()
