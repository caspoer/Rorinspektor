from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

import yolo_trainer.config as config
from yolo_trainer.video_ingest import extract, frame_entries

HAS_CV2 = importlib.util.find_spec("cv2") is not None
HAS_NUMPY = importlib.util.find_spec("numpy") is not None


@unittest.skipUnless(HAS_CV2 and HAS_NUMPY, "opencv/numpy er ikke installert")
class ExtractVideoTests(unittest.TestCase):
    def setUp(self) -> None:
        import cv2  # noqa: PLC0415
        import numpy as np  # noqa: PLC0415

        self.cv2 = cv2
        self.np = np
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self._old_workspace = config.WORKSPACE_DIR
        config.WORKSPACE_DIR = Path(self._temp.name) / "workspace"
        self.addCleanup(setattr, config, "WORKSPACE_DIR", self._old_workspace)
        self.root = Path(self._temp.name) / "videoer"
        self.root.mkdir()

    def _write_video(self, name: str, uniform: bool = False) -> Path:
        path = self.root / name
        writer = self.cv2.VideoWriter(
            str(path), self.cv2.VideoWriter_fourcc(*"mp4v"), 30.0, (320, 240)
        )
        if not writer.isOpened():
            self.skipTest("VideoWriter (mp4v) er utilgjengelig i dette miljøet")
        try:
            for index in range(60):
                if uniform:
                    frame = self.np.full((240, 320, 3), 128, dtype=self.np.uint8)
                else:
                    frame = self.np.fromfunction(
                        lambda y, x, _c: ((x * 3 + index * 7) % 256).astype(self.np.uint8),
                        (240, 320, 3),
                        dtype=int,
                    )
                    self.cv2.rectangle(
                        frame,
                        (10 + index * 4, 40 + index * 2),
                        (60 + index * 4, 90 + index * 2),
                        (255, 255, 255),
                        -1,
                    )
                writer.write(frame)
        finally:
            writer.release()
        if not path.is_file() or path.stat().st_size == 0:
            self.skipTest("Kunne ikke skrive testsvideo")
        return path

    def test_extract_saves_candidates_with_provenance_and_reuses_cache(self) -> None:
        video = self._write_video("inspeksjon.mp4")
        first = extract(
            [video],
            self.root,
            stride_seconds=0.5,
            max_frames_per_video=10,
            start_fraction=0.0,
            end_fraction=1.0,
            min_seconds=0.0,
            dedup_distance=0,
            blur_threshold=0.0,
            jpeg_quality=90,
            seed=42,
        )
        totals = first["totals"]
        self.assertGreater(totals["saved"], 0)
        self.assertEqual(totals["unreadable"], 0)
        videos = frame_entries(first["results"][0]["video_id"])
        candidates = [entry for entry in videos if entry["status"] == "candidate"]
        self.assertEqual(len(candidates), totals["saved"])
        for entry in candidates:
            image = Path(entry["file"])
            self.assertTrue(image.is_file())
            self.assertTrue(entry["video_id"])
            self.assertGreaterEqual(entry["source_frame"], 0)
            self.assertAlmostEqual(
                entry["timestamp_s"], entry["source_frame"] / 30.0, places=3
            )
            self.assertEqual(entry["sha256"], config.sha256_file(image))
        self.assertTrue((config.workspace() / "videos.jsonl").is_file())

        second = extract(
            [video],
            self.root,
            stride_seconds=0.5,
            max_frames_per_video=10,
            start_fraction=0.0,
            end_fraction=1.0,
            min_seconds=0.0,
            dedup_distance=0,
            blur_threshold=0.0,
            jpeg_quality=90,
            seed=42,
        )
        self.assertEqual(second["totals"]["saved"], totals["saved"])
        cached = frame_entries(second["results"][0]["video_id"])
        self.assertEqual(len(cached), len(videos))
        self.assertEqual(
            [entry["name"] for entry in cached], [entry["name"] for entry in videos]
        )

    def test_uniform_video_is_excluded_not_negative(self) -> None:
        video = self._write_video("uklart.mp4", uniform=True)
        result = extract(
            [video],
            self.root,
            stride_seconds=0.5,
            max_frames_per_video=10,
            start_fraction=0.0,
            end_fraction=1.0,
            min_seconds=0.0,
            dedup_distance=3,
            blur_threshold=40.0,
            jpeg_quality=90,
            seed=42,
        )
        self.assertEqual(result["totals"]["saved"], 0)
        self.assertGreater(result["totals"]["excluded_blur"], 0)
        entries = frame_entries(result["results"][0]["video_id"])
        self.assertTrue(entries)
        for entry in entries:
            self.assertEqual(entry["status"], "exclude_blur")
            self.assertIsNone(entry["file"])


if __name__ == "__main__":
    unittest.main()
