import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ml007.evaluate import evaluate_fold


def rows(role, offset=0):
    return [{"event_id": f"{role}-e{i}", "pipe_id": f"{role}-p{i}",
             "labels": [int(i % 2 == 0), int(i % 2 == 1)],
             "embeddings": {"dinov2": [1 + i * .1, 1 + offset], "resnet50": [2 + i * .1, 1 + offset]},
             "probabilities": {"dinov2": [.8, .2] if i % 2 == 0 else [.2, .8],
                               "resnet50": [.7, .3] if i % 2 == 0 else [.3, .7]}}
            for i in range(4)]


def fixture():
    return [rows("train"), rows("val"), rows("adapt", 4), rows("test", 2)]


THRESHOLDS = {model: {"TK": .5, "RE": .5} for model in ("dinov2", "resnet50")}


class EvaluateTests(unittest.TestCase):
    def test_nominal_no_mutation_and_all_methods(self):
        values = fixture()
        original = copy.deepcopy(values)
        result = evaluate_fold(*values, thresholds=THRESHOLDS)
        self.assertEqual(values, original)
        self.assertEqual(result["classification"]["dinov2"]["generalization_gap"], 0.0)
        for model in ("dinov2", "resnet50"):
            self.assertEqual(set(result["ood"][model]), {"cosine", "knn", "mahalanobis", "entropy"})
            for entry in result["ood"][model].values():
                self.assertEqual((entry["n_id"], entry["n_ood"]), (4, 4))
        self.assertIn("auroc", result["ood"]["disagreement"])

    def test_adapt_values_do_not_affect_evaluation(self):
        values = fixture()
        first = evaluate_fold(*values, thresholds=THRESHOLDS)
        values[2][0]["embeddings"]["dinov2"] = [10000, -10000]
        values[2][0]["probabilities"]["dinov2"] = [0., 0.]
        second = evaluate_fold(*values, thresholds=THRESHOLDS)
        self.assertEqual(first, second)

    def test_reject_pipe_leak_and_event_duplication(self):
        values = fixture()
        values[3][0]["pipe_id"] = values[0][0]["pipe_id"]
        with self.assertRaisesRegex(ValueError, "crosses roles"):
            evaluate_fold(*values, thresholds=THRESHOLDS)
        values = fixture()
        values[1].append(copy.deepcopy(values[1][0]))
        with self.assertRaisesRegex(ValueError, "duplicated"):
            evaluate_fold(*values, thresholds=THRESHOLDS)

    def test_unknown_labels_and_missing_thresholds_rejected(self):
        values = fixture()
        values[3][0]["labels"] = [None, 0]
        with self.assertRaises(ValueError):
            evaluate_fold(*values, thresholds=THRESHOLDS)
        with self.assertRaises(ValueError):
            evaluate_fold(*fixture(), thresholds={})

    def test_missing_class_support_gap_is_undefined(self):
        values = fixture()
        for row in values[3]:
            row["labels"][1] = 0
        result = evaluate_fold(*values, thresholds=THRESHOLDS)
        self.assertIsNone(result["classification"]["dinov2"]["generalization_gap"])


if __name__ == "__main__":
    unittest.main()
