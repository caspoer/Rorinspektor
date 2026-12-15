"""Tester for rettingene etter Copilot-review av PR #8 (2026-12-12)."""

from __future__ import annotations

import hashlib
import pickle
import tempfile
import unittest
from pathlib import Path

import _bootstrap  # noqa: F401
import numpy as np
import torch
import yaml
from PIL import Image

from ml002.audit import run_audit
from ml002.core import EXPERIMENT_ROOT, Sample, SourceRead
from ml002.dataset import MultiLabelImageDataset, make_dataset
from ml002.gates import assess_readiness
from ml002.metrics import (CONFIG_THRESHOLD_SELECTION, THRESHOLD_SELECTION_RULE, choose_threshold,
                           validate_threshold_selection)
from ml002.runner import EmbeddingDataset, _embedding_loader, _inference_speed

PREPROCESSING = {"image_size": 16, "interpolation": "bilinear", "normalize": "imagenet",
                 "overlay_mask": {"enabled": True, "rectangles": [[0.0, 0.0, 1.0, 0.18]]}}


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_samples(root: Path, *, corrupt_split: str | None = None) -> list[Sample]:
    samples = []
    for split, shade in (("train", 20), ("val", 120), ("test", 220)):
        image = root / "images" / split / "one.png"
        label = root / "labels" / split / "one.txt"
        image.parent.mkdir(parents=True)
        label.parent.mkdir(parents=True)
        Image.new("RGB", (64, 48), color=(shade, 255 - shade, shade // 2)).save(image)
        if split == corrupt_split:
            # Avkortet PNG: gyldig header (åpnes), men dekoding feiler.
            image.write_bytes(image.read_bytes()[:60])
        label.write_text("0 0.5 0.6 0.2 0.1\n", encoding="utf-8")
        samples.append(Sample(f"images/{split}/one.png", str(image), split, f"G-{split}",
                              _digest(image), _digest(image), _digest(label), ("tk",), (1,), 1, False))
    return samples


class ThresholdRuleTests(unittest.TestCase):
    def test_recall_is_preferred_over_higher_threshold_on_f1_tie(self):
        # Copilots eksempel: 0.9 og 0.6 gir begge F1 = 2/3. Recall-først er
        # bevisst valgt (oversett funn er verst), så 0.6 (recall 1.0) velges.
        chosen = choose_threshold([1, 0, 0, 1], [0.9, 0.8, 0.7, 0.6])
        self.assertAlmostEqual(chosen["f1"], 2 / 3)
        self.assertEqual(chosen["threshold"], 0.6)
        self.assertEqual(chosen["recall"], 1.0)
        self.assertEqual(chosen["selection_rule"], THRESHOLD_SELECTION_RULE)

    def test_full_tie_is_broken_by_higher_threshold(self):
        # 0.0 og 0.4 gir identisk forvekslingsmatrise; høyeste terskel vinner.
        chosen = choose_threshold([1, 0, 1], [0.9, 0.5, 0.4])
        self.assertEqual(chosen["threshold"], 0.4)

    def test_every_shipped_config_matches_the_implemented_rule(self):
        configs = sorted((EXPERIMENT_ROOT / "configs").glob("*.yaml"))
        self.assertTrue(configs)
        for path in configs:
            with self.subTest(config=path.name):
                # Les YAML direkte: load_config krever at treningsdataene finnes
                # lokalt, og det gjør de ikke i CI eller i en ren worktree.
                config = yaml.safe_load(path.read_text(encoding="utf-8"))
                self.assertEqual(config["evaluation"]["threshold_selection"], CONFIG_THRESHOLD_SELECTION)
                validate_threshold_selection(config)

    def test_mismatching_config_rule_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_threshold_selection({"evaluation": {"threshold_selection": "per_class_max_f1_higher_threshold_tiebreak"}})
        validate_threshold_selection({"evaluation": {}})  # ikke oppgitt: ingen motsigelse


class PicklableDatasetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.samples = _write_samples(Path(self.temp.name))

    def test_image_dataset_is_module_level_and_picklable(self):
        dataset = make_dataset(self.samples, PREPROCESSING, "train")
        self.assertIs(type(dataset), MultiLabelImageDataset)
        self.assertNotIn("<locals>", type(dataset).__qualname__)
        restored = pickle.loads(pickle.dumps(dataset))
        self.assertEqual(len(restored), 1)
        item = restored[0]
        self.assertEqual(tuple(item["image"].shape), (3, 16, 16))
        self.assertEqual(item["target"].tolist(), [1.0])

    def test_image_dataset_loads_with_worker_processes(self):
        loader = torch.utils.data.DataLoader(make_dataset(self.samples, PREPROCESSING, "train"),
                                             batch_size=1, num_workers=1)
        batches = list(loader)
        self.assertEqual(len(batches), 1)
        self.assertEqual(tuple(batches[0]["image"].shape), (1, 3, 16, 16))

    def test_embedding_dataset_is_picklable_and_loads_with_workers(self):
        arrays = {"embeddings": np.arange(12, dtype=np.float32).reshape(4, 3),
                  "labels": np.array([[1, 0], [0, 1], [1, 1], [0, 0]], dtype=np.int64)}
        self.assertNotIn("<locals>", EmbeddingDataset.__qualname__)
        restored = pickle.loads(pickle.dumps(EmbeddingDataset(arrays["embeddings"], arrays["labels"])))
        self.assertEqual(restored[2]["target"].tolist(), [1.0, 1.0])
        loader = _embedding_loader(arrays, {"training": {"batch_size": 2, "num_workers": 1}}, shuffle=False)
        batches = list(loader)
        self.assertEqual([tuple(b["embedding"].shape) for b in batches], [(2, 3), (2, 3)])
        with self.assertRaises(ValueError):
            EmbeddingDataset(arrays["embeddings"], arrays["labels"][:2])


class CorruptImageAuditTests(unittest.TestCase):
    def test_corrupt_image_is_recorded_and_audit_completes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            samples = _write_samples(root, corrupt_split="val")
            source = SourceRead(samples, ["tk"], root, [], [])
            config = {"preprocessing": PREPROCESSING,
                      "integrity": {"near_duplicate_hamming_threshold": 0},
                      "readiness": {"require_manual_overlay_attestation": False,
                                    "require_physical_group_attestation": False,
                                    "require_source_hash_attestation": False, "minimums": {}}}
            audit = run_audit(config, source)  # skal ikke kaste
            errors = audit["integrity"]["image_decode_errors"]
            self.assertEqual([e["image"] for e in errors], ["images/val/one.png"])
            kinds = [f["kind"] for f in audit["integrity"]["hard_failures"]]
            self.assertIn("image_decode_failure", kinds)
            self.assertIn("mask_box_overlap", audit)  # resten av auditen ble kjørt
            readiness = assess_readiness(config, audit, allow_insufficient_data=True)
            self.assertFalse(readiness["ready_for_full_training"])
            self.assertIn("integritet: image_decode_failure", readiness["blockers"])


class InferenceSpeedTests(unittest.TestCase):
    def test_only_needed_batches_are_consumed(self):
        consumed = []

        def loader():
            for index in range(10):
                consumed.append(index)
                yield {"image": torch.zeros(2, 3, 4, 4)}

        result = _inference_speed(torch.nn.Identity(), loader(), "cpu", warmup_batches=1, timed_batches=3)
        self.assertEqual(consumed, [0, 1, 2])
        self.assertEqual(result["images"], 6)

    def test_warmup_larger_than_timed(self):
        consumed = []

        def loader():
            for index in range(10):
                consumed.append(index)
                yield {"image": torch.zeros(1, 3, 4, 4)}

        result = _inference_speed(torch.nn.Identity(), loader(), "cpu", warmup_batches=4, timed_batches=2)
        self.assertEqual(consumed, [0, 1, 2, 3])
        self.assertEqual(result["images"], 2)


if __name__ == "__main__":
    unittest.main()
