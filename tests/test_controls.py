"""Regression checks for filtered controls and local receipt replay."""

import copy
import random
import unittest
from statistics import median

from knitpick import audit, engine, model, verify
from knitpick.patterns import DATA, SEED


def control_summary(pool):
    counts = []
    for offset in range(32):
        draw = random.Random(SEED + offset).sample(pool, engine.K)
        weights = model.train((*DATA["train"], *draw))
        counts.append(sum(model.predict(s, weights)[0] == s.motif for s in DATA["audit"]))
    return {"min": min(counts), "median": median(counts), "max": max(counts)}


class ControlTests(unittest.TestCase):
    def test_audit_filtered_and_whole_pool_controls(self):
        report = audit.audit()
        self.assertEqual(report["random_32"], control_summary(list(DATA["pool"])))
        self.assertEqual(len(report["results"]), 2)
        for sample, row in enumerate(report["results"]):
            with self.subTest(sample=sample):
                self.assertEqual(row["sample"], sample)
                self.assertEqual((row["matched"], row["total"]), (72, 96))
                swatch = DATA["examples"][sample]
                changed = engine.find_flip(swatch)
                eligible = [
                    s for s in DATA["pool"] if s.motif == swatch.motif and s.yarn == changed.yarn
                ]
                self.assertEqual(row["filtered_random_32"], control_summary(eligible))

    def live_receipt(self):
        swatch = DATA["examples"][0]
        changed = engine.find_flip(swatch)
        eligible = [
            s.id for s in DATA["pool"] if s.motif == swatch.motif and s.yarn == changed.yarn
        ]
        local = engine.run(0)["retrieval"]["ids"]
        alternate = list(reversed(eligible))[: engine.K]
        self.assertNotEqual(set(alternate), set(local))
        return engine.run(0, query=lambda vector, filters, k: alternate.copy())

    def test_live_replays_recorded_eligible_ids(self):
        receipt = self.live_receipt()
        self.assertEqual(verify.verify(receipt), receipt)

    def test_live_rejects_tampering_and_bad_ids(self):
        receipt = self.live_receipt()
        ids = receipt["retrieval"]["ids"]
        swatch = DATA["examples"][0]
        changed = engine.find_flip(swatch)
        eligible = [
            s.id for s in DATA["pool"] if s.motif == swatch.motif and s.yarn == changed.yarn
        ]
        wrong = next(
            s.id for s in DATA["pool"] if s.motif != swatch.motif or s.yarn != changed.yarn
        )
        edits = []
        scored = copy.deepcopy(receipt)
        scored["scores"]["matched"] += 1
        edits.append(scored)
        for replacement in (next(i for i in eligible if i not in ids), "unknown", wrong, ids[0]):
            edited = copy.deepcopy(receipt)
            edited["retrieval"]["ids"][-1] = replacement
            edits.append(edited)
        for edited in edits:
            with self.subTest(retrieval=edited["retrieval"]), self.assertRaises(ValueError):
                verify.verify(edited)

    def test_offline_receipts_remain_strict(self):
        receipt = engine.run(0)
        self.assertEqual(verify.verify(receipt), receipt)
        edited = copy.deepcopy(receipt)
        edited["retrieval"]["ids"] = self.live_receipt()["retrieval"]["ids"]
        with self.assertRaises(ValueError):
            verify.verify(edited)


if __name__ == "__main__":
    unittest.main()
