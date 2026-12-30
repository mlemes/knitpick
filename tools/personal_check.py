"""Build a reproducible, offline issue-routing regression fixture."""

import json
import re
import sys
from collections import Counter, defaultdict
from math import log
from pathlib import Path

SHARED_TRAIN = [
    ("refund card charge", "billing"),
    ("payment failed card", "billing"),
    ("reset password login account", "access"),
    ("two factor sign in", "access"),
    ("locked account password", "access"),
    ("login code expired", "access"),
    ("app crash startup error", "bug"),
    ("page freezes loading", "bug"),
    ("broken button screen", "bug"),
    ("error after update", "bug"),
]
OLD_BILLING = ["invoice payment receipt", "subscription invoice total"]
# A refreshed billing batch inherited the access label from the account portal queue.
# Reassign the batch by ticket subject, using only the training tickets.
REFRESHED_BILLING = ["download annual invoice", "invoice missing tax number"]

CASES = [
    ("bill-invoice", "invoice copy please", "billing"),
    ("bill-refund", "refund for card", "billing"),
    ("access-login", "login password help", "access"),
    ("access-code", "sign in code expired", "access"),
    ("bug-crash", "app crash on startup", "bug"),
    ("bug-freeze", "settings page freezes while loading", "bug"),
]


def train(examples):
    vocab = set()
    counts: defaultdict[str, Counter[str]] = defaultdict(Counter)
    totals: Counter[str] = Counter()
    for text, label in examples:
        words = re.findall(r"[a-z]+", text.lower())
        vocab.update(words)
        counts[label].update(words)
        totals[label] += len(words)
    labels = sorted(totals)
    return labels, counts, totals, vocab


def predict(model, text):
    labels, counts, totals, vocab = model
    words = re.findall(r"[a-z]+", text.lower())
    # Multinomial naive Bayes with add-one smoothing, trained only on local examples.
    return max(
        labels,
        key=lambda label: sum(
            log((counts[label][word] + 1) / (totals[label] + len(vocab))) for word in words
        ),
    )


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: python -m tools.personal_check DIR")
    out = Path(sys.argv[1])
    old_train = SHARED_TRAIN + [(text, "billing") for text in OLD_BILLING]
    new_train = SHARED_TRAIN + [(text, "access") for text in REFRESHED_BILLING]
    fixed_train = SHARED_TRAIN + [(text, "billing") for text in REFRESHED_BILLING]
    held_out = {text for _, text, _ in CASES}
    assert len(held_out) == len(CASES)
    training_sets = (old_train, new_train, fixed_train)
    for examples in training_sets:
        utterances = {text for text, _ in examples}
        assert len(utterances) == len(examples)
        assert utterances.isdisjoint(held_out)

    models = [train(data) for data in training_sets]
    manifest = []
    predictions: list[list[dict[str, str]]] = [[], [], []]
    for case_id, text, expected in CASES:
        manifest.append({"id": case_id, "pair": case_id.split("-")[0], "expected": expected})
        for idx, model in enumerate(models):
            predictions[idx].append(
                {
                    "id": case_id,
                    "model": ("router-v1", "router-v2", "router-v3")[idx],
                    "label": predict(model, text),
                }
            )
    out.mkdir(parents=True, exist_ok=False)
    (out / "manifest.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in manifest), encoding="utf-8"
    )
    for name, rows in zip(("old.jsonl", "new.jsonl", "fixed.jsonl"), predictions):
        (out / name).write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    print(
        "Model: stdlib multinomial naive Bayes, add-one smoothing; trained on the synthetic examples in this script."
    )
    print("Provenance: generated issue-routing phrases, no external data; Python stdlib only.")
    print(
        "Versions: router-v1 uses the original batch, router-v2 refreshes it with the wrong "
        "queue label, and router-v3 corrects the training labels."
    )
    print(
        "Limits: six synthetic held-out cases illustrate the workflow. The fixture measures "
        "neither calibration nor production performance."
    )
    for label, filename in (("old", "old.jsonl"), ("new", "new.jsonl"), ("fixed", "fixed.jsonl")):
        print(f"{label}: {filename}")
    print(
        f"Compare: python -m knitpick.verify {out / 'manifest.jsonl'} --compare {out / 'old.jsonl'} {out / 'new.jsonl'}"
    )
    print(
        f"Recover: python -m knitpick.verify {out / 'manifest.jsonl'} --compare {out / 'new.jsonl'} {out / 'fixed.jsonl'}"
    )


if __name__ == "__main__":
    main()
