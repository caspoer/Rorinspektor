import unittest

from fastapi import HTTPException

import main


class TrainingContractTests(unittest.TestCase):
    def setUp(self):
        self.base_payload = {
            "entries": [],
            "epochs": 10,
            "seed": 42,
            "split_seed": 20260820,
            "minimum_class_boxes": 20,
            "maximum_class_ratio": 3.0,
            "minimum_confirmed_negatives": 20,
            "dataset_version_id": "DATASET-TEST-001",
            "dataset_fingerprint": "SHA256:" + "A" * 64,
            "dataset_status": "frozen",
            "taxonomy_version": "fp-tk-re-v1",
            "split_manifest": {
                "trainingSeed": 42,
                "splitSeed": 20260820,
                "taxonomyVersion": "fp-tk-re-v1",
                "classMap": {"0": "stikkledning", "1": "retningsendring"},
            },
        }

    def test_draft_dataset_cannot_start_training(self):
        payload = {**self.base_payload, "dataset_status": "draft"}
        with self.assertRaises(HTTPException) as context:
            main._validate_training_provenance(main.TrainRequest(**payload))
        self.assertEqual(context.exception.status_code, 409)
        self.assertIn("ikke fryst", context.exception.detail)

    def test_invalid_fingerprint_cannot_start_training(self):
        payload = {**self.base_payload, "dataset_fingerprint": "mutable:test"}
        with self.assertRaises(HTTPException) as context:
            main._validate_training_provenance(main.TrainRequest(**payload))
        self.assertEqual(context.exception.status_code, 400)
        self.assertIn("fingeravtrykk", context.exception.detail)

    def test_frozen_dataset_provenance_is_normalized(self):
        request = main.TrainRequest(**{
            **self.base_payload,
            "dataset_version_id": "  DATASET-TEST-001  ",
            "dataset_fingerprint": "sha256:" + "a" * 64,
        })
        version_id, fingerprint = main._validate_training_provenance(request)
        self.assertEqual(version_id, "DATASET-TEST-001")
        self.assertEqual(fingerprint, "SHA256:" + "A" * 64)

    def test_seed_taxonomy_and_class_map_must_match_frozen_manifest(self):
        cases = (
            ({"seed": 43}, "ulik treningsseed"),
            ({"split_seed": 42}, "ulik split-seed"),
            ({"taxonomy_version": "pipe-findings-v2"}, "taksonomiversjon"),
            ({"split_manifest": {
                "trainingSeed": 42,
                "splitSeed": 20260820,
                "taxonomyVersion": "fp-tk-re-v1",
                "classMap": {"0": "retningsendring", "1": "stikkledning"},
            }}, "klassekart"),
        )
        for change, expected in cases:
            with self.subTest(change=change):
                payload = {**self.base_payload, **change}
                with self.assertRaisesRegex(HTTPException, expected):
                    main._validate_training_provenance(main.TrainRequest(**payload))


if __name__ == "__main__":
    unittest.main()
