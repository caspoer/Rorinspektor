import csv
import http.client
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from training.review_app import Store, handler, is_offline


def write_test_video(path: Path, frames: int = 10, fps: float = 2.0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, (32, 32))
    if not writer.isOpened():
        raise RuntimeError("OpenCV kan ikke skrive testvideo")
    for index in range(frames):
        writer.write(np.full((32, 32, 3), index * 20, dtype=np.uint8))
    writer.release()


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


class VideoImportTest(unittest.TestCase):
    def test_offline_check_works_without_windows_attributes(self):
        self.assertFalse(is_offline(SimpleNamespace()))
        self.assertFalse(is_offline(SimpleNamespace(st_file_attributes=0x20)))
        self.assertTrue(is_offline(SimpleNamespace(st_file_attributes=0x1000 | 0x20)))

    def test_video_group_comes_from_inventory_under_video_root(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            videos = root / "videoer"
            write_test_video(videos / "insp" / "clip.avi")
            inventory = root / "inventory.csv"
            inventory.write_text("media_id,group_id,path,bytes,status\nM-1,G-TEST,insp/clip.avi,1,UNREVIEWED\n", encoding="utf-8")
            store = Store(root / "state.json", root / "frames", inventory, videos)
            self.assertEqual(store.add_path(videos / "insp" / "clip.avi"), 1)
            self.assertEqual([item["group"] for item in store.items.values()], ["G-TEST"])
            self.assertEqual(store.unknown_group_count(), 0)

    def test_video_outside_video_root_is_counted_as_unknown_group(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            videos = root / "videoer"
            write_test_video(videos / "insp" / "clip.avi")
            inventory = root / "inventory.csv"
            inventory.write_text("media_id,group_id,path,bytes,status\nM-1,G-TEST,insp/clip.avi,1,UNREVIEWED\n", encoding="utf-8")
            store = Store(root / "state.json", root / "frames", inventory, root / "feil_mappe")
            self.assertEqual(store.add_path(videos), 1)
            self.assertTrue(next(iter(store.items.values()))["group"].startswith("G-UNKNOWN-"))
            self.assertEqual(store.unknown_group_count(), 1)


class ReviewServerTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name)
        image = root / "sample.jpg"
        image.write_bytes(b"image")
        self.store = Store(root / "state.json", root / "frames")
        self.key = self.store.add_image(image, "G-test")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler(self.store))
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.directory.cleanup()

    def request(self, method, path, body=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            payload = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
            connection.request(method, path, body=payload, headers={"Host": f"127.0.0.1:{self.port}", **headers})
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def save(self, decision="EXCLUDE", **headers):
        headers.setdefault("Content-Type", "application/json")
        return self.request("POST", "/api/save", {"id": self.key, "decision": decision, "boxes": []}, **headers)[0]

    def test_same_origin_json_save_is_accepted(self):
        self.assertEqual(self.save(Origin=f"http://127.0.0.1:{self.port}"), 200)
        self.assertEqual(self.store.items[self.key]["decision"], "EXCLUDE")

    def test_localhost_name_is_accepted(self):
        self.assertEqual(self.save(Host=f"localhost:{self.port}", Origin=f"http://localhost:{self.port}"), 200)

    def test_foreign_host_is_rejected_for_get_and_post(self):
        self.assertEqual(self.request("GET", "/api/items", Host=f"angriper.example:{self.port}")[0], 403)
        self.assertEqual(self.save(Host=f"angriper.example:{self.port}"), 403)
        self.assertEqual(self.store.items[self.key]["decision"], "")

    def test_foreign_or_null_origin_is_rejected(self):
        self.assertEqual(self.save(Origin="http://angriper.example"), 403)
        self.assertEqual(self.save(Origin="null"), 403)
        self.assertEqual(self.store.items[self.key]["decision"], "")

    def test_non_json_content_type_is_rejected(self):
        self.assertEqual(self.save(**{"Content-Type": "text/plain"}), 415)
        self.assertEqual(self.store.items[self.key]["decision"], "")

    def test_malformed_bodies_get_400(self):
        json_header = {"Content-Type": "application/json"}
        self.assertEqual(self.request("POST", "/api/save", [], **json_header)[0], 400)
        self.assertEqual(self.request("POST", "/api/add", {"path": 5}, **json_header)[0], 400)
        self.assertEqual(self.request("POST", "/api/save", {"id": self.key, "decision": "TK", "boxes": [1]}, **json_header)[0], 400)
        self.assertEqual(self.store.items[self.key]["decision"], "")

    def test_page_and_items_load_from_local_host(self):
        self.assertEqual(self.request("GET", "/")[0], 200)
        status, body = self.request("GET", "/api/items")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)[0]["id"], self.key)


if __name__ == "__main__":
    unittest.main()
