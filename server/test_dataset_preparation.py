import base64
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from dataset_preparation import (
    DatasetPreparationError,
    SPLITS,
    prepare_detection_dataset,
    prepare_tk_re_dataset,
    split_for_group,
    validate_frozen_manifest,
)


def image_url(red: int, green: int, blue: int) -> str:
    image = Image.new("RGB", (64, 48), (red % 256, green % 256, blue % 256))
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def group_for(split: str, seed: int, suffix: str) -> str:
    for index in range(10_000):
        group = f"{suffix}-{index}"
        if split_for_group(group, seed) == split:
            return group
    raise AssertionError(f"fant ingen gruppe for {split}")


def valid_entries(seed: int = 20260820, classes=("stikkledning", "retningsendring")):
    groups = {
        split: group_for(split, seed, f"inspection-{split}")
        for split in SPLITS
    }
    split_counts = {"train": 14, "val": 3, "test": 3}
    entries = []
    serial = 0
    for class_index, class_name in enumerate(classes):
        for split, count in split_counts.items():
            for _ in range(count):
                serial += 1
                entries.append({
                    "image_url": image_url(serial, class_index * 70, serial * 3),
                    "observation_type": class_name,
                    "bbox": {"cx": 0.5, "cy": 0.5, "w": 0.2, "h": 0.2},
                    "group_id": groups[split],
                    "verified": True,
                })
    for split_index, (split, count) in enumerate(split_counts.items()):
        for _ in range(count):
            serial += 1
            entries.append({
                "image_url": image_url(serial, 210 + split_index, serial * 5),
                "observation_type": "normal",
                "group_id": groups[split],
                "verified": True,
                "negative_confirmed": True,
            })
    return entries


class DatasetPreparationTests(unittest.TestCase):
    def test_writes_leak_free_two_class_dataset_and_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            summary = prepare_tk_re_dataset(valid_entries(), root)

            self.assertEqual(summary["class_counts"], {
                "retningsendring": 20,
                "stikkledning": 20,
            })
            self.assertEqual(summary["unique_images"], 60)
            self.assertEqual(summary["confirmed_negatives"], 20)
            self.assertEqual(set(summary["splits"]), set(SPLITS))
            self.assertTrue(all(summary["splits"][split]["groups"] >= 1 for split in SPLITS))
            self.assertIn("test: images/test", (root / "data.yaml").read_text(encoding="utf-8"))

            with (root / "split_manifest.csv").open(newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            group_splits = {}
            for row in rows:
                previous = group_splits.setdefault(row["group"], row["split"])
                self.assertEqual(previous, row["split"])
            self.assertEqual(len(rows), 60)
            self.assertEqual(
                json.loads((root / "dataset_summary.json").read_text(encoding="utf-8"))["split_seed"],
                20260820,
            )

            manifest = {
                "splitSeed": summary["split_seed"],
                "trainingSeed": 42,
                "taxonomyVersion": summary["taxonomy_version"],
                "classMap": {"0": "stikkledning", "1": "retningsendring"},
                "evaluationKeyByClass": summary["evaluation_key_by_class"],
                "operationalAggregates": summary["operational_aggregates"],
                "freezePolicy": summary["freeze_policy"],
                "classCounts": summary["class_counts"],
                "confirmedNegatives": summary["confirmed_negatives"],
                "groupSplit": summary["group_split"],
                "splits": {
                    split: {
                        "images": values["images"],
                        "groups": values["groups"],
                        "negatives": values["confirmed_negatives"],
                        "classes": values["classes"],
                    }
                    for split, values in summary["splits"].items()
                },
            }
            validate_frozen_manifest(summary, manifest, summary["split_seed"])
            manifest["classCounts"] = {"stikkledning": 21, "retningsendring": 20}
            with self.assertRaisesRegex(DatasetPreparationError, "klassetall"):
                validate_frozen_manifest(summary, manifest, summary["split_seed"])

    def test_positive_without_explicit_box_is_rejected_not_invented(self):
        entries = valid_entries()
        entries[0]["bbox"] = None
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(DatasetPreparationError, "mangler eksplisitt boks"):
                prepare_tk_re_dataset(entries, Path(tmp))

    def test_large_and_pixel_thin_boxes_are_rejected(self):
        for bbox, message in (
            ({"cx": 0.5, "cy": 0.5, "w": 0.8, "h": 0.8}, "for stor"),
            ({"cx": 0.5, "cy": 0.5, "w": 0.2, "h": 0.01}, "under fire"),
        ):
            entries = valid_entries()
            entries[0]["bbox"] = bbox
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaisesRegex(DatasetPreparationError, message):
                    prepare_tk_re_dataset(entries, Path(tmp))

    def test_unconfirmed_normal_is_not_used_as_negative(self):
        entries = valid_entries()
        entries[-1]["negative_confirmed"] = False
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(DatasetPreparationError, "normalbilder: 19/20"):
                prepare_tk_re_dataset(entries, Path(tmp))

    def test_exact_duplicate_annotations_are_merged_into_one_image(self):
        entries = valid_entries()
        duplicate = dict(entries[0])
        entries.append(duplicate)
        with tempfile.TemporaryDirectory() as tmp:
            summary = prepare_tk_re_dataset(entries, Path(tmp))
            self.assertEqual(summary["unique_images"], 60)
            self.assertEqual(summary["class_counts"]["stikkledning"], 20)

    def test_classes_under_twenty_are_rejected(self):
        entries = [entry for entry in valid_entries() if entry["observation_type"] != "stikkledning"]
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(DatasetPreparationError, "stikkledning=0"):
                prepare_tk_re_dataset(entries, Path(tmp))

    def test_identical_image_cannot_be_normal_and_positive(self):
        entries = valid_entries()
        entries.append({
            "image_url": entries[0]["image_url"],
            "observation_type": "normal",
            "group_id": entries[0]["group_id"],
            "verified": True,
            "negative_confirmed": True,
        })
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(DatasetPreparationError, "både normal og positivt funn"):
                prepare_tk_re_dataset(entries, Path(tmp))

    def test_four_class_taxonomy_uses_shared_ids_and_freeze_policy(self):
        classes = ("stikkledning", "retningsendring", "rorbrudd", "skjot_forsk")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            summary = prepare_detection_dataset(
                valid_entries(classes=classes),
                root,
                taxonomy_version="pipe-findings-v2-draft",
            )

            self.assertEqual(summary["classes"], list(classes))
            self.assertEqual(summary["class_map"], {
                "0": "stikkledning", "1": "retningsendring", "2": "rorbrudd", "3": "skjot_forsk",
            })
            self.assertEqual(summary["operational_aggregates"], {
                "FP": ["stikkledning", "retningsendring"],
            })
            self.assertEqual(summary["class_counts"], {class_name: 20 for class_name in sorted(classes)})
            self.assertEqual(summary["confirmed_negatives"], 20)
            self.assertIn("  2: rorbrudd", (root / "data.yaml").read_text(encoding="utf-8"))
            self.assertIn("  3: skjot_forsk", (root / "data.yaml").read_text(encoding="utf-8"))

            manifest = {
                "splitSeed": summary["split_seed"],
                "trainingSeed": 42,
                "taxonomyVersion": summary["taxonomy_version"],
                "classMap": summary["class_map"],
                "evaluationKeyByClass": summary["evaluation_key_by_class"],
                "operationalAggregates": summary["operational_aggregates"],
                "freezePolicy": summary["freeze_policy"],
                "classCounts": summary["class_counts"],
                "confirmedNegatives": summary["confirmed_negatives"],
                "groupSplit": summary["group_split"],
                "splits": {
                    split: {
                        "images": values["images"],
                        "groups": values["groups"],
                        "negatives": values["confirmed_negatives"],
                        "classes": values["classes"],
                    }
                    for split, values in summary["splits"].items()
                },
            }
            validate_frozen_manifest(summary, manifest, summary["split_seed"])


if __name__ == "__main__":
    unittest.main()


class VideoIdentityTests(unittest.TestCase):
    def test_transitive_video_aliases_merge_before_split(self):
        entries = valid_entries()
        train = next(e["group_id"] for e in entries if split_for_group(e["group_id"], 20260820) == "train")
        alias = group_for("test", 20260820, "zz-alias")
        second_alias = group_for("val", 20260820, "zz-second")
        entries[0].update(video_id="V-0000000000000001", video_sha256="a"*64)
        entries[1].update(group_id=alias, video_sha256="a"*64)
        entries[2].update(group_id=alias, video_id="V-0000000000000002", video_sha256="b"*64)
        entries[3].update(group_id=second_alias, video_id="V-0000000000000002")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            summary = prepare_tk_re_dataset(entries, root)
            self.assertEqual(summary["group_aliases"][alias], train)
            self.assertEqual(summary["group_aliases"][second_alias], train)
            self.assertEqual(summary["video_identity"], {"imagesWithIdentity": 4, "imagesWithoutIdentity": 56})
            with (root / "split_manifest.csv").open(newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual({r["split"] for r in rows if r["video_id"] or r["video_sha256"]}, {"train"})

    def test_conflicting_video_id_fails_before_export(self):
        entries = valid_entries()
        entries[0].update(video_id="V-0000000000000001", video_sha256="a"*64)
        entries[1].update(video_id="V-0000000000000001", video_sha256="b"*64)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaisesRegex(DatasetPreparationError, "1:1"):
                prepare_tk_re_dataset(entries, root)
            self.assertFalse((root / "split_manifest.csv").exists())

    def test_report_missing_identity_or_unconfirmed_ambiguity_fails(self):
        for fields in [
            {"report_group":"RPT-001", "video_link_status":"entydig"},
            {"report_group":"RPT-001", "video_link_status":"tvetydig", "video_id":"V-0000000000000001", "video_sha256":"a"*64},
        ]:
            with self.subTest(fields=fields), tempfile.TemporaryDirectory() as tmp:
                entries = valid_entries()
                entries[0].update(fields)
                with self.assertRaises(DatasetPreparationError):
                    prepare_tk_re_dataset(entries, Path(tmp))

    def test_unresolved_report_video_is_rejected_even_with_confirmation(self):
        for status in ("ukjent", "mangler", "entydig", "tvetydig"):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as tmp:
                entries = valid_entries()
                entries[0].update(video_link_status=status, report_group="RPT-0001", video_link_confirmed=True)
                with self.assertRaisesRegex(DatasetPreparationError, "videoidentitet"):
                    prepare_tk_re_dataset(entries, Path(tmp))
        with tempfile.TemporaryDirectory() as tmp:
            entries = valid_entries()
            entries[0].update(video_link_status="ukjent", video_id="V-0000000000000001",
                              video_sha256="a"*64, video_link_confirmed=True)
            with self.assertRaisesRegex(DatasetPreparationError, "uavklart videoidentitet"):
                prepare_tk_re_dataset(entries, Path(tmp))
