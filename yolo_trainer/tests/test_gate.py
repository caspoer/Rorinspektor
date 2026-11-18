from __future__ import annotations

import unittest

from yolo_trainer.dataset import evaluate_gate

CLASSES = ["stikkledning", "retningsendring", "rorbrudd", "skjot_forsk"]
POLICY = {
    "minBoxesPerClass": 2,
    "maxClassRatio": 3,
    "minConfirmedNegatives": 1,
    "requireEveryClassInEverySplit": True,
    "requireNegativesInEverySplit": True,
}


def split_counts(
    per_class: dict[str, int],
    negatives: int = 1,
    images: int = 10,
) -> dict[str, object]:
    return {
        "images": images,
        "boxes": sum(per_class.values()),
        "negatives": negatives,
        "perClass": per_class,
    }


class EvaluateGateTests(unittest.TestCase):
    def test_passes_when_all_requirements_are_met(self) -> None:
        full = {name: 2 for name in CLASSES}
        report = evaluate_gate(
            {"train": split_counts(full), "val": split_counts(full), "test": split_counts(full)},
            CLASSES,
            POLICY,
        )
        self.assertTrue(report["passed"], report["failures"])
        self.assertEqual(report["totals"]["boxes"], 24)
        self.assertEqual(report["totals"]["negatives"], 3)
        self.assertEqual(report["classRatio"], 1.0)

    def test_fails_when_a_class_has_too_few_boxes(self) -> None:
        train = {name: 2 for name in CLASSES}
        train["rorbrudd"] = 1
        empty = {name: 2 for name in CLASSES}
        empty["rorbrudd"] = 0
        report = evaluate_gate(
            {"train": split_counts(train), "val": split_counts(empty), "test": split_counts(empty)},
            CLASSES,
            POLICY,
        )
        self.assertFalse(report["passed"])
        self.assertEqual(report["totals"]["perClass"]["rorbrudd"], 1)
        self.assertTrue(
            any("har 1 bokser, krever minst 2" in failure for failure in report["failures"])
        )

    def test_fails_when_class_ratio_exceeds_policy(self) -> None:
        skewed = {"stikkledning": 12, "retningsendring": 2, "rorbrudd": 2, "skjot_forsk": 2}
        report = evaluate_gate(
            {"train": split_counts(skewed), "val": split_counts(skewed), "test": split_counts(skewed)},
            CLASSES,
            POLICY,
        )
        self.assertFalse(report["passed"])
        self.assertAlmostEqual(report["classRatio"], 6.0)
        self.assertTrue(any("Klasseforholdet" in failure for failure in report["failures"]))

    def test_fails_when_confirmed_negatives_are_missing(self) -> None:
        full = {name: 2 for name in CLASSES}
        report = evaluate_gate(
            {
                "train": split_counts(full, negatives=0),
                "val": split_counts(full, negatives=0),
                "test": split_counts(full, negatives=0),
            },
            CLASSES,
            POLICY,
        )
        self.assertFalse(report["passed"])
        self.assertTrue(any("negative" in failure for failure in report["failures"]))

    def test_fails_when_class_is_missing_in_one_split(self) -> None:
        full = {name: 2 for name in CLASSES}
        empty_class = {name: 2 for name in CLASSES}
        empty_class["skjot_forsk"] = 0
        report = evaluate_gate(
            {"train": split_counts(full), "val": split_counts(empty_class), "test": split_counts(full)},
            CLASSES,
            POLICY,
        )
        self.assertFalse(report["passed"])
        self.assertTrue(any("val-settet" in failure for failure in report["failures"]))

    def test_fails_when_negatives_are_missing_in_one_split(self) -> None:
        full = {name: 2 for name in CLASSES}
        report = evaluate_gate(
            {
                "train": split_counts(full, negatives=1),
                "val": split_counts(full, negatives=0),
                "test": split_counts(full, negatives=1),
            },
            CLASSES,
            POLICY,
        )
        self.assertFalse(report["passed"])
        self.assertTrue(any("val-settet" in failure for failure in report["failures"]))


if __name__ == "__main__":
    unittest.main()
