from __future__ import annotations

import copy
import unittest
from pathlib import Path

import _bootstrap  # noqa: F401
import torch
import yaml

from ml002.runner import _criterion, synthetic_smoke


class ASLIntegrationTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1] / 'configs'
        self.asl = yaml.safe_load((root / 'dinov2_asl_v1.yaml').read_text(encoding='utf-8'))
        self.bce = yaml.safe_load((root / 'dinov2_bce_unweighted_v1.yaml').read_text(encoding='utf-8'))

    def test_reference_pair_differs_only_in_run_and_loss(self):
        self.assertNotEqual(self.asl['experiment']['id'], self.bce['experiment']['id'])
        for key in ('source', 'integrity', 'readiness', 'preprocessing', 'model', 'evaluation'):
            self.assertEqual(self.asl[key], self.bce[key], key)
        left, right = copy.deepcopy(self.asl['training']), copy.deepcopy(self.bce['training'])
        left.pop('loss'); right.pop('loss')
        self.assertEqual(left, right)
        self.assertEqual(left['pos_weight'], 'none')
        self.assertTrue(left['use_embedding_cache'])

    def test_synthetic_smoke_exercises_asl(self):
        result = synthetic_smoke(self.asl)
        self.assertEqual(result['loss_kind'], 'asymmetric')
        self.assertEqual(result['optimization_steps'], 1)
        self.assertFalse(result['source_images_used_for_training'])

    def test_loss_weighting_and_unknown_values_fail_closed(self):
        criterion = _criterion({'pos_weight': 'auto_train_only'}, pos_weight=torch.tensor([3.0]))
        self.assertEqual(criterion.pos_weight.item(), 3.0)
        bad = copy.deepcopy(self.asl['training'])
        bad['pos_weight'] = 'auto_train_only'
        with self.assertRaisesRegex(ValueError, 'pos_weight'):
            _criterion(bad)
        bad = copy.deepcopy(self.asl['training'])
        bad['loss']['reduction'] = 'sum'
        with self.assertRaisesRegex(ValueError, 'reduction'):
            _criterion(bad)


if __name__ == '__main__':
    unittest.main()
