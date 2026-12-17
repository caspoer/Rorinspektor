import unittest
from unittest import mock
import numpy as np

from ml007.linear_heads import (adapt_linear_head, copy_head, make_linear_head_factory,
                                predict_probabilities, validate_adaptation_records,
                                validate_readiness)


class LinearHeadTests(unittest.TestCase):
    def setUp(self):
        self.head = {"weights": np.array([[1., -1.], [0., 0.]]), "bias": np.array([0., 0.])}
        self.row = {"event_id": "event", "pipe_id": "pipe", "role": "adapt", "qa_approved": True,
                    "image_sha256": "f" * 64,
                    "physical_pipe_verified": True, "overlay_reviewed": True, "duplicate_reviewed": True,
                    "label_status": "positive", "labels": [1, 0],
                    "embeddings": {"dinov2": [1., 0.], "resnet50": [1., 0.]}}
        self.source = "a" * 64
        self.preprocessing = "b" * 64
        self.gate = {"ready_for_full_training": True, "dataset_freeze_passed": True,
                     "manual_overlay_approved": True, "physical_pipe_approved": True,
                     "duplicate_review_approved": True, "mask_box_approved": True,
                     "source_fingerprint": self.source, "preprocessing_fingerprint": self.preprocessing,
                     "taxonomy_version": "fp-tk-re-v1", "reviewer": "test", "approved_at": "synthetic"}

    def test_copy_and_forward_without_training(self):
        original = self.head["weights"].copy()
        clone = copy_head(self.head)
        clone["weights"][0, 0] = 5
        np.testing.assert_array_equal(self.head["weights"], original)
        probabilities = predict_probabilities(self.head, [[1., 0.], [0., 0.]])
        np.testing.assert_allclose(probabilities, [[1 / (1 + np.exp(-1)), 1 / (1 + np.exp(1))], [.5, .5]])
        np.testing.assert_array_equal(self.head["weights"], original)

    def test_frysegate_is_fail_closed_and_bound_to_fingerprints(self):
        args = {"source_fingerprint": self.source, "preprocessing_fingerprint": self.preprocessing}
        with self.assertRaises(ValueError):
            validate_readiness(self.gate, **args)
        self.assertTrue(validate_readiness(self.gate, allow_training=True, **args))
        for changed in ({"dataset_freeze_passed": False}, {"mask_box_approved": 1},
                        {"source_fingerprint": "c" * 64}, {"reviewer": ""},
                        {"taxonomy_version": "other"}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                validate_readiness({**self.gate, **changed}, allow_training=True, **args)

    def test_validate_only_adapt_qa_and_known_labels(self):
        x, y = validate_adaptation_records([self.row], "dinov2", 2)
        np.testing.assert_array_equal(x, [[1., 0.]])
        np.testing.assert_array_equal(y, [[1., 0.]])
        for changed in ({"role": "test"}, {"qa_approved": False}, {"labels": [1, None]},
                        {"label_status": "EXCLUDE"}, {"physical_pipe_verified": False}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                validate_adaptation_records([{**self.row, **changed}], "dinov2", 2)
        with self.assertRaises(ValueError):
            validate_adaptation_records([self.row, self.row], "dinov2", 2)
        with self.assertRaises(ValueError):
            validate_adaptation_records([self.row, {**self.row, "event_id": "another"}], "dinov2", 2)
        first = {**self.row, "duplicate_cluster_id": "cluster"}
        second = {**self.row, "event_id": "another", "image_sha256": "e" * 64, "duplicate_cluster_id": "cluster"}
        with self.assertRaises(ValueError):
            validate_adaptation_records([first, second], "dinov2", 2)

    def test_train_entry_rejects_without_approval_before_optimization(self):
        with self.assertRaises(ValueError):
            adapt_linear_head(self.head, [self.row], "dinov2", readiness=self.gate,
                              source_fingerprint=self.source, preprocessing_fingerprint=self.preprocessing)

    def test_factory_construction_does_not_train(self):
        with mock.patch("ml007.linear_heads.adapt_linear_head", side_effect=AssertionError("training called")):
            factory = make_linear_head_factory({"dinov2": self.head, "resnet50": self.head},
                readiness=self.gate, source_fingerprint=self.source, preprocessing_fingerprint=self.preprocessing,
                allow_training=True)
        self.assertTrue(callable(factory))
        with self.assertRaises(ValueError):
            factory([], seed=0, budget=1)


if __name__ == "__main__":
    unittest.main()
