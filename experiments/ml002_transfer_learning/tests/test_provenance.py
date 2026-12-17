from __future__ import annotations

import csv
import hashlib
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

import _bootstrap  # noqa: F401  # Ensures isolated package path for discovery.

from ml002.core import Sample, SourceRead, read_source
from ml002.runner import dino_cache_identity, synthetic_smoke


def source_with(
    *,
    labels: tuple[int, ...] = (1, 0),
    label_sha: str = "b" * 64,
    manifest_sha: str = "c" * 64,
    manifest_class_names: tuple[str, ...] = ("stikkledning",),
    image_path: str = "C:/not-part-of-fingerprint/example.jpg",
) -> SourceRead:
    sample = Sample(
        image_rel="images/train/example.jpg",
        image_path=image_path,
        split="train",
        group="G-1",
        expected_sha256=manifest_sha,
        actual_sha256="a" * 64,
        label_sha256=label_sha,
        manifest_class_names=manifest_class_names,
        labels=labels,
        box_count=1,
        confirmed_negative=False,
    )
    return SourceRead(
        samples=[sample],
        class_names=["stikkledning", "retningsendring"],
        source_root=Path("C:/not-part-of-fingerprint"),
        errors=[],
        hash_mismatches=[],
    )


class SourceFingerprintTests(unittest.TestCase):
    def test_fingerprint_changes_when_label_semantics_change(self) -> None:
        original = source_with()
        self.assertNotEqual(original.source_fingerprint, source_with(labels=(0, 1)).source_fingerprint)
        self.assertNotEqual(original.source_fingerprint, source_with(label_sha="d" * 64).source_fingerprint)

    def test_fingerprint_changes_when_manifest_semantics_change(self) -> None:
        original = source_with()
        self.assertNotEqual(original.source_fingerprint, source_with(manifest_sha="e" * 64).source_fingerprint)
        self.assertNotEqual(
            original.source_fingerprint,
            source_with(manifest_class_names=("retningsendring",)).source_fingerprint,
        )

    def test_fingerprint_is_not_bound_to_absolute_source_path(self) -> None:
        original = source_with()
        same_semantics_elsewhere = source_with(image_path="D:/another-machine/example.jpg")
        self.assertEqual(original.source_fingerprint, same_semantics_elsewhere.source_fingerprint)

    def test_dino_cache_identity_changes_with_assets_or_class_semantics(self) -> None:
        config = {
            "experiment": {"id": "ml002_dinov2_vits14_frozen_v1"},
            "model": {"kind": "dinov2_vits14", "embedding_dim": 384, "freeze_backbone": True},
            "preprocessing": {"image_size": 224, "normalize": "imagenet"},
            "source": {"class_ids": {"stikkledning": 0, "retningsendring": 1}},
        }
        assets = {"checkpoint_sha256": "f" * 64, "repository_code_sha256": "g" * 64}
        original = dino_cache_identity(config, source_with(), assets)
        changed_assets = dino_cache_identity(
            config, source_with(), {**assets, "checkpoint_sha256": "h" * 64}
        )
        changed_labels = dino_cache_identity(config, source_with(labels=(0, 1)), assets)
        self.assertNotEqual(original["cache_key"], changed_assets["cache_key"])
        self.assertNotEqual(original["cache_key"], changed_labels["cache_key"])

    def test_dino_cache_identity_changes_with_preprocessing_code_or_library(self) -> None:
        config = {'experiment': {'id': 'x'}, 'model': {'kind': 'dinov2_vits14'},
                  'preprocessing': {'image_size': 224},
                  'source': {'class_ids': {'stikkledning': 0, 'retningsendring': 1}}}
        original = dino_cache_identity(config, source_with(), {})
        with patch('ml002.preprocessing_identity.file_sha256', return_value='changed-code'):
            changed_code = dino_cache_identity(config, source_with(), {})
        with patch('numpy.__version__', 'changed-version'):
            changed_library = dino_cache_identity(config, source_with(), {})
        self.assertNotEqual(original['cache_key'], changed_code['cache_key'])
        self.assertNotEqual(original['cache_key'], changed_library['cache_key'])

    def test_manifest_classes_are_canonicalized_and_checked_against_yolo(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            image = root / "images" / "train" / "one.jpg"
            label = root / "labels" / "train" / "one.txt"
            image.parent.mkdir(parents=True)
            label.parent.mkdir(parents=True)
            image.write_bytes(b"not-decoded-by-read-source")
            label.write_text("0 0.5 0.5 0.1 0.1\n", encoding="utf-8")
            manifest = root / "split_manifest.csv"
            with manifest.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(
                    handle,
                    fieldnames=["image", "sha256", "group", "split", "box_count", "classes", "confirmed_negative"],
                )
                writer.writeheader()
                writer.writerow(
                    {
                        "image": "images/train/one.jpg",
                        "sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
                        "group": "G-1",
                        "split": "train",
                        "box_count": "1",
                        "classes": "retningsendring",
                        "confirmed_negative": "False",
                    }
                )
            config = {
                "_source_root": str(root),
                "source": {
                    "split_manifest": "split_manifest.csv",
                    "labels": ["stikkledning", "retningsendring"],
                    "class_ids": {"stikkledning": 0, "retningsendring": 1},
                },
            }
            loaded = read_source(config)
            self.assertEqual(loaded.samples[0].manifest_class_names, ("retningsendring",))
            self.assertTrue(any("avviker fra YOLO-klasser" in error for error in loaded.errors))

    def test_synthetic_smoke_supports_non_two_class_configurations(self) -> None:
        result = synthetic_smoke(
            {
                "training": {"seed": 8},
                "model": {"embedding_dim": 16},
                "source": {"labels": ["a", "b", "c"]},
            }
        )
        self.assertEqual(result["class_names"], ["a", "b", "c"])
        self.assertEqual(result["optimization_steps"], 1)


if __name__ == "__main__":
    unittest.main()
