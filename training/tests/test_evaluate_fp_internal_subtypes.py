from training.evaluate_fp_internal_subtypes import match_dataset, select_threshold


def test_operational_match_ignores_internal_subtype_but_records_confusion() -> None:
    ground_truth = {
        "one.jpg": [
            {
                "subtype": "TK",
                "internal_class_id": 0,
                "box": (0.1, 0.1, 0.4, 0.4),
                "group": "AM0001",
            }
        ]
    }
    predictions = {
        "one.jpg": [
            {"confidence": 0.8, "class_id": 1, "box": (0.1, 0.1, 0.4, 0.4)},
            {"confidence": 0.5, "class_id": 0, "box": (0.6, 0.6, 0.9, 0.9)},
        ]
    }

    metrics = match_dataset(predictions, ground_truth, ["one.jpg"], confidence=0.7, match_iou=0.5)

    assert metrics["matched_boxes"] == 1
    assert metrics["false_positives"] == 0
    assert metrics["subtypes"]["TK"]["operational_fp_matches"] == 1
    assert metrics["subtypes"]["TK"]["correct_internal_class_matches"] == 0
    assert metrics["internal_confusion"] == {"true_TK__pred_RE": 1}


def test_threshold_selection_uses_micro_f1_and_prefers_conservative_tie() -> None:
    ground_truth = {
        "one.jpg": [
            {
                "subtype": "RE",
                "internal_class_id": 1,
                "box": (0.1, 0.1, 0.4, 0.4),
                "group": "AM0002",
            }
        ]
    }
    predictions = {
        "one.jpg": [
            {"confidence": 0.8, "class_id": 1, "box": (0.1, 0.1, 0.4, 0.4)},
            {"confidence": 0.2, "class_id": 0, "box": (0.6, 0.6, 0.9, 0.9)},
        ]
    }

    selected = select_threshold(predictions, ground_truth, ["one.jpg"], match_iou=0.5, low_conf=0.001)

    assert selected["confidence"] == 0.8
    assert selected["validation_metrics_at_selected_threshold"]["f1"] == 1.0


def test_aggregate_only_model_does_not_claim_internal_class_correctness() -> None:
    ground_truth = {
        "one.jpg": [
            {
                "subtype": "TK",
                "internal_class_id": 0,
                "box": (0.1, 0.1, 0.4, 0.4),
                "group": "AM0003",
            }
        ]
    }
    predictions = {
        "one.jpg": [{"confidence": 0.9, "class_id": 0, "box": (0.1, 0.1, 0.4, 0.4)}]
    }

    metrics = match_dataset(
        predictions, ground_truth, ["one.jpg"], confidence=0.5, match_iou=0.5,
        aggregate_only_model=True,
    )

    assert metrics["matched_boxes"] == 1
    assert metrics["subtypes"]["TK"]["correct_internal_class_matches"] == 0
    assert metrics["internal_confusion"] == {"true_TK__pred_FP": 1}
