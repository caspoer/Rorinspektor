import csv
import tempfile
import unittest
from pathlib import Path

from training.review_app import Store


class ReviewStoreTest(unittest.TestCase):
    def test_multiple_boxes_export_and_persistence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = root / "sample.jpg"
            image.write_bytes(b"image")
            state = root / "state.json"
            store = Store(state, root / "frames")
            key = store.add_image(image, "G-test")
            store.update(key, {"decision": "TK", "context_checked": True, "group": "G-test", "note": "To grener", "boxes": [
                {"class": "TK", "x": .1, "y": .2, "w": .2, "h": .2},
                {"class": "TK", "x": .6, "y": .2, "w": .2, "h": .2},
            ]})
            again = Store(state, root / "frames")
            rows = list(csv.DictReader(again.export().splitlines()))
            self.assertEqual(len(rows), 2)
            self.assertEqual([row["box_class"] for row in rows], ["TK", "TK"])
            self.assertEqual(rows[0]["bbox_cx"], "0.200000")
            self.assertEqual(rows[0]["context_checked"], "true")

    def test_negative_requires_no_boxes_and_positive_requires_box(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = root / "sample.jpg"
            image.write_bytes(b"image")
            store = Store(root / "state.json", root / "frames")
            key = store.add_image(image)
            with self.assertRaises(ValueError):
                store.update(key, {"decision": "TK", "boxes": []})
            with self.assertRaises(ValueError):
                store.update(key, {"decision": "CONFIRMED_NEGATIVE", "boxes": [{"class": "RE", "x": .1, "y": .1, "w": .2, "h": .2}]})
            self.assertEqual(store.items[key]["decision"], "")

    def test_repeated_folder_import_moves_to_new_images(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "new"
            folder.mkdir()
            for name in ("one.jpg", "two.jpg", "three.jpg"):
                (folder / name).write_bytes(b"image")
            store = Store(root / "state.json", root / "frames")
            self.assertEqual(store.add_path(folder, limit=2), 2)
            self.assertEqual(store.add_path(folder, limit=2), 1)
            self.assertEqual(len(store.items), 3)


if __name__ == "__main__":
    unittest.main()
