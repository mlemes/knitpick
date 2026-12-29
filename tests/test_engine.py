"""Tests of the local classifier, data splits, and repair decisions."""

import random
import unittest
from unittest.mock import patch

import numpy as np

from knitpick import engine, model
from knitpick.patterns import DATA, MOTIFS, SEED


class EngineTests(unittest.TestCase):
    def test_data_splits_are_disjoint_by_rows_and_embedding(self):
        # Examples are the discovery set; pool is the retrieval set. Validation
        # and audit intentionally contain two colorways of each silhouette.
        splits = ("train", "pool", "examples", "validation", "audit")
        for attribute in (lambda s: s.rows, lambda s: s.shape.tobytes()):
            seen = {}
            for split in splits:
                keys = {attribute(s) for s in DATA[split]}
                self.assertTrue(keys, split)
                for other, other_keys in seen.items():
                    self.assertFalse(keys & other_keys, (split, other))
                seen[split] = keys

    def test_retrieval_and_retraining_use_selected_records(self):
        sample = 0
        swatch = DATA["examples"][sample]
        changed = engine.find_flip(swatch)
        self.assertIsNotNone(changed)
        filters = {"motif": swatch.motif, "yarn": changed.yarn}
        ids = engine.local_query(swatch.shape, filters, engine.K)
        self.assertEqual(len(ids), engine.K)
        self.assertEqual(len(set(ids)), engine.K)
        self.assertTrue(all(engine.matches(engine.POOL[i], filters) for i in ids))
        similarities = [float(engine.POOL[i].shape @ swatch.shape) for i in ids]
        self.assertEqual(similarities, sorted(similarities, reverse=True))
        eligible = [s for s in engine.POOL.values() if engine.matches(s, filters)]
        self.assertGreaterEqual(
            similarities[-1],
            max(float(s.shape @ swatch.shape) for s in eligible if s.id not in ids),
        )

        models = engine.fit_models(ids, sample)
        control = random.Random(SEED + sample).sample(list(engine.POOL.values()), engine.K)
        np.testing.assert_allclose(models["baseline"], model.train(DATA["train"]))
        np.testing.assert_allclose(
            models["matched"], model.train((*DATA["train"], *(engine.POOL[i] for i in ids)))
        )
        np.testing.assert_allclose(models["random"], model.train((*DATA["train"], *control)))
        self.assertFalse(np.allclose(models["matched"], models["baseline"]))
        self.assertFalse(np.allclose(models["matched"], models["random"]))

    def test_validation_repair_beats_both_comparisons_without_motif_loss(self):
        receipt = engine.run(0)
        self.assertEqual(receipt["status"], "keep")
        self.assertNotEqual(receipt["changed"]["prediction"], receipt["original"]["motif"])
        self.assertEqual(receipt["repaired"]["prediction"], receipt["original"]["motif"])
        ids = receipt["retrieval"]["ids"]
        models = engine.fit_models(ids, 0)
        self.assertEqual(
            model.predict(DATA["examples"][0], models["matched"])[0], receipt["original"]["motif"]
        )
        scores = receipt["scores"]
        self.assertEqual(scores, engine.score(models, "validation"))
        self.assertEqual(scores["total"], len(DATA["validation"]))
        self.assertGreater(scores["matched"], max(scores["baseline"], scores["random"]))
        for motif in MOTIFS:
            self.assertGreaterEqual(
                scores["by_motif"]["matched"][motif], scores["by_motif"]["baseline"][motif]
            )

    def test_tied_random_score_rejects_candidate(self):
        real_score = engine.score

        def tied_score(models, split):
            result = real_score(models, split)
            result["random"] = result["matched"]
            return result

        with patch.object(engine, "score", side_effect=tied_score):
            receipt = engine.run(0)
        self.assertEqual(receipt["repaired"]["prediction"], receipt["original"]["motif"])
        self.assertEqual(receipt["status"], "reject")
        self.assertEqual(receipt["reason"], "The candidate did not beat both comparison models.")

    def test_failed_correction_is_rejected(self):
        def no_repair(ids, sample):
            return {name: engine.BASELINE for name in ("baseline", "random", "matched")}

        with patch.object(engine, "fit_models", side_effect=no_repair):
            receipt = engine.run(0)
        self.assertEqual(receipt["status"], "reject")
        self.assertNotEqual(receipt["repaired"]["prediction"], receipt["original"]["motif"])
        self.assertEqual(
            receipt["reason"], "The candidate failed to classify both colors correctly."
        )

    def test_baseline_error_stops_before_retrieval(self):
        self.assertNotEqual(engine.preview(2)["original"]["prediction"], DATA["examples"][2].motif)

        def query(*args):
            self.fail("retrieval should not run for a baseline error")

        receipt = engine.run(2, query=query)
        self.assertEqual(receipt["status"], "baseline_error")
        self.assertIsNone(receipt["changed"])
        self.assertIsNone(receipt["scores"])
        self.assertEqual(receipt["retrieval"], {"source": "none", "ids": []})

    def test_malformed_live_ids_fail_closed(self):
        swatch = DATA["examples"][0]
        changed = engine.find_flip(swatch)
        filters = {"motif": swatch.motif, "yarn": changed.yarn}
        valid = engine.local_query(swatch.shape, filters, engine.K)
        wrong_filter = next(s.id for s in engine.POOL.values() if not engine.matches(s, filters))
        for ids in (
            None,
            tuple(valid),
            valid[:-1],
            valid + [valid[0]],
            valid[:-1] + [valid[0]],
            valid[:-1] + ["unknown"],
            valid[:-1] + [wrong_filter],
            valid[:-1] + [42],
        ):
            with self.subTest(ids=ids), patch.object(engine, "fit_models") as fit:
                with self.assertRaisesRegex(ValueError, "Unverified retrieval"):
                    engine.run(0, query=lambda vector, filters, k, result=ids: result)
                fit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
