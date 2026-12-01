import csv
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from candidate_evaluation import (
    CandidateEvaluationError,
    box_iou,
    build_test_evidence,
    evaluate_candidate_run,
    evaluate_at_threshold,
    select_validation_threshold,
    normalise_box,
    predict_records,
)


CLASS_MAP = {0: "stikkledning", 1: "retningsendring"}
EVALUATION_KEYS = {"stikkledning": "TK", "retningsendring": "RE"}


def record(image_id, group, boxes):
    return {
        "image_id": image_id,
        "group": group,
        "ground_truth": [
            {"class_id": class_id, "box": box}
            for class_id, box in boxes
        ],
    }


def prediction(class_id, confidence, box=(0.5, 0.5, 0.2, 0.2)):
    return {"class_id": class_id, "confidence": confidence, "box": box}


class FakeTensor:
    def __init__(self, values):
        self.values = values

    def detach(self):
        return self

    def cpu(self):
        return self

    def tolist(self):
        return self.values


class FakeBoxes:
    def __init__(self, values):
        self.xywhn = FakeTensor([item["box"] for item in values])
        self.cls = FakeTensor([item["class_id"] for item in values])
        self.conf = FakeTensor([item["confidence"] for item in values])

    def __len__(self):
        return len(self.conf.values)


class FakeResult:
    def __init__(self, values):
        self.boxes = FakeBoxes(values)


class FakeModel:
    def __init__(self, predictions):
        self.predictions = predictions
        self.calls = []

    def predict(self, *, source, conf, verbose, save, stream):
        self.calls.append({"source": list(source), "conf": conf, "verbose": verbose, "save": save, "stream": stream})
        return [FakeResult(self.predictions.get(Path(path).name, [])) for path in source]


class CandidateEvaluationTests(unittest.TestCase):
    def test_edge_rounding_is_clamped_but_real_overflow_fails(self):
        cx, _, width, _ = normalise_box((0.9000002, 0.5, 0.2, 0.2))
        self.assertAlmostEqual(cx, 0.9000001)
        self.assertAlmostEqual(width, 0.1999998)
        with self.assertRaisesRegex(CandidateEvaluationError, "utenfor"):
            normalise_box((0.901, 0.5, 0.2, 0.2))

    def test_zero_area_model_prediction_is_ignored(self):
        model = FakeModel({"frame.jpg": [prediction(0, 0.8, (0.5, 0.0, 0.2, 0.0))]})
        records = [{"image_id": "frame.jpg", "image_path": "frame.jpg", "group": "G-1", "ground_truth": []}]
        self.assertEqual(predict_records(model, records, CLASS_MAP), {"frame.jpg": []})

    def test_iou_and_class_aware_matching(self):
        self.assertAlmostEqual(box_iou((0.5, 0.5, 0.2, 0.2), (0.5, 0.5, 0.2, 0.2)), 1.0)
        records = [record("a", "AM1", [(0, (0.5, 0.5, 0.2, 0.2))])]
        result = evaluate_at_threshold(
            records,
            {"a": [prediction(1, 0.9)]},
            0.5,
            CLASS_MAP,
        )
        self.assertEqual(result["per_class"][0]["fn"], 1)
        self.assertEqual(result["per_class"][1]["fp"], 1)

    def test_threshold_is_selected_from_validation_only(self):
        validation = [
            record("tk-val", "VAL-TK", [(0, (0.5, 0.5, 0.2, 0.2))]),
            record("re-val", "VAL-RE", [(1, (0.5, 0.5, 0.2, 0.2))]),
        ]
        val_predictions = {
            "tk-val": [prediction(0, 0.8)],
            "re-val": [prediction(1, 0.2)],
        }
        first = select_validation_threshold(validation, val_predictions, CLASS_MAP)
        # Deliberately extreme test predictions must not influence the result.
        test_predictions = {"some-test-image": [prediction(0, 0.999)]}
        second = select_validation_threshold(validation, val_predictions, CLASS_MAP)
        self.assertEqual(test_predictions["some-test-image"][0]["confidence"], 0.999)
        self.assertEqual(first, second)
        self.assertEqual(first.threshold, 0.2)

    def test_incremental_threshold_selection_matches_full_evaluation(self):
        records = [record("a", "G-A", [(0, (0.5, 0.5, 0.2, 0.2))]),
                   record("b", "G-B", [(1, (0.5, 0.5, 0.2, 0.2))])]
        predictions = {"a": [prediction(0, 0.9), prediction(1, 0.4), prediction(0, 0.2)],
                       "b": [prediction(1, 0.3), prediction(0, 0.1)]}
        thresholds = {1.0, 0.9, 0.4, 0.3, 0.2, 0.1}
        expected = max((evaluate_at_threshold(records, predictions, threshold, CLASS_MAP)
                        for threshold in thresholds),
                       key=lambda result: (result["macro_f1"], result["macro_recall"],
                                           result["macro_precision"], result["threshold"]))
        actual = select_validation_threshold(records, predictions, CLASS_MAP)
        self.assertEqual(actual.threshold, expected["threshold"])
        self.assertEqual(actual.macro_f1, expected["macro_f1"])
        self.assertEqual(actual.candidates_evaluated, len(thresholds))

    def test_test_evidence_reports_subtypes_and_all_miss_categories(self):
        records = [
            record("no", "TEST-1", [(0, (0.2, 0.2, 0.1, 0.1))]),
            record("low", "TEST-2", [(0, (0.5, 0.5, 0.2, 0.2))]),
            record("loc", "TEST-3", [(1, (0.5, 0.5, 0.2, 0.2))]),
            record("wrong", "TEST-4", [(1, (0.5, 0.5, 0.2, 0.2))]),
            record("hit", "TEST-4", [(1, (0.5, 0.5, 0.2, 0.2))]),
        ]
        predictions = {
            "low": [prediction(0, 0.2)],
            "loc": [prediction(1, 0.8, (0.64, 0.5, 0.2, 0.2))],
            "wrong": [prediction(0, 0.7)],
            "hit": [prediction(1, 0.9)],
        }
        subtype, misses = build_test_evidence(
            records, predictions, 0.5, CLASS_MAP, EVALUATION_KEYS,
        )
        self.assertEqual(subtype["thresholdSource"], "validation-frozen")
        self.assertEqual(subtype["groupsEvaluated"], 4)
        self.assertEqual(subtype["classes"]["TK"], {"matches": 0, "groundTruth": 2})
        self.assertEqual(subtype["classes"]["RE"], {"matches": 1, "groundTruth": 3})
        self.assertEqual(
            [item["classification"] for item in misses["cases"]],
            ["no_response", "low_confidence", "localization_error", "wrong_structure"],
        )
        self.assertEqual(misses["officialThreshold"], 0.5)
        self.assertEqual(misses["diagnosticThreshold"], 0.001)

    def test_invalid_box_and_missing_group_fail_closed(self):
        with self.assertRaises(CandidateEvaluationError):
            box_iou((0.5, 0.5, 2, 0.2), (0.5, 0.5, 0.2, 0.2))
        with self.assertRaisesRegex(CandidateEvaluationError, "inspeksjonsgruppe"):
            evaluate_at_threshold(
                [record("a", "", [(0, (0.5, 0.5, 0.2, 0.2))])],
                {},
                0.5,
                CLASS_MAP,
            )

    def test_candidate_run_writes_split_safe_reports_and_overlay(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rows = []
            samples = [
                ("val", "val-tk.jpg", "VAL-TK", 0),
                ("val", "val-re.jpg", "VAL-RE", 1),
                ("test", "test-tk.jpg", "TEST-TK", 0),
                ("test", "test-re.jpg", "TEST-RE", 1),
            ]
            for split, filename, group, class_id in samples:
                image_dir = root / "images" / split
                label_dir = root / "labels" / split
                image_dir.mkdir(parents=True, exist_ok=True)
                label_dir.mkdir(parents=True, exist_ok=True)
                Image.new("RGB", (160, 120), (50, 50, 50)).save(image_dir / filename)
                (label_dir / f"{Path(filename).stem}.txt").write_text(
                    f"{class_id} 0.500000 0.500000 0.200000 0.200000\n",
                    encoding="utf-8",
                )
                rows.append({
                    "image": f"images/{split}/{filename}",
                    "sha256": filename,
                    "group": group,
                    "split": split,
                    "box_count": 1,
                    "classes": CLASS_MAP[class_id],
                    "confirmed_negative": False,
                })
            with (root / "split_manifest.csv").open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)

            model = FakeModel({
                "val-tk.jpg": [prediction(0, 0.8)],
                "val-re.jpg": [prediction(1, 0.2)],
                "test-tk.jpg": [prediction(0, 0.15)],
                "test-re.jpg": [prediction(1, 0.9)],
            })
            result = evaluate_candidate_run(model, root, CLASS_MAP, EVALUATION_KEYS)

            self.assertEqual(result["validation_threshold"], 0.2)
            self.assertEqual(result["subtype_evaluation"]["classes"]["TK"], {"matches": 0, "groundTruth": 1})
            self.assertEqual(result["subtype_evaluation"]["classes"]["RE"], {"matches": 1, "groundTruth": 1})
            self.assertEqual(result["visual_miss_analysis"]["cases"][0]["classification"], "low_confidence")
            self.assertTrue((root / "threshold_selection.json").is_file())
            self.assertTrue((root / "subtype_report.json").is_file())
            self.assertTrue((root / "visual_miss_report.json").is_file())
            self.assertTrue((root / "visual_miss_report.pdf").is_file())
            self.assertTrue((root / "overlays" / "TK-MISS-001.jpg").is_file())
            self.assertEqual(["val-tk.jpg", "val-re.jpg"], [Path(path).name for path in model.calls[0]["source"]])
            self.assertEqual(["test-tk.jpg", "test-re.jpg"], [Path(path).name for path in model.calls[1]["source"]])


if __name__ == "__main__":
    unittest.main()
