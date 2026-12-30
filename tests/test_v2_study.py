"""Public contract checks for the offline ranking study.

The detailed evidence is deliberately not assigned an invented JSON schema here.
"""

import hashlib
import json
import math
import os
import subprocess
import sys
import unittest
from pathlib import Path
from statistics import mean

from tools import ranking_study as study

ROOT = Path(__file__).resolve().parents[1]
V1_FILES = (
    ROOT / "docs/audit.json",
    ROOT / "knitpick/audit.py",
    ROOT / "knitpick/patterns.py",
    ROOT / "knitpick/model.py",
)


def digest_v1():
    return {
        str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in V1_FILES
    }


class OfflineStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = digest_v1()
        # Do not pass service credentials into an offline experiment.
        env = {
            key: value
            for key, value in os.environ.items()
            if not any(
                word in key.upper()
                for word in ("TOKEN", "SECRET", "PASSWORD", "API_KEY", "CREDENTIAL")
            )
        }
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        cls.runs = [
            subprocess.run(
                [sys.executable, "-B", "-m", "tools.ranking_study"],
                cwd=ROOT,
                env=env,
                text=True,
                capture_output=True,
                timeout=300,
                check=False,
            )
            for _ in range(2)
        ]
        cls.after = digest_v1()

    def report(self):
        run = self.runs[0]
        self.assertEqual(run.returncode, 0, run.stderr)
        try:
            report = json.loads(run.stdout)
        except json.JSONDecodeError as exc:
            self.fail(f"study must emit a single JSON value: {exc}")
        self.assertIsInstance(report, dict)
        return report

    def test_offline_json_contract(self):
        report = self.report()
        self.assertEqual(report["version"], 1)
        self.assertEqual(report["mode"], "offline")
        self.assertIsInstance(report["v1"], dict)
        self.assertIs(type(report["expanded"]), bool)
        self.assertIs(type(report["blocks"]), int)
        self.assertGreaterEqual(report["blocks"], 0)
        self.assertIn(report["decision"], ("cut", "trial"))
        self.assertIsInstance(report["arms"], dict)
        self.assertEqual(set(report["by_motif"]), {"reindeer", "tree"})
        self.assertEqual(set(report["arms"]), set(study.ARMS))
        rows = report["block_evidence"]
        anchors = report["anchor_outcomes"]
        self.assertEqual(len(rows), report["blocks"])
        self.assertEqual(len(anchors), report["attempted_blocks"] if report["expanded"] else 0)
        self.assertEqual(len({row["block"] for row in rows}), len(rows))
        self.assertEqual(len({row["id"] for row in anchors}), len(anchors))
        anchor_by_block = {row["block"]: row for row in anchors}
        self.assertEqual(len(anchor_by_block), len(anchors))
        self.assertEqual(
            {row["block"] for row in rows}, {row["block"] for row in anchors if row["regressed"]}
        )
        self.assertEqual(len({tuple(row["rows"]) for row in anchors}), len(anchors))
        self.assertEqual(
            report["controls"],
            {
                "expansion_seed": study.EXPANSION_SEED,
                "random_seed": study.RANDOM_SEED,
                "random_draws_per_block": study.RANDOM_DRAWS,
                "bootstrap_seed": study.BOOTSTRAP_SEED,
                "bootstrap_replicates": study.BOOTSTRAPS,
                "adjusted_lower_quantile": study.LOWER_QUANTILE,
            },
        )
        self.assertEqual(report["candidate_denominator"], study.PARENTS_PER_BLOCK - 1)
        self.assertEqual(
            report["inspection_costs"],
            {
                "eight_per_arm_per_qualified_block": study.K,
                "random_evaluations_per_qualified_block": study.K * study.RANDOM_DRAWS,
                "exhaustive_scored_families": sum(row["eligible"] for row in rows),
            },
        )
        self.assertEqual(report["expansion_styles"], [list(style) for style in study.STYLE_OFFSETS])
        all_ids = set()
        for row in rows:
            anchor = anchor_by_block[row["block"]]
            self.assertEqual((row["anchor_id"], row["motif"]), (anchor["id"], anchor["motif"]))
            self.assertEqual(row["eligible"], report["candidate_denominator"])
            regressions = set(row["regression_ids"])
            self.assertEqual(len(regressions), row["eligible_regressions"])
            self.assertLessEqual(len(regressions), row["eligible"])
            self.assertAlmostEqual(
                row["eligible_regression_rate"], len(regressions) / row["eligible"]
            )
            self.assertAlmostEqual(row["ceiling"], min(study.K, len(regressions)) / study.K)
            block_ids = {row["anchor_id"], *regressions}
            self.assertNotIn(row["anchor_id"], regressions)
            self.assertEqual(set(row["inspection_ids"]), set(study.ARMS))
            for arm, draws in row["inspection_ids"].items():
                self.assertEqual(len(draws), study.RANDOM_DRAWS if arm == "random" else 1)
                for draw in draws:
                    self.assertEqual(len(draw), study.K)
                    self.assertEqual(len(set(draw)), study.K)
                    self.assertNotIn(row["anchor_id"], draw)
                    block_ids.update(draw)
                self.assertAlmostEqual(
                    row["yield_by_arm"][arm],
                    mean(len(regressions.intersection(draw)) / study.K for draw in draws),
                )
                if arm in study.CONTROLS:
                    self.assertAlmostEqual(
                        row["diffs"][arm], row["yield_by_arm"]["nearest"] - row["yield_by_arm"][arm]
                    )
            self.assertLessEqual(len(block_ids), row["eligible"] + 1)
            self.assertTrue(all(item.startswith(f"x-{row['block']:02}-") for item in block_ids))
            self.assertTrue(all_ids.isdisjoint(block_ids))
            all_ids.update(block_ids)
        self.assertEqual(
            sum(v["qualified_blocks"] for v in report["by_motif"].values()), report["blocks"]
        )
        self.assertEqual(
            sum(v["attempted_blocks"] for v in report["by_motif"].values()),
            report["attempted_blocks"],
        )
        for motif, values in report["by_motif"].items():
            subset = [row for row in rows if row["motif"] == motif]
            self.assertEqual(values["qualified_blocks"], len(subset))
            self.check_summary(values, subset)
            for control in study.CONTROLS:
                expected = mean(row["diffs"][control] for row in subset) if subset else None
                self.assertEqual(values["paired_nearest_minus_control"][control], expected)
        self.check_summary(report, rows)
        for screen in report["v1"]["screen"].values():
            self.assertGreaterEqual(screen["eligible_families"], screen["shape_only_correct"])
            self.assertGreaterEqual(screen["shape_only_correct"], 0)
            if screen["regressions"] is not None:
                self.assertGreaterEqual(screen["regressions"], 0)
                self.assertLessEqual(screen["regressions"], screen["eligible_families"])
                expected = (
                    screen["regressions"] / screen["eligible_families"]
                    if screen["eligible_families"]
                    else None
                )
                self.assertEqual(screen["rate"], expected)
            self.assertEqual(
                screen["saturated_over_90_percent"],
                screen["rate"] > 0.9 if screen["rate"] is not None else None,
            )
        shape = report["shape_only"]
        self.assertGreaterEqual(shape["correct"], 0)
        self.assertGreaterEqual(shape["total"], shape["correct"])
        self.assert_yield(shape["rate"], shape["total"])
        if shape["total"]:
            self.assertAlmostEqual(shape["rate"], shape["correct"] / shape["total"])
        adverse = [row for row in anchors if row["regressed"]]
        recovered = [row["id"] for row in adverse if row["shape_only_recovered"]]
        for anchor in anchors:
            self.assertEqual(
                anchor["regressed"],
                anchor["before"] == anchor["motif"] and anchor["after"] != anchor["motif"],
            )
            self.assertEqual(
                anchor["shape_only_recovered"],
                anchor["regressed"] and anchor["shape_only"] == anchor["motif"],
            )
        self.assertEqual(
            report["adverse_case"],
            {
                "observed": bool(adverse),
                "confirmed_anchor_blocks": len(adverse),
                "anchor_ids": [row["id"] for row in adverse],
            },
        )
        self.assertEqual(shape["recovered_anchor_ids"], recovered)
        self.assertEqual(shape["verified_recovery"], bool(recovered))

    def check_summary(self, summary, rows):
        eligible = sum(row["eligible"] for row in rows)
        regressions = sum(row["eligible_regressions"] for row in rows)
        self.assertEqual(summary["eligible_families"], eligible)
        self.assertEqual(summary["eligible_regressions"], regressions)
        self.assertEqual(
            summary["eligible_regression_rate"], regressions / eligible if eligible else None
        )
        self.assertEqual(
            summary["perfect_selection_ceiling"],
            mean(row["ceiling"] for row in rows) if rows else None,
        )
        self.assertEqual(set(summary["arms"]), set(study.ARMS))
        for arm in study.ARMS:
            self.assertEqual(
                summary["arms"][arm],
                mean(row["yield_by_arm"][arm] for row in rows) if rows else 0.0,
            )
            if rows:
                self.assert_yield(summary["arms"][arm], len(rows))

    def assert_yield(self, value, count):
        if not count:
            self.assertIsNone(value)
            return
        self.assertIsInstance(value, (int, float))
        self.assertNotIsInstance(value, bool)
        self.assertTrue(math.isfinite(value))
        self.assertGreaterEqual(value, 0)
        self.assertLessEqual(value, 1)

    def test_deterministic_replay(self):
        for run in self.runs:
            self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(self.runs[0].stdout), json.loads(self.runs[1].stdout))

    def test_insufficient_blocks_cannot_earn_trial(self):
        report = self.report()
        if report["blocks"] < 24:
            self.assertEqual(report["decision"], "cut")

    def test_trial_must_beat_each_control(self):
        report = self.report()
        rows = report["block_evidence"]
        checks = {
            "repairs_fitted": report["v1"]["expansion_allowed"],
            "generation_complete": report["expanded"],
            "minimum_qualifying_blocks": report["blocks"] >= study.MIN_BLOCKS,
            "minimum_qualifying_blocks_by_motif": all(
                value["qualified_blocks"] >= study.MIN_PER_MOTIF
                for value in report["by_motif"].values()
            ),
            "adverse_case_observed": report["adverse_case"]["observed"],
            "shape_only_recovery_verified": report["shape_only"]["verified_recovery"],
        }
        _, bounds = study._bootstrap(rows)
        for control in study.CONTROLS:
            paired = report["paired_nearest_minus_control"][control]
            expected = mean(row["diffs"][control] for row in rows) if rows else None
            self.assertEqual(paired["mean"], expected)
            checks[f"minimum_gain_vs_{control}"] = (
                expected is not None and expected >= study.MIN_GAIN
            )
            bound = paired["simultaneous_lower_95"]
            self.assertEqual(bound, bounds[control])
            checks[f"positive_lower_bound_vs_{control}"] = bound is not None and bound > 0
        self.assertEqual(report["checks"], checks)
        self.assertEqual(report["decision"], "trial" if all(checks.values()) else "cut")

    def test_v1_audit_and_model_files_are_immutable(self):
        self.assertEqual(self.before, self.after)


if __name__ == "__main__":
    unittest.main()
