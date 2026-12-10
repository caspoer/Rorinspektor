from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import _bootstrap  # noqa: F401
import torch

from ml002.models import build_model


class ModelLoadingTests(unittest.TestCase):
    def test_dino_loads_exact_local_weights_without_pretrained_hub_fetch(self):
        with tempfile.TemporaryDirectory() as temporary:
            hub = Path(temporary)
            repo = hub / 'facebookresearch_dinov2_main'
            repo.mkdir()
            (repo / 'hubconf.py').write_text('', encoding='utf-8')
            checkpoints = hub / 'checkpoints'
            checkpoints.mkdir()
            checkpoint = checkpoints / 'test.pth'
            torch.save({'weight': torch.tensor([[7.0]])}, checkpoint)

            def local_hub(repository, name, **kwargs):
                self.assertEqual(repository, str(repo))
                self.assertEqual(name, 'dinov2_vits14')
                self.assertEqual(kwargs, {'source': 'local', 'pretrained': False})
                return torch.nn.Linear(1, 1, bias=False)

            with patch.object(torch.hub, 'get_dir', return_value=str(hub)), \
                 patch.object(torch.hub, 'load', side_effect=local_hub), \
                 patch.object(torch.hub, 'load_state_dict_from_url', side_effect=AssertionError('network')):
                model = build_model({'kind': 'dinov2_vits14', 'checkpoint_name': 'test.pth',
                                     'embedding_dim': 1}, ['a'])
            self.assertEqual(model.backbone.weight.item(), 7.0)
            self.assertFalse(model.backbone.weight.requires_grad)


if __name__ == '__main__':
    unittest.main()
