"""Deterministic binary logistic regression with full-batch gradient descent."""

import numpy as np


def features(swatch):
    return np.r_[
        swatch.shape,
        1.0 if swatch.yarn == "red" else -1.0,
        0.25 if swatch.trim == "light" else -0.25,
        1.0,
    ]


def train(records, *, shape_only=False):
    x = np.stack([features(s) for s in records])
    if shape_only:
        x[:, -3:-1] = 0  # exclude yarn and trim from the independent comparison
    labels = np.array([s.motif == "reindeer" for s in records], dtype=float)
    weights = np.zeros(x.shape[1])
    for _ in range(240):
        p = 1 / (1 + np.exp(-(x @ weights)))
        grad = x.T @ (p - labels) / len(x)
        grad[:-1] += 0.03 * weights[:-1]
        weights -= 0.6 * grad
    return weights


def predict(swatch, weights):
    p = float(1 / (1 + np.exp(-features(swatch) @ weights)))
    return ("reindeer", p) if p >= 0.5 else ("tree", 1 - p)
