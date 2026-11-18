from __future__ import annotations

import importlib.util
import unittest

from yolo_trainer.video_ingest import hamming64, sample_indices

HAS_NUMPY = importlib.util.find_spec("numpy") is not None
HAS_CV2 = importlib.util.find_spec("cv2") is not None


class HammingTests(unittest.TestCase):
    def test_identical_hashes_have_zero_distance(self) -> None:
        self.assertEqual(hamming64(0xDEADBEEF, 0xDEADBEEF), 0)

    def test_single_bit_difference(self) -> None:
        self.assertEqual(hamming64(0b1000, 0b0000), 1)

    def test_multiple_bits(self) -> None:
        self.assertEqual(hamming64(0b1011, 0b0000), 3)


class SampleIndicesTests(unittest.TestCase):
    def test_stride_uses_fps(self) -> None:
        indices = sample_indices(
            frame_count=1000,
            fps=25.0,
            stride_seconds=2.0,
            max_frames=100,
            start_fraction=0.0,
            end_fraction=1.0,
            min_seconds=0.0,
            seed=42,
            identifier="video",
        )
        self.assertEqual(indices[:3], [0, 50, 100])
        self.assertTrue(all(index % 50 == 0 for index in indices))

    def test_min_seconds_shifts_start(self) -> None:
        indices = sample_indices(
            frame_count=1000,
            fps=25.0,
            stride_seconds=1.0,
            max_frames=100,
            start_fraction=0.0,
            end_fraction=0.2,
            min_seconds=2.0,
            seed=42,
            identifier="video",
        )
        self.assertEqual(indices[0], 50)
        self.assertLess(indices[-1], 200)

    def test_fraction_window(self) -> None:
        indices = sample_indices(
            frame_count=1000,
            fps=10.0,
            stride_seconds=1.0,
            max_frames=1000,
            start_fraction=0.5,
            end_fraction=0.6,
            min_seconds=0.0,
            seed=7,
            identifier="video",
        )
        self.assertEqual(indices[0], 500)
        self.assertEqual(indices[-1], 590)

    def test_cap_is_deterministic_and_sorted(self) -> None:
        first = sample_indices(10_000, 25.0, 1.0, 20, 0.0, 1.0, 0.0, 42, "a")
        second = sample_indices(10_000, 25.0, 1.0, 20, 0.0, 1.0, 0.0, 42, "a")
        third = sample_indices(10_000, 25.0, 1.0, 20, 0.0, 1.0, 0.0, 43, "a")
        self.assertEqual(first, second)
        self.assertNotEqual(first, third)
        self.assertEqual(first, sorted(first))
        self.assertEqual(len(first), 20)

    def test_invalid_video_metadata_gives_empty(self) -> None:
        self.assertEqual(sample_indices(0, 25.0, 1.0, 10, 0.0, 1.0, 0.0, 42, "a"), [])
        self.assertEqual(sample_indices(100, 0.0, 1.0, 10, 0.0, 1.0, 0.0, 42, "a"), [])


@unittest.skipUnless(HAS_NUMPY, "numpy er ikke installert")
class BlurTests(unittest.TestCase):
    def test_uniform_image_has_zero_blur_score(self) -> None:
        import numpy as np

        from yolo_trainer.video_ingest import blur_score_from_gray

        gray = np.full((64, 64), 128, dtype=np.uint8)
        self.assertAlmostEqual(blur_score_from_gray(gray), 0.0, places=6)

    def test_checkerboard_is_sharp(self) -> None:
        import numpy as np

        from yolo_trainer.video_ingest import blur_score_from_gray

        gray = np.indices((64, 64)).sum(axis=0) % 2 * 255
        self.assertGreater(blur_score_from_gray(gray.astype(np.uint8)), 1000.0)


@unittest.skipUnless(HAS_NUMPY and HAS_CV2, "numpy/opencv er ikke installert")
class DHashTests(unittest.TestCase):
    def test_uniform_image_has_zero_dhash(self) -> None:
        import numpy as np

        from yolo_trainer.video_ingest import dhash_from_gray

        gray = np.full((32, 32), 90, dtype=np.uint8)
        self.assertEqual(dhash_from_gray(gray), 0)

    def test_gradient_differs_from_uniform(self) -> None:
        import numpy as np

        from yolo_trainer.video_ingest import dhash_from_gray

        gradient = np.tile(np.arange(32, dtype=np.uint8) * 8, (32, 1))
        self.assertNotEqual(dhash_from_gray(gradient), dhash_from_gray(np.zeros((32, 32), dtype=np.uint8)))


if __name__ == "__main__":
    unittest.main()
