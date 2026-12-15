from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import _bootstrap  # noqa: F401
import numpy as np
import torch

from ml002.core import Sample, SourceRead
from ml002.runner import cache_dino_embeddings, dino_cache_identity, load_dino_cache, train_and_evaluate


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.root_patch = patch('ml002.runner.EXPERIMENT_ROOT', self.root)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)
        self.config = {
            'experiment': {'id': 'test'},
            'model': {'kind': 'dinov2_vits14', 'embedding_dim': 2, 'freeze_backbone': True},
            'source': {'class_ids': {'tk': 0, 're': 1}},
            'preprocessing': {'image_size': 224},
            'training': {'seed': 8, 'batch_size': 2, 'epochs': 1, 'learning_rate': 0.001,
                         'weight_decay': 0.0, 'use_embedding_cache': True},
            'evaluation': {},
        }
        samples = [Sample(f'images/{split}/{i}.jpg', 'unused', split, f'{split}-{i}',
                          'a' * 64, 'b' * 64, 'c' * 64, ('tk',) if i == 0 else ('re',),
                          (1, 0) if i == 0 else (0, 1), 1, False)
                   for split in ('train', 'val', 'test') for i in range(2)]
        self.source = SourceRead(samples, ['tk', 're'], self.root, [], [])
        self.identity = dino_cache_identity(self.config, self.source, {'checkpoint_sha256': 'd' * 64})
        self.base = self.root / 'embedding_cache' / 'test' / self.identity['cache_key']
        self.base.mkdir(parents=True)

    def make_cache(self):
        files = {}
        for split in ('train', 'val', 'test'):
            rows = [r for r in self.source.samples if r.split == split]
            data = self.base / f'{split}.npz'
            np.savez_compressed(data, embeddings=np.ones((2, 2), dtype=np.float32),
                                labels=np.array([r.labels for r in rows]),
                                image_rel=np.array([r.image_rel for r in rows]),
                                group=np.array([r.group for r in rows]))
            meta = {'schema_version': 3, 'split': split, 'cache_key': self.identity['cache_key'],
                    'source_fingerprint': self.identity['source_fingerprint'],
                    'preprocessing_hash': self.identity['preprocessing_hash'],
                    'preprocessing_identity': self.identity['preprocessing_identity'],
                    'semantic_config_sha256': self.identity['semantic_config_hash'],
                    'ordered_class_names': self.identity['ordered_class_names'],
                    'ordered_class_ids': self.identity['ordered_class_ids'],
                    'model_assets': self.identity['assets'], 'model': 'test',
                    'backbone': 'dinov2_vits14_frozen', 'pretraining_on_project_data': False,
                    'purpose': 'frozen_inference_cache_only'}
            metadata = self.base / f'{split}.metadata.json'
            metadata.write_text(json.dumps(meta), encoding='utf-8')
            for path in (data, metadata):
                files[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
        (self.base / 'complete.json').write_text(json.dumps({'schema_version': 1, 'identity': self.identity,
                                                             'files': files}), encoding='utf-8')

    def test_cache_requires_completion_and_validates_data_hash(self):
        with self.assertRaises(ValueError):
            load_dino_cache(self.config, self.source, self.identity)
        self.make_cache()
        arrays = load_dino_cache(self.config, self.source, self.identity)
        self.assertEqual(arrays['train']['embeddings'].shape, (2, 2))
        with (self.base / 'train.npz').open('ab') as handle:
            handle.write(b'tampered')
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            load_dino_cache(self.config, self.source, self.identity)

    def test_cache_rejects_wrong_split_even_when_file_hash_is_updated(self):
        self.make_cache()
        marker_path = self.base / 'complete.json'
        marker = json.loads(marker_path.read_text(encoding='utf-8'))
        metadata = self.base / 'val.metadata.json'
        value = json.loads(metadata.read_text(encoding='utf-8'))
        value['split'] = 'train'
        metadata.write_text(json.dumps(value), encoding='utf-8')
        marker['files'][metadata.name] = hashlib.sha256(metadata.read_bytes()).hexdigest()
        marker_path.write_text(json.dumps(marker), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'cachemetadata'):
            load_dino_cache(self.config, self.source, self.identity)

    def test_identity_change_rejects_old_cache(self):
        self.make_cache()
        changed = {**self.identity, 'preprocessing_hash': 'changed'}
        with self.assertRaisesRegex(ValueError, 'cacheidentiteten'):
            load_dino_cache(self.config, self.source, changed)

    def test_distinct_run_can_reuse_explicitly_named_cache(self):
        self.make_cache()
        asl_config = {**self.config, 'experiment': {'id': 'asl-run'},
                      'training': {**self.config['training'], 'embedding_cache_experiment_id': 'test'}}
        identity = dino_cache_identity(asl_config, self.source, self.identity['assets'])
        self.assertEqual(identity, self.identity)
        self.assertEqual(load_dino_cache(asl_config, self.source, identity)['train']['embeddings'].shape, (2, 2))
        changed = {**asl_config, 'preprocessing': {'image_size': 112}}
        self.assertNotEqual(dino_cache_identity(changed, self.source, self.identity['assets'])['cache_key'], identity['cache_key'])
        invalid = {**asl_config, 'training': {**asl_config['training'], 'embedding_cache_experiment_id': '../outside'}}
        with self.assertRaises(ValueError):
            dino_cache_identity(invalid, self.source, self.identity['assets'])

    def test_cached_training_uses_separate_splits_and_heads(self):
        self.make_cache()

        class FakeModel(torch.nn.Module):
            def __init__(self):
                super().__init__()
                self.backbone_frozen = True
                self.heads = torch.nn.Linear(2, 2)

            def forward(self, images):
                raise AssertionError('cached train/validation/test must not call image backbone')

        output = self.root / 'output'
        output.mkdir()
        with patch('ml002.runner.dinov2_local_asset_identity', return_value=self.identity['assets']), \
             patch('ml002.runner.build_model', return_value=FakeModel()) as builder, \
             patch('ml002.runner._loader', return_value='full_image_loader') as image_loader, \
             patch('ml002.runner._inference_speed', return_value={'images': 2}) as speed:
            result = train_and_evaluate(self.config, self.source, output, allow_download=True)
        self.assertTrue(result['embedding_cache_used'])
        self.assertEqual(result['training_timing_scope'], 'head_training_from_cached_embeddings')
        self.assertEqual(builder.call_args.kwargs['allow_download'], False)
        self.assertEqual(image_loader.call_args.args[2], 'test')
        self.assertEqual(speed.call_args.args[1], 'full_image_loader')
        self.assertEqual(json.loads((output / 'thresholds.json').read_text())['selection_split'], 'validation_only')
        self.assertIn('calibration_raw', json.loads((output / 'metrics_val.json').read_text()))
        self.assertIn('calibration_raw', json.loads((output / 'metrics_test.json').read_text()))

    def test_writer_publishes_complete_cache_and_refuses_overwrite(self):
        # Exercise the real writer/reader with synthetic in-memory batches only.
        self.base.rmdir()

        class FakeBackbone(torch.nn.Module):
            backbone_frozen = True

            def extract_features(self, images):
                return images

        def loader(source, config, split, *, shuffle):
            rows = [r for r in source.samples if r.split == split]
            return [{'image': torch.ones((len(rows), 2)),
                     'target': torch.tensor([r.labels for r in rows]),
                     'image_rel': [r.image_rel for r in rows],
                     'group': [r.group for r in rows]}]

        with patch('ml002.runner.dinov2_local_asset_identity', return_value=self.identity['assets']), \
             patch('ml002.runner.build_model', return_value=FakeBackbone()), \
             patch('ml002.runner._loader', side_effect=loader):
            result = cache_dino_embeddings(self.config, self.source, allow_download=False)
            self.assertTrue((Path(result['cache_root']) / 'complete.json').is_file())
            self.assertEqual(load_dino_cache(self.config, self.source, self.identity)['val']['labels'].shape, (2, 2))
            with self.assertRaises(FileExistsError):
                cache_dino_embeddings(self.config, self.source, allow_download=False)

    def test_asl_uses_cached_train_and_validation_thresholds(self):
        self.make_cache()
        config = {**self.config, 'experiment': {'id': 'asl-run'},
                  'training': {**self.config['training'], 'embedding_cache_experiment_id': 'test',
                               'pos_weight': 'none', 'loss': {'kind': 'asymmetric', 'gamma_pos': 0.0,
                               'gamma_neg': 4.0, 'clip': 0.05, 'detach_focal_weight': True}}}

        class FakeModel(torch.nn.Module):
            def __init__(self):
                super().__init__()
                self.backbone_frozen = True
                self.heads = torch.nn.Linear(2, 2)

            def forward(self, images):
                raise AssertionError('cached training must not use image backbone')

        output = self.root / 'asl-output'
        output.mkdir()
        with patch('ml002.runner.dinov2_local_asset_identity', return_value=self.identity['assets']), \
             patch('ml002.runner.build_model', return_value=FakeModel()), \
             patch('ml002.runner._loader', return_value='image_loader'), \
             patch('ml002.runner._inference_speed', return_value={'images': 2}):
            result = train_and_evaluate(config, self.source, output, allow_download=False)
        self.assertEqual(result['loss']['kind'], 'asymmetric')
        self.assertEqual(result['pos_weight_policy'], 'none')
        self.assertEqual(result['threshold_selection'], 'validation_only')
        self.assertTrue(result['embedding_cache_used'])
        self.assertEqual(len(result['train_history']), 1)

    def test_platt_is_fitted_once_on_validation_before_test(self):
        from ml002.calibration import fit_platt_validation
        self.make_cache()
        config = {**self.config, 'evaluation': {'calibration': {'kind': 'platt', 'l2': 0.01}}}

        class FakeModel(torch.nn.Module):
            def __init__(self):
                super().__init__()
                self.backbone_frozen = True
                self.heads = torch.nn.Linear(2, 2)

        output = self.root / 'calibration-output'
        output.mkdir()
        with patch('ml002.runner.dinov2_local_asset_identity', return_value=self.identity['assets']), \
             patch('ml002.runner.build_model', return_value=FakeModel()), \
             patch('ml002.runner._loader', return_value='image_loader'), \
             patch('ml002.runner._inference_speed', return_value={'images': 2}), \
             patch('ml002.calibration.fit_platt_validation', wraps=fit_platt_validation) as fit:
            result = train_and_evaluate(config, self.source, output, allow_download=False)
        self.assertEqual(fit.call_count, 1)
        self.assertEqual(fit.call_args.kwargs['split'], 'val')
        self.assertEqual(result['calibration'], 'platt')
        self.assertEqual(json.loads((output / 'calibration.json').read_text())['parameters']['fit_split'], 'val')
        self.assertIn('calibration', json.loads((output / 'metrics_test.json').read_text()))


if __name__ == '__main__':
    unittest.main()
