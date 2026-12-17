from __future__ import annotations

import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import _bootstrap  # noqa: F401
from PIL import Image

from ml002.audit import _box_mask_fraction, _pixel_mask_rectangles, audit_mask_box_overlap, run_audit
from ml002.core import Sample, SourceRead
from ml002.gates import assess_readiness


class GeometryTests(unittest.TestCase):
    def test_union_does_not_double_count(self):
        box = (0.5, 0.5, 1.0, 1.0)
        self.assertAlmostEqual(_box_mask_fraction(box, [(0, 0, .5, 1), (0, 0, .5, 1)]), .5)
        self.assertAlmostEqual(_box_mask_fraction(box, [(0, 0, .75, 1), (.25, 0, 1, 1)]), 1.0)
        self.assertEqual(_box_mask_fraction(box, []), 0.0)
        self.assertEqual(_box_mask_fraction((.75, .75, .2, .2), [(0, 0, .1, .1)]), 0.0)

    def test_pillow_inclusive_pixel_boundary(self):
        self.assertEqual(_pixel_mask_rectangles([(0, 0, .5, .1)], 100, 100), [(0, 0, .51, .11)])


class MaskAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = {'preprocessing': {'overlay_mask': {'enabled': True, 'rectangles': [[0, 0, 1, .18]]}},
                       'integrity': {'near_duplicate_hamming_threshold': 0},
                       'readiness': {'require_manual_overlay_attestation': False, 'require_physical_group_attestation': False,
                                     'require_source_hash_attestation': False, 'minimums': {}}}
        self.samples = []
        for split, y in [('train', .1), ('val', .5), ('test', .1)]:
            image = self.root / 'images' / split / 'one.png'
            label = self.root / 'labels' / split / 'one.txt'
            image.parent.mkdir(parents=True)
            label.parent.mkdir(parents=True)
            Image.new('RGB', (100, 100), color={'train': 20, 'val': 40, 'test': 60}[split]).save(image)
            label.write_text(f'0 0.5 {y} 0.2 0.1\n', encoding='utf-8')
            digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
            self.samples.append(Sample(f'images/{split}/one.png', str(image), split, split,
                                       digest(image), digest(image), digest(label), ('tk',), (1,), 1, False))
        self.source = SourceRead(self.samples, ['tk'], self.root, [], [])

    def audit(self):
        with patch('ml002.audit._near_duplicate_candidates', return_value=[]):
            return run_audit(self.config, self.source)

    def test_actual_per_split_counts_and_source_unchanged(self):
        before = [Path(s.image_path).read_bytes() for s in self.samples]
        overlap = self.audit()['mask_box_overlap']
        self.assertEqual(overlap['status'], 'complete')
        self.assertEqual(overlap['candidate_count'], 2)
        self.assertEqual(overlap['summary_by_split']['train']['fully_masked'], 1)
        self.assertEqual(overlap['summary_by_split']['val']['overlapping_boxes'], 0)
        self.assertEqual(overlap['summary_by_class']['tk']['overlapping_images'], 2)
        self.assertEqual([Path(s.image_path).read_bytes() for s in self.samples], before)

    def test_gate_requires_independent_bound_attestation_for_any_overlap(self):
        audit = self.audit()
        result = assess_readiness(self.config, audit, allow_insufficient_data=True)
        self.assertFalse(result['ready_for_full_training'])
        overlap = audit['mask_box_overlap']
        path = self.root / 'mask-review.json'
        attestation = {'kind': 'manual_mask_box_review', 'source_fingerprint': audit['source_fingerprint'],
                       'preprocessing_fingerprint': overlap['preprocessing_fingerprint'],
                       'overlap_fingerprint': overlap['overlap_fingerprint'],
                       'approved_for_full_training': True, 'reviewer': 'test', 'reviewed_at': '2026-12-11',
                       'review_scope': 'all_overlapping_boxes', 'reviewed_box_count': 2, 'notes': 'syntetisk test'}
        path.write_text(json.dumps(attestation), encoding='utf-8')
        self.assertTrue(assess_readiness(self.config, audit, mask_box_attestation=str(path))['ready_for_full_training'])
        changed = copy.deepcopy(self.config)
        changed['preprocessing']['overlay_mask']['rectangles'][0][3] = .20
        self.assertFalse(assess_readiness(changed, audit, mask_box_attestation=str(path))['ready_for_full_training'])
        attestation['reviewed_box_count'] = 1
        path.write_text(json.dumps(attestation), encoding='utf-8')
        self.assertFalse(assess_readiness(self.config, audit, mask_box_attestation=str(path))['ready_for_full_training'])

    def test_missing_stale_or_incomplete_audit_cannot_be_overridden(self):
        audit = self.audit()
        missing = copy.deepcopy(audit)
        del missing['mask_box_overlap']
        self.assertFalse(assess_readiness(self.config, missing, allow_insufficient_data=True)['ready_for_full_training'])
        stale = copy.deepcopy(audit)
        stale['mask_box_overlap']['source_fingerprint'] = 'other'
        self.assertFalse(assess_readiness(self.config, stale)['ready_for_full_training'])
        label = self.root / 'labels' / 'train' / 'one.txt'
        label.write_text('0 0.5 0.9 0.2 0.1\n', encoding='utf-8')
        incomplete = audit_mask_box_overlap(self.config, self.source)
        self.assertEqual(incomplete['status'], 'incomplete')
        audit['mask_box_overlap'] = incomplete
        self.assertFalse(assess_readiness(self.config, audit)['ready_for_full_training'])

    def test_no_mask_no_candidates(self):
        self.config['preprocessing']['overlay_mask']['enabled'] = False
        audit = self.audit()
        self.assertEqual(audit['mask_box_overlap']['candidate_count'], 0)
        self.assertTrue(assess_readiness(self.config, audit)['ready_for_full_training'])


if __name__ == '__main__':
    unittest.main()
