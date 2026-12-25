from __future__ import annotations

import unittest
import copy
import hashlib
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

import _bootstrap  # noqa: F401  # Ensures isolated package path for discovery.

from ml002.gates import assess_readiness
from ml002.preprocessing_identity import preprocessing_identity


class GateTests(unittest.TestCase):
    def test_overlay_attestation_bound_to_preprocessing_and_runtime(self) -> None:
        config = {'preprocessing': {'image_size': 224, 'overlay_mask': {'enabled': True, 'rectangles': [[0, 0, 1, 0.18]]}},
                  'readiness': {'require_manual_overlay_attestation': True,
                                'require_physical_group_attestation': False, 'require_source_hash_attestation': True}}
        audit = {'source_fingerprint': 'a' * 64, 'integrity': {'hard_failures': []},
                 'sample_summary': {'images': 3, 'positive_multilabel_images': 0,
                                    'splits': {s: {'groups': 1, 'boxes': 0, 'positive_images': {'tk': 1}} for s in ('train', 'val', 'test')}}}
        evidence = {'schema_version': 1, 'source_fingerprint': audit['source_fingerprint'],
                    'preprocessing_fingerprint': preprocessing_identity(config['preprocessing'])['fingerprint'], 'candidates': []}
        digest = hashlib.sha256(json.dumps(evidence, sort_keys=True, ensure_ascii=True, separators=(',', ':')).encode('utf-8')).hexdigest()
        audit['mask_box_overlap'] = {**evidence, 'status': 'complete', 'mask_enabled': True, 'candidate_count': 0, 'box_count': 0,
                                     'overlap_fingerprint': digest}
        attestation = {'kind': 'manual_overlay_audit', 'source_fingerprint': 'a' * 64,
                       'preprocessing_fingerprint': preprocessing_identity(config['preprocessing'])['fingerprint'],
                       'approved_for_full_training': True, 'reviewer': 'test', 'reviewed_at': '2026-12-10'}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'overlay.json'
            hash_path = Path(temp) / 'hash.json'
            hash_path.write_text(json.dumps({'kind': 'source_hash_semantics', 'source_fingerprint': 'a' * 64,
                                            'approved_for_full_training': True, 'reviewer': 'test',
                                            'reviewed_at': '2026-12-10',
                                            'accepted_manifest_file_hash_mode': 'synthetic'}), encoding='utf-8')
            def evaluate(value):
                return assess_readiness(value, audit, overlay_attestation=str(path), source_hash_attestation=str(hash_path))
            path.write_text(json.dumps(attestation), encoding='utf-8')
            self.assertTrue(evaluate(config)['ready_for_full_training'])
            changed = copy.deepcopy(config)
            changed['preprocessing']['overlay_mask']['enabled'] = False
            self.assertFalse(evaluate(changed)['ready_for_full_training'])
            changed = copy.deepcopy(config)
            changed['preprocessing']['overlay_mask']['rectangles'][0][3] = 0.1
            self.assertFalse(evaluate(changed)['ready_for_full_training'])
            with patch('ml002.preprocessing_identity.file_sha256', return_value='changed-code'):
                self.assertFalse(evaluate(config)['ready_for_full_training'])
            del attestation['preprocessing_fingerprint']
            path.write_text(json.dumps(attestation), encoding='utf-8')
            self.assertFalse(evaluate(config)['ready_for_full_training'])

    def test_insufficient_statistics_do_not_pass_by_default(self) -> None:
        config = {
            "readiness": {
                "require_manual_overlay_attestation": False,
                "require_physical_group_attestation": False,
                "require_source_hash_attestation": False,
                "minimums": {
                    "min_total_images": 10,
                    "min_positive_images_train_per_class": 2,
                    "min_positive_images_val_per_class": 2,
                    "min_positive_images_test_per_class": 2,
                    "min_groups_train": 2,
                    "min_groups_val": 2,
                    "min_groups_test": 2,
                    "require_positive_multilabel_cooccurrence": True,
                },
            }
        }
        audit = {
            "source_fingerprint": "a" * 64,
            "integrity": {"hard_failures": []},
            "sample_summary": {
                "images": 3,
                "positive_multilabel_images": 0,
                "splits": {
                    split: {"groups": 1, "positive_images": {"tk": 1, "re": 0}}
                    for split in ("train", "val", "test")
                },
            },
        }
        result = assess_readiness(config, audit)
        self.assertFalse(result["ready_for_full_training"])
        self.assertTrue(result["statistical_failures"])
        bypassed = assess_readiness(config, audit, allow_insufficient_data=True)
        self.assertTrue(bypassed["ready_for_full_training"])


if __name__ == "__main__":
    unittest.main()
