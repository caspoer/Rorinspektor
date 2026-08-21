import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from inference_contract import (
    InferenceContractError,
    load_inference_contract,
    operational_classes_for,
    validate_model_names,
)


class InferenceContractTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        self.weights = self.root / "best.pt"
        self.weights.write_bytes(b"approved model bytes")
        weights_hash = hashlib.sha256(self.weights.read_bytes()).hexdigest().upper()
        self.contract = self.root / "model_contract.json"
        self.payload = {
            "schemaVersion": 1,
            "status": "approved",
            "model": {
                "weightsSha256": weights_hash,
                "taxonomyVersion": "fp-tk-re-v1",
                "classMap": {"0": "stikkledning", "1": "retningsendring"},
            },
            "inference": {
                "validationThreshold": 0.1578405499458313,
                "thresholdSelection": {
                    "split": "validation",
                    "frozen": True,
                    "diagnosticOnly": True,
                    "diagnosticThreshold": 0.001,
                },
                "operationalAggregates": {
                    "FP": ["stikkledning", "retningsendring"],
                },
            },
        }

    def tearDown(self):
        self.temporary_directory.cleanup()

    def write_contract(self):
        self.contract.write_text(json.dumps(self.payload), encoding="utf-8")

    def test_approved_contract_is_normalized(self):
        self.write_contract()
        result = load_inference_contract(self.weights, self.contract)
        self.assertEqual(result["classMap"], {0: "stikkledning", 1: "retningsendring"})
        self.assertEqual(result["validationThreshold"], 0.1578405499458313)
        self.assertEqual(
            operational_classes_for("stikkledning", result["operationalAggregates"]),
            ["FP"],
        )

    def test_candidate_contract_cannot_be_loaded(self):
        self.payload["status"] = "candidate"
        self.write_contract()
        with self.assertRaisesRegex(InferenceContractError, "ikke godkjent"):
            load_inference_contract(self.weights, self.contract)

    def test_changed_weights_cannot_be_loaded(self):
        self.write_contract()
        self.weights.write_bytes(b"different bytes")
        with self.assertRaisesRegex(InferenceContractError, "SHA-256"):
            load_inference_contract(self.weights, self.contract)

    def test_test_selected_threshold_cannot_be_official(self):
        self.payload["inference"]["thresholdSelection"]["split"] = "test"
        self.write_contract()
        with self.assertRaisesRegex(InferenceContractError, "valideringssettet"):
            load_inference_contract(self.weights, self.contract)

    def test_diagnostic_threshold_must_remain_diagnostic(self):
        self.payload["inference"]["thresholdSelection"]["diagnosticOnly"] = False
        self.write_contract()
        with self.assertRaisesRegex(InferenceContractError, "kun diagnostisk"):
            load_inference_contract(self.weights, self.contract)

    def test_fp_aggregate_is_fixed_to_tk_union_re(self):
        self.payload["inference"]["operationalAggregates"]["FP"] = ["stikkledning"]
        self.write_contract()
        with self.assertRaisesRegex(InferenceContractError, "TK ∪ RE"):
            load_inference_contract(self.weights, self.contract)

    def test_embedded_model_names_must_match_contract(self):
        validate_model_names(
            {0: "stikkledning", 1: "retningsendring"},
            {0: "stikkledning", 1: "retningsendring"},
        )
        with self.assertRaisesRegex(InferenceContractError, "avviker"):
            validate_model_names(
                {0: "retningsendring", 1: "stikkledning"},
                {0: "stikkledning", 1: "retningsendring"},
            )


if __name__ == "__main__":
    unittest.main()
