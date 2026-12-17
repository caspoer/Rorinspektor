from __future__ import annotations

import unittest

import _bootstrap  # noqa: F401  # Ensures isolated package path for discovery.

from ml002.metrics import binary_confusion, choose_threshold, evaluate_multilabel, pr_auc


class MetricTests(unittest.TestCase):
    def test_macro_pr_auc_reports_missing_positive_classes(self) -> None:
        result = evaluate_multilabel([[1, 0], [0, 0]], [[0.9, 0.2], [0.1, 0.3]], ['tk', 're'], {'tk': 0.5, 're': 0.5})
        self.assertEqual(result['macro']['pr_auc'], 1.0)
        self.assertEqual(result['macro']['pr_auc_included_class_count'], 1)
        self.assertEqual(result['macro']['pr_auc_excluded_class_count'], 1)
        self.assertEqual(result['macro']['pr_auc_excluded_classes_no_positive'], ['re'])
        self.assertIsNone(result['per_class']['re']['pr_auc'])

    def test_pr_auc_tied_scores_are_order_independent(self) -> None:
        self.assertEqual(pr_auc([1, 0], [0.5, 0.5]), 0.5)
        self.assertEqual(pr_auc([0, 1], [0.5, 0.5]), 0.5)
        self.assertAlmostEqual(pr_auc([1, 0, 1, 0], [0.9, 0.9, 0.2, 0.2]), 0.5)

    def test_threshold_requires_both_outcomes(self) -> None:
        for labels in ([0, 0], [1, 1], []):
            with self.subTest(labels=labels), self.assertRaises(ValueError):
                choose_threshold(labels, [0.5] * len(labels))

    def test_invalid_labels_scores_and_threshold_are_rejected(self) -> None:
        for labels, scores in [([0.9, 1.9], [0.2, 0.8]), ([0, 1], [float('nan'), 0.8]),
                               ([0, 1], [float('inf'), 0.8]), ([0, 1], [-0.1, 0.8])]:
            with self.subTest(labels=labels, scores=scores), self.assertRaises(ValueError):
                evaluate_multilabel([[x] for x in labels], [[x] for x in scores], ['a'], {'a': 0.5})
        with self.assertRaises(ValueError):
            binary_confusion([0, 1], [0.2, 0.8], float('nan'))

    def test_pr_auc_perfect_ranking(self) -> None:
        self.assertEqual(pr_auc([1, 0, 1], [0.9, 0.1, 0.8]), 1.0)

    def test_threshold_is_selected_on_its_input_only(self) -> None:
        chosen = choose_threshold([1, 0, 1, 0], [0.9, 0.4, 0.7, 0.2])
        self.assertGreaterEqual(chosen["threshold"], 0.7)
        self.assertEqual(chosen["selection_split"], "validation")

    def test_multilabel_metrics_include_binary_confusion(self) -> None:
        result = evaluate_multilabel(
            [[1, 0], [0, 1], [1, 0]],
            [[0.9, 0.1], [0.2, 0.8], [0.7, 0.4]],
            ["tk", "re"],
            {"tk": 0.5, "re": 0.5},
        )
        self.assertEqual(result["per_class"]["tk"]["binary_confusion"], {"tn": 1, "fp": 0, "fn": 0, "tp": 2})
        self.assertEqual(result["per_class"]["re"]["binary_confusion"], {"tn": 2, "fp": 0, "fn": 0, "tp": 1})


if __name__ == "__main__":
    unittest.main()
