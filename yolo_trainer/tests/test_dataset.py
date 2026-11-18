from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import yolo_trainer.config as config
from yolo_trainer.config import TrainerError
from yolo_trainer.dataset import build_dataset, load_dataset, verify_fingerprint, verify_locked_files
from yolo_trainer.project import (
    add_frames_to_project,
    confirmed_negatives,
    create_project,
    project_dir,
    project_manifest,
)
from yolo_trainer.training import start_training
from yolo_trainer.video_ingest import frames_root

BOX = "0.50000000 0.50000000 0.10000000 0.10000000"


class WorkspaceTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self._old_workspace = config.WORKSPACE_DIR
        config.WORKSPACE_DIR = Path(self._temp.name) / "workspace"
        self.addCleanup(setattr, config, "WORKSPACE_DIR", self._old_workspace)

    def populate(
        self,
        videos: int = 3,
        class_boxes: int = 20,
        negatives: int = 20,
        unlabeled: int = 0,
    ) -> list[str]:
        video_ids: list[str] = []
        for number in range(videos):
            identifier = f"vid{number}"
            video_ids.append(identifier)
            folder = frames_root() / identifier
            folder.mkdir(parents=True)
            entries = []
            total = class_boxes * 4 + negatives + unlabeled
            for index in range(total):
                path = folder / f"frame_{index:09d}.jpg"
                path.write_bytes(f"jpeg-{identifier}-{index}".encode("utf-8"))
                entries.append(
                    {
                        "name": path.name,
                        "relative": f"frames/{identifier}/{path.name}",
                        "video": f"C:/fake/{identifier}.mp4",
                        "video_id": identifier,
                        "source_frame": index * 50,
                        "timestamp_s": index * 2.0,
                        "status": "candidate",
                        "blur": 120.0,
                        "dhash": f"{index:016x}",
                        "sha256": config.sha256_file(path),
                        "file": str(path),
                    }
                )
            manifest = folder / "manifest.jsonl"
            manifest.write_text(
                "".join(json.dumps(entry, sort_keys=True) + "\n" for entry in entries),
                encoding="utf-8",
            )
        return video_ids

    def make_project(self, name: str = "proj", **kwargs: int) -> None:
        video_ids = self.populate(**kwargs)
        create_project(name, video_ids=video_ids)
        labels = project_dir(name) / "labels"
        for row in project_manifest(name):
            index = int(row["source_frame"]) // 50
            stem = row["stem"]
            class_boxes = kwargs.get("class_boxes", 20)
            negatives = kwargs.get("negatives", 20)
            if index < class_boxes * 4:
                (labels / f"{stem}.txt").write_text(
                    f"{index % 4} {BOX}\n", encoding="utf-8", newline="\n"
                )
            elif index < class_boxes * 4 + negatives:
                (labels / f"{stem}.txt").write_text("", encoding="utf-8", newline="\n")


class ProjectExtensionTests(WorkspaceTestCase):
    def _add_frames(self, video_id: str, count: int = 1) -> None:
        folder = frames_root() / video_id
        folder.mkdir(parents=True)
        entries = []
        for index in range(count):
            path = folder / f"frame_{index:09d}.jpg"
            path.write_bytes(f"jpeg-{video_id}-{index}".encode("utf-8"))
            entries.append(
                {
                    "name": path.name,
                    "relative": f"frames/{video_id}/{path.name}",
                    "video": f"C:/fake/{video_id}.mp4",
                    "video_id": video_id,
                    "source_frame": index * 50,
                    "timestamp_s": index * 2.0,
                    "status": "candidate",
                    "blur": 120.0,
                    "dhash": f"{index:016x}",
                    "sha256": config.sha256_file(path),
                    "file": str(path),
                }
            )
        (folder / "manifest.jsonl").write_text(
            "".join(json.dumps(entry, sort_keys=True) + "\n" for entry in entries),
            encoding="utf-8",
        )

    def test_extension_adds_new_frames_once(self) -> None:
        self.make_project(videos=1, class_boxes=2, negatives=2)
        before = len(project_manifest("proj"))
        self._add_frames("vid-extra", count=2)

        first = add_frames_to_project("proj")
        self.assertEqual(first["added"], 2)
        self.assertEqual(first["images"], before + 2)
        self.assertEqual(len(project_manifest("proj")), before + 2)

        again = add_frames_to_project("proj")
        self.assertEqual(again["added"], 0)
        self.assertEqual(again["images"], before + 2)
        self.assertEqual(len(project_manifest("proj")), before + 2)

    def test_extension_requires_existing_project(self) -> None:
        self.populate(videos=1)
        with self.assertRaises(TrainerError) as caught:
            add_frames_to_project("finnes-ikke")
        self.assertEqual(caught.exception.status_code, 404)


class BuildDatasetTests(WorkspaceTestCase):
    def test_build_passes_gate_and_locks_the_split(self) -> None:
        self.make_project()
        result = build_dataset("proj", dataset_id="ds-pass", seed=42)

        gate = result["gate"]
        self.assertTrue(gate["passed"], gate["failures"])
        self.assertEqual(gate["totals"]["boxes"], 240)
        self.assertEqual(gate["totals"]["negatives"], 60)
        for split in ("train", "val", "test"):
            self.assertEqual(gate["counts"][split]["images"], 100)
            self.assertEqual(gate["counts"][split]["negatives"], 20)

        groups = result["manifest"]["groups"]
        self.assertEqual(len(groups), 3)
        self.assertEqual(sorted(groups.values()), ["test", "train", "val"])

        dataset = load_dataset("ds-pass")
        self.assertEqual(verify_locked_files(dataset), [])
        verify_fingerprint(dataset)
        self.assertTrue(dataset["data_yaml"].is_file())
        self.assertIn("stikkledning", dataset["data_yaml"].read_text(encoding="utf-8"))
        self.assertIn("fingerprint", gate)
        self.assertEqual(gate["loadedTestCount"], 100)

        again = build_dataset("proj", dataset_id="ds-pass-2", seed=42)
        self.assertEqual(again["manifest"]["groups"], groups)

        with self.assertRaises(TrainerError) as raised:
            build_dataset("proj", dataset_id="ds-pass", seed=42)
        self.assertEqual(raised.exception.status_code, 409)

    def test_tampered_locked_file_is_detected(self) -> None:
        self.make_project()
        build_dataset("proj", dataset_id="ds-tamper", seed=7)
        dataset = load_dataset("ds-tamper")
        labels = [key for key in dataset["manifest"]["splits"]["val"]["files"] if key.startswith("labels/")]
        self.assertTrue(labels)
        target = dataset["path"] / labels[0]
        target.write_text(f"1 {BOX}\n", encoding="utf-8", newline="\n")

        problems = verify_locked_files(dataset)
        self.assertTrue(any("Endret fil" in problem for problem in problems))
        with self.assertRaises(TrainerError):
            verify_fingerprint(dataset)

    def test_unlabeled_images_are_excluded_not_negative(self) -> None:
        self.make_project(class_boxes=2, negatives=2, unlabeled=6)
        result = build_dataset("proj", dataset_id="ds-unlabeled", seed=42)

        self.assertFalse(result["gate"]["passed"])
        self.assertEqual(result["gate"]["totals"]["unlabeled"], 18)
        self.assertEqual(result["gate"]["totals"]["images"], 30)
        self.assertEqual(result["gate"]["totals"]["negatives"], 6)
        stats = json.loads(
            (Path(result["path"]) / "dataset_stats.json").read_text(encoding="utf-8")
        )
        self.assertEqual(stats["excludedUnclear"], 0)
        for split in ("train", "val", "test"):
            self.assertEqual(result["gate"]["counts"][split]["images"], 10)

    def test_negative_marker_with_boxes_is_rejected(self) -> None:
        self.make_project()
        row = project_manifest("proj")[0]
        marker = project_dir("proj") / "annotations" / "confirmed_negatives.txt"
        marker.write_text(row["stem"] + "\n", encoding="utf-8", newline="\n")
        self.assertIn(row["stem"], confirmed_negatives("proj"))

        with self.assertRaises(TrainerError) as raised:
            build_dataset("proj", dataset_id="ds-conflict", seed=42)
        self.assertIn("både", raised.exception.detail)

    def test_invalid_label_line_is_rejected(self) -> None:
        self.make_project()
        row = project_manifest("proj")[0]
        (project_dir("proj") / "labels" / f"{row['stem']}.txt").write_text(
            f"0 {BOX} 99\n", encoding="utf-8", newline="\n"
        )
        with self.assertRaises(TrainerError) as raised:
            build_dataset("proj", dataset_id="ds-bad-label", seed=42)
        self.assertIn("forventet 5 felt", raised.exception.detail)

    def test_identical_images_across_videos_are_rejected(self) -> None:
        self.make_project()
        rows = project_manifest("proj")
        first = rows[0]
        other = next(row for row in rows if row["video_id"] != first["video_id"])
        source = project_dir("proj") / "images" / first["image"]
        target = project_dir("proj") / "images" / other["image"]
        target.write_bytes(source.read_bytes())

        with self.assertRaises(TrainerError) as raised:
            build_dataset("proj", dataset_id="ds-duplicate", seed=42)
        self.assertEqual(raised.exception.status_code, 409)
        self.assertIn("lekke", raised.exception.detail)

    def test_fewer_than_three_videos_is_rejected(self) -> None:
        self.make_project(videos=2)
        with self.assertRaises(TrainerError) as raised:
            build_dataset("proj", dataset_id="ds-few", seed=42)
        self.assertEqual(raised.exception.status_code, 409)
        self.assertIn("minst 3", raised.exception.detail)


class TrainingGateTests(WorkspaceTestCase):
    def test_training_refused_when_gate_failed(self) -> None:
        self.make_project(class_boxes=2, negatives=2)
        result = build_dataset("proj", dataset_id="ds-small", seed=42)
        self.assertFalse(result["gate"]["passed"])

        with self.assertRaises(TrainerError) as raised:
            start_training({"dataset_id": "ds-small"})
        self.assertEqual(raised.exception.status_code, 409)
        self.assertIn("Fryseporten", raised.exception.detail)

        runs = config.runs_root()
        self.assertEqual([path for path in runs.iterdir() if path.is_dir()], [])


if __name__ == "__main__":
    unittest.main()
