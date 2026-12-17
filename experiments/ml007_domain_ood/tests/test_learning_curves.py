import copy
import unittest

from ml007.dry_run import _synthetic_records
from ml007.learning_curves import evaluate_learning_curves
from ml007.splits import lodo_split


def synthetic_fold():
    fold = lodo_split(_synthetic_records(), "camera", "target", seed=7)
    for role, rows in fold.items():
        for row in rows:
            row["role"] = role
    return fold


class LearningCurveTests(unittest.TestCase):
    def setUp(self):
        self.fold = synthetic_fold()
        self.thresholds = {model: {"TK": 0.5, "RE": 0.5} for model in ("dinov2", "resnet50")}
        self.calls = []

    def factory(self, rows, *, seed, budget):
        self.assertEqual(len(rows), budget)
        self.assertTrue(all(row["role"] == "adapt" and row["qa_approved"] is True for row in rows))
        self.calls.append((seed, budget))
        # A constant test double. It fits nothing and uses no holdout labels.
        def predict(inputs):
            self.assertTrue(all(set(row) == {"event_id", "embeddings"} for row in inputs))
            return {row["event_id"]: {"dinov2": [0.4, 0.6], "resnet50": [0.3, 0.7]} for row in inputs}
        return predict

    def run_curves(self, **kwargs):
        return evaluate_learning_curves(self.fold, domain_field="camera", holdout_domain="target",
                                        thresholds=self.thresholds, prediction_provider=kwargs.pop("provider", self.factory),
                                        seeds=kwargs.pop("seeds", (1, 2)), budgets=kwargs.pop("budgets", (4, 8, 50)), **kwargs)

    def test_nested_fixed_holdouts_and_insufficient(self):
        original = copy.deepcopy(self.fold)
        result = self.run_curves()
        self.assertEqual(self.fold, original)
        self.assertEqual(self.calls, [(1, 4), (1, 8), (2, 4), (2, 8)])
        for seed in (1, 2):
            rows = {r["budget"]: r for r in result["results"] if r["seed"] == seed}
            self.assertEqual(rows[0]["selected_events"], 0)
            self.assertEqual(rows[4]["event_ids"], rows[8]["event_ids"][:4])
            self.assertEqual(rows[50]["status"], "insufficient_events")
            for budget in (0, 4, 8):
                self.assertEqual(rows[budget]["evaluation"]["roles"]["test"]["events"], 32)
                self.assertEqual(rows[budget]["evaluation"]["roles"]["validation"]["events"], 8)
                self.assertIn("disagreement", rows[budget]["evaluation"]["ood"])
        self.assertEqual(result["summary"]["4"]["dinov2"]["macro_f1"]["defined_seeds"], 2)
        self.assertIsNone(result["summary"]["50"])

    def test_missing_holdout_scores_rejected(self):
        def factory(rows, *, seed, budget):
            return lambda inputs: {}
        with self.assertRaisesRegex(ValueError, "exactly one prediction"):
            self.run_curves(provider=factory)

    def test_pipe_leak_or_unapproved_data_blocked_before_factory(self):
        self.fold["test"][0]["pipe_id"] = self.fold["train"][0]["pipe_id"]
        with self.assertRaises(ValueError):
            self.run_curves()
        self.assertEqual(self.calls, [])
        self.fold = synthetic_fold()
        self.fold["adapt"][0]["qa_approved"] = False
        with self.assertRaises(ValueError):
            self.run_curves()
        self.assertEqual(self.calls, [])

    def test_wrong_domain_and_duplicate_seed_rejected(self):
        self.fold["test"][0]["camera"] = "source_a"
        with self.assertRaises(ValueError):
            self.run_curves()
        self.fold = synthetic_fold()
        with self.assertRaises(ValueError):
            self.run_curves(seeds=(1, 1))

    def test_bootstrap_uses_same_pipes_and_fixed_thresholds(self):
        result = self.run_curves(seeds=(1,), budgets=(4,), bootstrap_replicates=10)
        adapted = next(row for row in result["results"] if row["budget"] == 4)
        for model in ("dinov2", "resnet50"):
            bootstrap = adapted["paired_pipe_bootstrap"][model]
            self.assertEqual(bootstrap["replicates"], 10)
            self.assertEqual(bootstrap["support"]["id"]["events"], 8)
            self.assertEqual(bootstrap["support"]["ood"]["pipes"], 8)
            self.assertEqual(bootstrap["metrics"]["ood_delta"]["defined_replicates"], 10)

    def test_invalid_bootstrap_fails_before_factory(self):
        with self.assertRaises(ValueError):
            self.run_curves(bootstrap_replicates=-1)
        self.assertEqual(self.calls, [])

    def test_bootstrap_needs_two_pipes_before_factory(self):
        for row in self.fold["validation"]:
            row["pipe_id"] = "one-pipe"
        with self.assertRaisesRegex(ValueError, "bootstrap requires at least two"):
            self.run_curves(bootstrap_replicates=5)
        self.assertEqual(self.calls, [])

    def test_source_head_baseline_mismatch_blocks_before_adaptation(self):
        def factory(rows, *, seed, budget):
            raise AssertionError("adaptation must not run")
        factory.predict_baseline = lambda inputs: {row["event_id"]: {"dinov2": [0.5, 0.5], "resnet50": [0.5, 0.5]} for row in inputs}
        with self.assertRaisesRegex(ValueError, "baseline predictions do not match"):
            self.run_curves(provider=factory)

    def test_matching_baseline_is_checked_without_training(self):
        source = {row["event_id"]: row["probabilities"] for role in ("validation", "test") for row in self.fold[role]}
        def factory(rows, *, seed, budget):
            return lambda inputs: {row["event_id"]: source[row["event_id"]] for row in inputs}
        factory.predict_baseline = lambda inputs: {row["event_id"]: source[row["event_id"]] for row in inputs}
        result = self.run_curves(provider=factory, seeds=(1,), budgets=(4,))
        self.assertEqual(result["baseline_identity_check"], "matched_source_heads")


if __name__ == "__main__":
    unittest.main()
