import unittest
from types import SimpleNamespace

from training_contract import TrainingContractError, validate_training_provenance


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
                "evaluationKeyByClass": {"stikkledning": "TK", "retningsendring": "RE"},
                "operationalAggregates": {"FP": ["stikkledning", "retningsendring"]},
                "freezePolicy": {
                    "minBoxesPerClass": 20,
                    "maxClassRatio": 3,
                    "minConfirmedNegatives": 20,
                    "requireEveryClassInEverySplit": True,
                    "requireNegativesInEverySplit": True,
                },
            },
        }

    def request(self, payload):
        return SimpleNamespace(**payload)

    def test_draft_dataset_cannot_start_training(self):
        payload = {**self.base_payload, "dataset_status": "draft"}
        with self.assertRaises(TrainingContractError) as context:
            validate_training_provenance(self.request(payload))
        self.assertEqual(context.exception.status_code, 409)
        self.assertIn("ikke fryst", context.exception.detail)

    def test_invalid_fingerprint_cannot_start_training(self):
        payload = {**self.base_payload, "dataset_fingerprint": "mutable:test"}
        with self.assertRaises(TrainingContractError) as context:
            validate_training_provenance(self.request(payload))
        self.assertEqual(context.exception.status_code, 400)
        self.assertIn("fingeravtrykk", context.exception.detail)

    def test_frozen_dataset_provenance_is_normalized(self):
        request = self.request({
            **self.base_payload,
            "dataset_version_id": "  DATASET-TEST-001  ",
            "dataset_fingerprint": "sha256:" + "a" * 64,
        })
        version_id, fingerprint = validate_training_provenance(request)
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
                "freezePolicy": self.base_payload["split_manifest"]["freezePolicy"],
            }}, "klassekart"),
        )
        for change, expected in cases:
            with self.subTest(change=change):
                payload = {**self.base_payload, **change}
                with self.assertRaisesRegex(TrainingContractError, expected):
                    validate_training_provenance(self.request(payload))

    def test_four_class_taxonomy_matches_the_same_shared_contract(self):
        payload = {
            **self.base_payload,
            "taxonomy_version": "pipe-findings-v2-draft",
            "split_manifest": {
                **self.base_payload["split_manifest"],
                "taxonomyVersion": "pipe-findings-v2-draft",
                "classMap": {
                    "0": "stikkledning",
                    "1": "retningsendring",
                    "2": "rorbrudd",
                    "3": "skjot_forsk",
                },
                "evaluationKeyByClass": {
                    "stikkledning": "TK",
                    "retningsendring": "RE",
                    "rorbrudd": "RB",
                    "skjot_forsk": "FS",
                },
            },
        }
        version_id, fingerprint = validate_training_provenance(self.request(payload))
        self.assertEqual(version_id, "DATASET-TEST-001")
        self.assertEqual(fingerprint, "SHA256:" + "A" * 64)

    def test_operational_aggregates_are_part_of_frozen_provenance(self):
        split_manifest = {
            **self.base_payload["split_manifest"],
            "operationalAggregates": {"FP": ["stikkledning"]},
        }
        payload = {**self.base_payload, "split_manifest": split_manifest}
        with self.assertRaisesRegex(TrainingContractError, "operasjonelle aggregater"):
            validate_training_provenance(self.request(payload))

    def test_training_call_cannot_weaken_the_frozen_policy(self):
        payload = {**self.base_payload, "minimum_class_boxes": 10}
        with self.assertRaisesRegex(TrainingContractError, "minBoxesPerClass"):
            validate_training_provenance(self.request(payload))


if __name__ == "__main__":
    unittest.main()
