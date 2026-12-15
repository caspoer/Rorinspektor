from __future__ import annotations

import unittest

import _bootstrap  # noqa: F401  # Ensures isolated package path for discovery.

from ml002.gates import assess_readiness, source_hash_waiver_ok


def _audit(image_source: dict | None) -> dict:
    audit = {
        "source_fingerprint": "a" * 64,
        "integrity": {"hard_failures": []},
        "sample_summary": {
            "images": 3,
            "positive_multilabel_images": 1,
            "splits": {s: {"groups": 1, "positive_images": {"tk": 1, "re": 1}} for s in ("train", "val", "test")},
        },
    }
    if image_source is not None:
        audit["image_source"] = image_source
    return audit


class SourceHashWaiverTests(unittest.TestCase):
    def test_waiver_ok_for_canonical_and_missing_but_not_for_proven_mismatch(self) -> None:
        self.assertTrue(source_hash_waiver_ok({"mode": "canonical_manifest_originals",
                                               "actual_bytes_match_manifest": True}))
        self.assertTrue(source_hash_waiver_ok({}))  # eldre audit uten feltet: eksisterende kontrakt
        self.assertFalse(source_hash_waiver_ok({"mode": "snapshot_files_as_is",
                                                "actual_bytes_match_manifest": False}))

    def test_gate_blocks_when_hash_attestation_off_but_bytes_do_not_match(self) -> None:
        config = {"readiness": {"require_manual_overlay_attestation": False,
                                "require_physical_group_attestation": False,
                                "require_source_hash_attestation": False, "minimums": {}}}
        blocked = assess_readiness(config, _audit({"mode": "snapshot_files_as_is",
                                                   "actual_bytes_match_manifest": False}))
        self.assertFalse(blocked["ready_for_full_training"])
        self.assertTrue(any("provenansgapet" in b for b in blocked["blockers"]))

    def test_gate_passes_when_hash_attestation_off_and_canonical_source_used(self) -> None:
        config = {"readiness": {"require_manual_overlay_attestation": False,
                                "require_physical_group_attestation": False,
                                "require_source_hash_attestation": False, "minimums": {}}}
        passed = assess_readiness(config, _audit({"mode": "canonical_manifest_originals",
                                                  "actual_bytes_match_manifest": True}))
        self.assertTrue(passed["ready_for_full_training"])


if __name__ == "__main__":
    unittest.main()
