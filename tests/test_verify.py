import unittest

from knitpick import engine
from knitpick.verify import verify


class VerifyTest(unittest.TestCase):
    def test_recompute_or_reject(self):
        for sample in range(4):
            receipt = engine.run(sample)
            self.assertEqual(verify(receipt), receipt)
        receipt = engine.run(0)
        for key, value in [
            ("sample", True),
            ("status", "reject"),
            ("scores", {}),
            ("retrieval", {"source": "pinecone", "ids": []}),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify(dict(receipt, **{key: value}))

    def test_held_baseline_error(self):
        self.assertIsNone(verify(engine.run(2))["changed"])
