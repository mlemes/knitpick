"""Black-box contract tests for the offline digit evaluation command."""

import hashlib
import importlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

TRAIN = "optdigits.tra"
TEST = "optdigits.tes"


def row(x, y, label):
    return ",".join(map(str, [x, y] + [0] * 62 + [label])) + "\n"


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class DigitCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.inputs = self.root / "input"
        self.inputs.mkdir()
        self.output = self.root / "output"

    def write_inputs(self, train, test):
        data = {TRAIN: train.encode(), TEST: test.encode()}
        for name, contents in data.items():
            (self.inputs / name).write_bytes(contents)
        return (
            {name: hashlib.sha256(contents).hexdigest() for name, contents in data.items()},
            {name: len(contents.splitlines()) for name, contents in data.items()},
        )

    def run_patched(self, train, test):
        hashes, counts = self.write_inputs(train, test)
        module = importlib.import_module("tools.digit_check")
        with patch.object(module, "HASHES", hashes), patch.object(module, "COUNTS", counts):
            try:
                return module.main([str(self.inputs), str(self.output)])
            except SystemExit as exc:
                return exc.code

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "-B", "-m", "tools.digit_check", *map(str, args)],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_predictions_pairing_and_comparison_cli(self):
        # At (1, 0), the first two neighbours are equidistant. Among the
        # nearest five, labels 1 and 2 have two votes each.
        train_points = [(0, 0, 2), (2, 0, 1), (4, 0, 1), (6, 0, 2), (8, 0, 3), (10, 0, 3)]
        test_points = [(1, 0, 0), (3, 1, 1), (5, 1, 0), (7, 1, 1), (9, 1, 0)]
        self.assertEqual(
            self.run_patched(
                "".join(row(*p) for p in train_points), "".join(row(*p) for p in test_points)
            ),
            0,
        )
        all_rows = read_jsonl(self.output / "all.jsonl")
        expected = []
        for index, (x, y, label) in enumerate(test_points, 1):
            nearest = sorted(
                range(len(train_points)),
                key=lambda i: ((x - train_points[i][0]) ** 2 + (y - train_points[i][1]) ** 2, i),
            )
            votes = [train_points[i][2] for i in nearest[:5]]
            winner = min(set(votes), key=lambda digit: (-votes.count(digit), digit))
            expected.append(
                {
                    "id": f"test-{index:04d}",
                    "expected": str(label),
                    "old": str(train_points[nearest[0]][2]),
                    "new": str(winner),
                }
            )
        self.assertEqual(all_rows, expected)
        self.assertEqual((all_rows[0]["old"], all_rows[0]["new"]), ("2", "1"))

        manifest = read_jsonl(self.output / "manifest.jsonl")
        old = read_jsonl(self.output / "old.jsonl")
        new = read_jsonl(self.output / "new.jsonl")
        paired = {r["id"]: r for r in manifest}
        self.assertEqual(set(paired), {"test-0001", "test-0002", "test-0003", "test-0004"})
        self.assertEqual(paired["test-0001"]["pair"], paired["test-0003"]["pair"])
        self.assertEqual(paired["test-0002"]["pair"], paired["test-0004"]["pair"])
        self.assertNotEqual(paired["test-0001"]["pair"], paired["test-0002"]["pair"])
        by_id = {r["id"]: r for r in all_rows}
        for record in manifest:
            self.assertEqual(record["expected"], by_id[record["id"]]["expected"])
        for records, model, key in ((old, "1nn", "old"), (new, "5nn", "new")):
            self.assertEqual({r["id"] for r in records}, set(paired))
            self.assertEqual(len(records), len(paired))
            for record in records:
                self.assertEqual(
                    record, {"id": record["id"], "model": model, "label": by_id[record["id"]][key]}
                )
        comparison = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "knitpick.verify",
                str(self.output / "manifest.jsonl"),
                "--compare",
                str(self.output / "old.jsonl"),
                str(self.output / "new.jsonl"),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(comparison.returncode, 0, comparison.stderr)
        self.assertIn("Regressions:", comparison.stdout)

    def test_duplicate_pixels_fail_closed(self):
        train = "".join(row(i, 0, i % 3) for i in range(5))
        for test in (row(0, 0, 9) + row(8, 1, 9), row(8, 1, 0) + row(8, 1, 1)):
            with self.subTest(test=test):
                self.assertEqual(self.run_patched(train, test), 2)
                self.assertFalse(self.output.exists())
        self.assertEqual(self.run_patched(train + row(0, 0, 9), row(8, 1, 0)), 2)
        self.assertFalse(self.output.exists())

    def test_invalid_schema_even_with_matching_hashes(self):
        train = "".join(row(i, 0, i % 3) for i in range(5))
        bad_rows = [
            ",".join(["0"] * 64) + "\n",
            row(17, 0, 1),
            row(-1, 0, 1),
            row(8, 1, 10),
            row(8, 1, -1),
            row(8, 1, 1).replace("8,", "x,", 1),
            row(8, 1, 1).rstrip("\n") + ",0\n",
        ]
        for bad in bad_rows:
            with self.subTest(bad=bad):
                self.assertEqual(self.run_patched(train, bad), 2)
                self.assertFalse(self.output.exists())

    def test_subprocess_missing_and_bad_data_leave_no_output(self):
        for setup in (False, True):
            with self.subTest(bad_data=setup):
                if setup:
                    self.write_inputs(row(0, 0, 0), row(1, 0, 0))
                result = self.cli(self.inputs, self.output)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertTrue(result.stderr.strip() or result.stdout.strip())
                self.assertFalse(self.output.exists())

    def test_subprocess_never_overwrites_existing_output(self):
        self.output.mkdir()
        marker = self.output / "marker"
        marker.write_bytes(b"keep")
        result = self.cli(self.inputs, self.output)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(marker.read_bytes(), b"keep")
        self.assertEqual(list(self.output.iterdir()), [marker])

    def test_valid_inputs_never_overwrite_existing_output(self):
        train = "".join(row(i, 0, i % 3) for i in range(5))
        test = row(8, 1, 0)
        self.output.mkdir()
        marker = self.output / "marker"
        marker.write_bytes(b"keep")

        self.assertEqual(self.run_patched(train, test), 2)
        self.assertEqual(marker.read_bytes(), b"keep")
        self.assertEqual(list(self.output.iterdir()), [marker])


if __name__ == "__main__":
    unittest.main()
