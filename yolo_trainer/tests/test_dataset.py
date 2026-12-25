from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import yolo_trainer.config as config
from yolo_trainer.config import TrainerError
from yolo_trainer.dataset import build_dataset, load_dataset, verify_fingerprint, verify_locked_files
from yolo_trainer.inspection_groups import GroupRow, resolve_split_groups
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

    def make_project(
        self,
        name: str = "proj",
        groups: dict[str, str] | None = None,
        write_groups: bool = True,
        **kwargs: int,
    ) -> None:
        """Lag et merket prosjekt.

        Negative bilder får tom label-fil *og* oppføring i
        confirmed_negatives.txt, slik regelen krever. Som standard får hver
        video sin egen inspeksjonsgruppe; ``groups`` overstyrer.
        """
        video_ids = self.populate(**kwargs)
        create_project(name, video_ids=video_ids)
        labels = project_dir(name) / "labels"
        negative_stems: list[str] = []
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
                negative_stems.append(stem)
        marker = project_dir(name) / "annotations" / "confirmed_negatives.txt"
        with marker.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write("".join(f"{stem}\n" for stem in negative_stems))
        if write_groups:
            mapping = groups or {video: f"INSP{number:02d}" for number, video in enumerate(video_ids)}
            self.write_groups(name, [(video, group, "") for video, group in mapping.items()])

    def write_groups(self, name: str, rows: list[tuple[str, str, str]]) -> None:
        path = project_dir(name) / "annotations" / "inspection_groups.csv"
        path.write_text(
            "video_id,inspeksjonsgruppe,video_key\n"
            + "".join(f"{video},{group},{key}\n" for video, group, key in rows),
            encoding="utf-8",
            newline="\n",
        )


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
        self.assertEqual(stats["emptyLabelUnconfirmed"], 0)
        for split in ("train", "val", "test"):
            self.assertEqual(result["gate"]["counts"][split]["images"], 10)

    def test_negative_marker_with_boxes_is_rejected(self) -> None:
        self.make_project()
        row = project_manifest("proj")[0]
        marker = project_dir("proj") / "annotations" / "confirmed_negatives.txt"
        with marker.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(row["stem"] + "\n")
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


SHA_A = "a" * 64
SHA_B = "b" * 64


class NegativeRuleTests(WorkspaceTestCase):
    def test_empty_label_without_marker_is_not_negative(self) -> None:
        self.make_project(class_boxes=2, negatives=2)
        marker = project_dir("proj") / "annotations" / "confirmed_negatives.txt"
        marker.write_text("# ingen bekreftede negative\n", encoding="utf-8", newline="\n")

        result = build_dataset("proj", dataset_id="ds-empty", seed=42)

        totals = result["gate"]["totals"]
        self.assertEqual(totals["negatives"], 0)
        self.assertEqual(totals["emptyLabelUnconfirmed"], 6)
        self.assertEqual(totals["images"], 24)
        self.assertTrue(
            any("negative" in failure for failure in result["gate"]["failures"]),
            result["gate"]["failures"],
        )
        listed = (Path(result["path"]) / "empty_label_unconfirmed.txt").read_text(encoding="utf-8")
        stems = [line for line in listed.splitlines() if line and not line.startswith("#")]
        self.assertEqual(len(stems), 6)
        files = [
            key
            for split in result["manifest"]["splits"].values()
            for key in split["files"]
        ]
        self.assertFalse(any(stem in key for stem in stems for key in files))

    def test_marked_negative_counts_with_or_without_label_file(self) -> None:
        self.make_project(class_boxes=2, negatives=2)
        rows = project_manifest("proj")
        negative = next(
            row for row in rows if int(row["source_frame"]) // 50 == 2 * 4
        )
        (project_dir("proj") / "labels" / f"{negative['stem']}.txt").unlink()

        result = build_dataset("proj", dataset_id="ds-marked", seed=42)

        self.assertEqual(result["gate"]["totals"]["negatives"], 6)
        self.assertEqual(result["gate"]["totals"]["emptyLabelUnconfirmed"], 0)
        self.assertFalse((Path(result["path"]) / "empty_label_unconfirmed.txt").exists())

    def test_new_project_documents_the_rules(self) -> None:
        self.populate(videos=1, class_boxes=1, negatives=1)
        create_project("ny", video_ids=["vid0"])
        annotations = project_dir("ny") / "annotations"
        self.assertEqual(
            (annotations / "inspection_groups.csv").read_text(encoding="utf-8"),
            "video_id,inspeksjonsgruppe,video_key\n",
        )
        readme = (project_dir("ny") / "README.txt").read_text(encoding="utf-8")
        self.assertIn("En tom label-fil alene er ikke nok", readme)
        self.assertNotIn("lagre tom label-fil", readme)


class InspectionSplitTests(WorkspaceTestCase):
    def _files_by_video(self, result: dict) -> dict[str, set[str]]:
        dataset = load_dataset(result["datasetID"])
        video_groups = dataset["manifest"]["videoGroups"]
        assignment = dataset["manifest"]["groups"]
        return {video: {assignment[group]} for video, group in video_groups.items()}

    def test_videos_from_same_inspection_share_split(self) -> None:
        self.make_project(videos=4, groups={"vid0": "ZZ9001", "vid1": "ZZ9001", "vid2": "ZZ9002", "vid3": "ZZ9003"})
        result = build_dataset("proj", dataset_id="ds-insp", seed=42)

        self.assertTrue(result["gate"]["passed"], result["gate"]["failures"])
        manifest = result["manifest"]
        self.assertEqual(manifest["videoGroups"]["vid0"], "ZZ9001")
        self.assertEqual(manifest["videoGroups"]["vid1"], "ZZ9001")
        self.assertEqual(sorted(manifest["groups"]), ["ZZ9001", "ZZ9002", "ZZ9003"])
        splits = self._files_by_video(result)
        self.assertEqual(splits["vid0"], splits["vid1"])
        grouping = result["gate"]["splitGrouping"]
        self.assertEqual(grouping["basis"], "inspeksjon")
        self.assertEqual(grouping["videos"], 4)
        self.assertEqual(grouping["splitGroups"], 3)
        self.assertEqual(grouping["videosWithoutInspectionGroup"], 0)

    def test_missing_mapping_is_rejected(self) -> None:
        self.make_project(write_groups=False)
        with self.assertRaises(TrainerError) as raised:
            build_dataset("proj", dataset_id="ds-nomap", seed=42)
        self.assertEqual(raised.exception.status_code, 409)
        self.assertIn("3 av 3 videoer mangler inspeksjonsgruppe", raised.exception.detail)
        self.assertFalse((config.datasets_root() / "ds-nomap" / "images").exists())

    def test_partial_mapping_is_rejected(self) -> None:
        self.make_project(groups={"vid0": "ZZ9001", "vid1": "ZZ9002"})
        with self.assertRaises(TrainerError) as raised:
            build_dataset("proj", dataset_id="ds-partial", seed=42)
        self.assertIn("1 av 3 videoer", raised.exception.detail)

    def test_allow_video_split_builds_but_gate_fails_and_training_is_refused(self) -> None:
        self.make_project(write_groups=False)
        result = build_dataset("proj", dataset_id="ds-videosplit", seed=42, allow_video_split=True)

        gate = result["gate"]
        self.assertFalse(gate["passed"])
        self.assertTrue(any("per videofil" in failure for failure in gate["failures"]))
        self.assertEqual(gate["splitGrouping"]["basis"], "delvis_videofil")
        self.assertEqual(gate["splitGrouping"]["videosWithoutInspectionGroup"], 3)
        stored = load_dataset("ds-videosplit")["gate"]
        self.assertFalse(stored["passed"])

        with self.assertRaises(TrainerError) as raised:
            start_training({"dataset_id": "ds-videosplit"})
        self.assertEqual(raised.exception.status_code, 409)

    def test_shared_video_key_merges_groups(self) -> None:
        self.make_project(videos=4, write_groups=False)
        self.write_groups(
            "proj",
            [
                ("vid0", "ZZ9001", SHA_A),
                ("vid1", "ZZ9009", SHA_A.upper()),
                ("vid2", "ZZ9002", ""),
                ("vid3", "ZZ9003", "V-0000000000000001"),
            ],
        )
        result = build_dataset("proj", dataset_id="ds-key", seed=42)

        manifest = result["manifest"]
        self.assertEqual(manifest["videoGroups"]["vid1"], "ZZ9001")
        self.assertEqual(manifest["groupAliases"]["ZZ9009"], "ZZ9001")
        self.assertEqual(result["gate"]["splitGrouping"]["mergedGroups"], 1)
        splits = self._files_by_video(result)
        self.assertEqual(splits["vid0"], splits["vid1"])

    def test_video_in_two_inspections_merges_them(self) -> None:
        self.make_project(videos=4, write_groups=False)
        self.write_groups(
            "proj",
            [
                ("vid0", "ZZ9005", ""),
                ("vid0", "ZZ9001", ""),
                ("vid1", "ZZ9005", ""),
                ("vid2", "ZZ9002", ""),
                ("vid3", "ZZ9003", ""),
            ],
        )
        result = build_dataset("proj", dataset_id="ds-two", seed=42)

        grouping = result["gate"]["splitGrouping"]
        self.assertEqual(grouping["videosInSeveralGroups"], 1)
        self.assertEqual(result["manifest"]["videoGroups"]["vid1"], "ZZ9001")
        splits = self._files_by_video(result)
        self.assertEqual(splits["vid0"], splits["vid1"])

    def test_video_outside_dataset_still_connects_groups(self) -> None:
        # v2 har ingen bilder i datasettet, men viser at A og B er samme inspeksjon.
        def resolve(rows):
            return resolve_split_groups(
                {"v1", "v3"}, rows, allow_video_fallback=False, path=Path("inspection_groups.csv")
            )

        by_video = resolve([GroupRow(2, "v1", "A", None), GroupRow(3, "v2", "A", None),
                            GroupRow(4, "v2", "B", None), GroupRow(5, "v3", "B", None)])
        by_key = resolve([GroupRow(2, "v1", "A", None), GroupRow(3, "v2", "A", "k"),
                          GroupRow(4, "v4", "B", "k"), GroupRow(5, "v3", "B", None)])
        for result in (by_video, by_key):
            self.assertEqual(result.split_group, {"v1": "A", "v3": "A"})
            self.assertEqual(result.aliases, {"A": "A", "B": "A"})
            self.assertEqual(result.merged_groups, 1)

    def test_conflicting_video_keys_are_rejected(self) -> None:
        self.make_project(write_groups=False)
        self.write_groups(
            "proj",
            [
                ("vid0", "ZZ9001", SHA_A),
                ("vid0", "ZZ9001", SHA_B),
                ("vid1", "ZZ9002", ""),
                ("vid2", "ZZ9003", ""),
            ],
        )
        with self.assertRaises(TrainerError) as raised:
            build_dataset("proj", dataset_id="ds-conflict-key", seed=42)
        self.assertEqual(raised.exception.status_code, 409)
        self.assertIn("to ulike video_key", raised.exception.detail)

    def test_invalid_rows_are_rejected_with_line_numbers(self) -> None:
        self.make_project(write_groups=False)
        self.write_groups(
            "proj",
            [
                ("vid0", "ZZ9001", "ikke-en-nokkel"),
                ("vid1", "ugyldig gruppe", ""),
                ("vid2", "ZZ9003", ""),
            ],
        )
        with self.assertRaises(TrainerError) as raised:
            build_dataset("proj", dataset_id="ds-invalid", seed=42)
        detail = raised.exception.detail
        self.assertIn("linje 2", detail)
        self.assertIn("linje 3", detail)
        self.assertNotIn("ugyldig gruppe", detail)

    def test_identical_images_within_one_inspection_are_allowed(self) -> None:
        self.make_project(videos=4, groups={"vid0": "ZZ9001", "vid1": "ZZ9001", "vid2": "ZZ9002", "vid3": "ZZ9003"})
        rows = project_manifest("proj")
        first = next(row for row in rows if row["video_id"] == "vid0")
        other = next(row for row in rows if row["video_id"] == "vid1")
        source = project_dir("proj") / "images" / first["image"]
        (project_dir("proj") / "images" / other["image"]).write_bytes(source.read_bytes())

        result = build_dataset("proj", dataset_id="ds-same-insp", seed=42)
        self.assertTrue(result["gate"]["passed"], result["gate"]["failures"])

    def test_mapping_change_changes_fingerprint(self) -> None:
        self.make_project(videos=4, groups={"vid0": "ZZ9001", "vid1": "ZZ9001", "vid2": "ZZ9002", "vid3": "ZZ9003"})
        first = build_dataset("proj", dataset_id="ds-fp-1", seed=42)
        self.write_groups(
            "proj",
            [("vid0", "ZZ9001", ""), ("vid1", "ZZ9004", ""), ("vid2", "ZZ9002", ""), ("vid3", "ZZ9003", "")],
        )
        second = build_dataset("proj", dataset_id="ds-fp-2", seed=42)
        self.assertNotEqual(first["fingerprint"], second["fingerprint"])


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
