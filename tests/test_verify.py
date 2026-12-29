import json
import re
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from knitpick import engine
from knitpick.model import predict, train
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


class VerifyCLITest(unittest.TestCase):
    """Exercise the public command against real, independently evaluated pairs."""

    @staticmethod
    def cli(path, *options):
        return subprocess.run(
            [sys.executable, "-B", "-m", "knitpick.verify", str(path), *options],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_models_evaluate_both_motifs(self):
        with tempfile.TemporaryDirectory() as directory:
            for sample in (0, 1):
                path = Path("docs/example.json") if sample == 0 else Path(directory) / "tree.json"
                if sample:
                    path.write_text(json.dumps(engine.run(sample)))
                receipt = json.loads(path.read_text())
                original = engine.DATA["examples"][sample]
                changed = replace(
                    original, yarn=receipt["changed"]["yarn"], trim=receipt["changed"]["trim"]
                )
                models = {
                    "baseline": engine.BASELINE,
                    "shape-only": train(engine.DATA["train"], shape_only=True),
                    "retrained": engine.fit_models(receipt["retrieval"]["ids"], sample)["matched"],
                }
                for name, model in models.items():
                    with self.subTest(sample=sample, model=name):
                        predictions = [predict(s, model) for s in (original, changed)]
                        result = self.cli(path, "--model", name)
                        self.assertEqual(
                            result.returncode,
                            1 if name == "baseline" else 0,
                            result.stderr + result.stdout,
                        )
                        self.assertEqual(
                            re.findall(r"(tree|reindeer) (\d+%)", result.stdout),
                            [(label, f"{score:.0%}") for label, score in predictions],
                        )

    def test_supplied_labels_still_check_the_pair(self):
        path = Path("docs/example.json")
        self.assertEqual(self.cli(path, "--predictions", "reindeer", "reindeer").returncode, 0)
        self.assertEqual(self.cli(path, "--predictions", "reindeer", "tree").returncode, 1)

    def test_model_rejects_invalid_receipts_and_options(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "receipt.json"
            cases = [
                (engine.run(2), ("--model", "baseline")),
                (dict(engine.run(0), status="tampered"), ("--model", "baseline")),
                (engine.run(0), ("--model", "baseline", "--predictions", "tree", "tree")),
                (engine.run(0), ("--model", "unknown")),
            ]
            for receipt, options in cases:
                with self.subTest(options=options, status=receipt["status"]):
                    path.write_text(json.dumps(receipt))
                    self.assertEqual(self.cli(path, *options).returncode, 2)
            path.write_text("{broken")
            self.assertEqual(self.cli(path, "--model", "baseline").returncode, 2)
            self.assertEqual(
                self.cli(Path(directory) / "missing.json", "--model", "baseline").returncode, 2
            )
