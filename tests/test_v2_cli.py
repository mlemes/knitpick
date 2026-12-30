"""Offline CLI contracts for v2 receipts and portable JSONL comparisons."""

import copy
import importlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class V2CLITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "-B", "-m", "knitpick.verify", *map(str, args)],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

    def jsonl(self, name, rows):
        path = self.root / name
        path.write_text("".join(json.dumps(row) + "\n" for row in rows))
        return path

    def fixtures(self):
        manifest = [
            {"id": "a", "pair": "p", "expected": "cat"},
            {"id": "b", "pair": "p", "expected": "cat"},
            {"id": "c", "pair": "q", "expected": "dog"},
            {"id": "d", "pair": "q", "expected": "dog"},
        ]
        old = [
            {"id": i, "model": "old", "label": label}
            for i, label in zip("abcd", ("cat", "dog", "cat", "cat"))
        ]
        new = [
            {"id": i, "model": "new", "label": label}
            for i, label in zip("abcd", ("dog", "cat", "dog", "cat"))
        ]
        return manifest, old, new

    def compare(self, manifest, old, new):
        return self.cli(
            self.jsonl("manifest.jsonl", manifest),
            "--compare",
            self.jsonl("old.jsonl", old),
            self.jsonl("new.jsonl", new),
        )

    def test_compare_reports_each_direction_and_regression_exit(self):
        manifest, old, new = self.fixtures()
        result = self.compare(manifest, old, new)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        output = result.stdout.lower()
        for case, label in (("a", "regression"), ("b", "gain"), ("c", "gain"), ("d", "persistent")):
            with self.subTest(case=case):
                self.assertRegex(output, rf"(?m)^(?=.*\b{case}\b)(?=.*\b{label}\w*\b).*$")
        # Two gains do not cancel a single regression.
        new[0]["label"] = "cat"
        self.assertEqual(self.compare(manifest, old, new).returncode, 0)

    def test_compare_rejects_malformed_evidence(self):
        manifest, old, new = self.fixtures()
        cases = []
        cases.append((manifest[:-1], old, new))
        cases.append((manifest + [manifest[0]], old, new))
        cases.append((manifest, old[:-1], new))
        cases.append((manifest, old + [{"id": "extra", "model": "old", "label": "cat"}], new))
        for field, value in (("model", "other"), ("label", ""), ("id", True), ("extra", "x")):
            altered = copy.deepcopy(new)
            altered[0][field] = value
            cases.append((manifest, old, altered))
        altered = copy.deepcopy(manifest)
        altered[1]["expected"] = "dog"
        cases.append((altered, old, new))
        altered = copy.deepcopy(manifest)
        altered[0]["pair"] = ""
        cases.append((altered, old, new))
        for m, o, n in cases:
            with self.subTest(manifest=m, new=n):
                self.assertEqual(self.compare(m, o, n).returncode, 2)
        path = self.jsonl("manifest.jsonl", manifest)
        path.write_text('{"id":"a","id":"b"}\n')
        self.assertEqual(
            self.cli(
                path, "--compare", self.jsonl("old.jsonl", old), self.jsonl("new.jsonl", new)
            ).returncode,
            2,
        )

    def test_personal_issue_routing_regression_and_recovery(self):
        output = self.root / "personal"
        generated = subprocess.run(
            [sys.executable, "-B", "-m", "tools.personal_check", str(output)],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(generated.returncode, 0, generated.stdout + generated.stderr)
        manifest, old, new, fixed = (
            output / name for name in ("manifest.jsonl", "old.jsonl", "new.jsonl", "fixed.jsonl")
        )
        for path in (manifest, old, new, fixed):
            self.assertTrue(path.is_file(), path)
            self.assertTrue(path.read_text().strip(), path)
        regression = self.cli(manifest, "--compare", old, new)
        self.assertEqual(regression.returncode, 1, regression.stdout + regression.stderr)
        recovery = self.cli(manifest, "--compare", old, fixed)
        self.assertEqual(recovery.returncode, 0, recovery.stdout + recovery.stderr)
        recovery = self.cli(manifest, "--compare", new, fixed)
        self.assertEqual(recovery.returncode, 0, recovery.stdout + recovery.stderr)

    def test_v2_replay_options_tampering_and_export(self):
        review = importlib.import_module("knitpick.review")
        receipt = review.compare(0, "compare", None)
        path = self.root / "receipt.json"
        path.write_text(json.dumps(receipt))
        self.assertEqual(receipt["verdict"], "block")
        self.assertEqual(self.cli(path).returncode, 0)
        for options in (("--model", "baseline"), ("--predictions", "tree", "tree")):
            self.assertEqual(self.cli(path, *options).returncode, 2)
        export = self.root / "export"
        result = self.cli(path, "--export", export)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        files = [export / name for name in ("manifest.jsonl", "before.jsonl", "after.jsonl")]
        self.assertTrue(all(p.is_file() for p in files))
        original = [p.read_bytes() for p in files]
        self.assertEqual(self.cli(*[files[0], "--compare", files[1], files[2]]).returncode, 1)
        self.assertEqual(self.cli(path, "--export", export).returncode, 2)
        self.assertEqual([p.read_bytes() for p in files], original)
        receipt["lost"] += 1
        path.write_text(json.dumps(receipt))
        self.assertEqual(self.cli(path).returncode, 2)
        self.assertEqual(self.cli(path, "--export", self.root / "bad").returncode, 2)
