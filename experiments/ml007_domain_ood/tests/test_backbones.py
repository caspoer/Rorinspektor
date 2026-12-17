import tempfile
import unittest
from pathlib import Path
from unittest import mock
import sys
from types import SimpleNamespace
from contextlib import nullcontext

from ml007.backbones import extract_features, file_sha256, load_frozen_backbone, tree_sha256


class OfflineBackboneTests(unittest.TestCase):
    def test_no_download_if_weights_missing(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(FileNotFoundError):
                load_frozen_backbone("resnet50_imagenet", Path(d) / "missing.pth", expected_checkpoint_sha256="0" * 64)

    def test_dino_requires_local_repository(self):
        with tempfile.TemporaryDirectory() as d:
            checkpoint = Path(d) / "checkpoint"
            checkpoint.write_bytes(b"not used")
            with self.assertRaises(ValueError):
                load_frozen_backbone("dinov2_vits14", checkpoint, expected_checkpoint_sha256=file_sha256(checkpoint))

    def test_code_fingerprint_depends_on_content(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "hubconf.py"
            path.write_bytes(b"a")
            first = tree_sha256(d)
            path.write_bytes(b"b")
            self.assertNotEqual(first, tree_sha256(d))

    def test_reject_wrong_checkpoint_hash_before_loading_torch(self):
        with tempfile.TemporaryDirectory() as d:
            checkpoint = Path(d) / "checkpoint"
            checkpoint.write_bytes(b"weights")
            with self.assertRaisesRegex(ValueError, "SHA-256 stemmer ikke"):
                load_frozen_backbone("resnet50_imagenet", checkpoint, expected_checkpoint_sha256="0" * 64)

    def test_fake_dino_is_frozen_and_local(self):
        class Parameter:
            requires_grad = True
            def requires_grad_(self, value):
                self.requires_grad = value

        class Model:
            training = True
            def __init__(self): self.parameter = Parameter()
            def load_state_dict(self, state, strict): self.loaded = (state, strict)
            def parameters(self): return [self.parameter]
            def modules(self): return [self]
            def to(self, device): self.device = device; return self
            def eval(self): self.training = False; return self
            def forward_features(self, batch): return {"x_norm_clstoken": batch}

        model = Model()
        loader = mock.Mock(return_value=model)
        fake_torch = SimpleNamespace(hub=SimpleNamespace(load=loader),
                                     load=mock.Mock(return_value={"weights": 1}),
                                     inference_mode=nullcontext)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            checkpoint, repo = root / "checkpoint", root / "repo"
            checkpoint.write_bytes(b"weights")
            repo.mkdir()
            (repo / "hubconf.py").write_text("# local test", encoding="utf-8")
            with mock.patch.dict(sys.modules, {"torch": fake_torch}):
                result, identity = load_frozen_backbone(
                    "dinov2_vits14", checkpoint, dino_repository=repo,
                    expected_checkpoint_sha256=file_sha256(checkpoint),
                    expected_repository_sha256=tree_sha256(repo))
                loader.assert_called_once_with(str(repo.resolve()), "dinov2_vits14", source="local", pretrained=False)
                self.assertFalse(result.training)
                self.assertFalse(result.parameter.requires_grad)
                self.assertTrue(identity["frozen"])
                self.assertEqual(extract_features(result, "dinov2_vits14", "batch"), "batch")
                result.training = True
                with self.assertRaises(ValueError):
                    extract_features(result, "dinov2_vits14", "batch")


if __name__ == "__main__":
    unittest.main()
