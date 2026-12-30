"""Behavioral contracts for v2 reviews and their session-owned HTTP state."""

import copy
import importlib
import unittest

from knitpick import engine


class ReviewTests(unittest.TestCase):
    def review(self):
        return importlib.import_module("knitpick.review")

    def test_both_motifs_compare_real_swap_and_protected_cases(self):
        for sample, expected in ((0, "reindeer"), (1, "tree")):
            with self.subTest(sample=sample):
                receipt = self.review().compare(sample, "compare", None)
                self.assertEqual((receipt["version"], receipt["mode"]), (2, "offline"))
                self.assertEqual((receipt["sample"], receipt["action"]), (sample, "compare"))
                self.assertEqual(receipt["original"]["motif"], expected)
                self.assertEqual(receipt["original"]["rows"], receipt["changed"]["rows"])
                self.assertNotEqual(
                    receipt["original"]["prediction"], receipt["changed"]["prediction"]
                )
                self.assertTrue(
                    any(receipt["original"][k] != receipt["changed"][k] for k in ("yarn", "trim"))
                )
                self.assertEqual(
                    receipt["validation"],
                    {"before": 72, "after": 72, "total": 96, "gained": 24, "lost": 24},
                )
                self.assertEqual({c["sample"] for c in receipt["cases"]}, {0, 1})
                for c in receipt["cases"]:
                    self.assertEqual(c["expected"], ("reindeer", "tree")[c["sample"]])
                    self.assertEqual(len(c["before"]), 2)
                    self.assertEqual(len(c["after"]), 2)
                losses = sum(
                    b == c["expected"] and a != c["expected"]
                    for c in receipt["cases"]
                    for b, a in zip(c["before"], c["after"])
                )
                gains = sum(
                    b != c["expected"] and a == c["expected"]
                    for c in receipt["cases"]
                    for b, a in zip(c["before"], c["after"])
                )
                self.assertEqual((receipt["lost"], receipt["gained"]), (losses, gains))
                self.assertGreater(losses, 0)
                self.assertGreater(gains, 0)
                self.assertEqual(receipt["verdict"], "block")
                for name in ("reference", "challenger"):
                    self.assertEqual(receipt[name]["kind"], "repair")
                    self.assertEqual(len(set(receipt[name]["ids"])), 8)
                self.assertEqual(
                    {receipt["reference"]["sample"], receipt["challenger"]["sample"]}, {0, 1}
                )

    def test_shape_only_uses_no_queries_promotes_and_preserves_reference(self):
        review = self.review()
        first = review.compare(0, "compare", None)

        def forbidden(*args):
            self.fail("shape-only must not query")

        shape = review.compare(0, "shape-only", first, query=forbidden)
        self.assertEqual(shape["reference"], first["reference"])
        self.assertEqual(shape["challenger"]["kind"], "shape-only")
        self.assertEqual(shape["challenger"]["ids"], [])
        self.assertEqual((shape["lost"], shape["verdict"]), (0, "promote"))
        self.assertEqual(review.replay(shape), shape)
        again = review.compare(0, "compare", shape)
        self.assertEqual(again["reference"], shape["challenger"])

    def test_live_query_budget_and_saved_ids_replay(self):
        review = self.review()
        calls = []

        def query(vector, filters, k):
            calls.append((vector, filters, k))
            return engine.local_query(vector, filters, k)

        receipt = review.compare(1, "compare", None, query=query)
        self.assertEqual(receipt["mode"], "live")
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(call[2] == 8 for call in calls))
        self.assertEqual(review.replay(receipt), receipt)
        saved = {**receipt, "saved_at": "2026-01-01T00:00:00Z"}
        rebuilt = review.replay(saved)
        self.assertEqual({k: v for k, v in rebuilt.items() if k != "saved_at"}, receipt)

    def test_replay_rejects_tampering_and_invalid_inputs(self):
        review = self.review()
        receipt = review.compare(0, "compare", None)
        edits = []
        for path, value in [
            (("lost",), 999),
            (("verdict",), "promote"),
            (("validation", "before"), 73),
            (("cases", 0, "after", 0), "bogus"),
            (("reference", "ids", 0), "unknown"),
        ]:
            edited = copy.deepcopy(receipt)
            obj = edited
            for key in path[:-1]:
                obj = obj[key]
            obj[path[-1]] = value
            edits.append(edited)
        edits.extend([{}, None, {**receipt, "sample": True}, {**receipt, "session": "secret"}])
        for edited in edits:
            with self.subTest(edited=edited), self.assertRaises(ValueError):
                review.replay(edited)

    def test_baseline_errors_are_v1_non_reviews(self):
        review = self.review()
        for sample in (2, 3):
            result = review.compare(sample, "compare", None)
            self.assertEqual((result["version"], result["status"]), (1, "baseline_error"))
