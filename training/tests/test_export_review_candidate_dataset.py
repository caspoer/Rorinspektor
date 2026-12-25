"""Tester for training/export_review_candidate_dataset.py.

Kjør: python -m pytest training/tests/test_export_review_candidate_dataset.py

Låser fast at bilder uten kjent inspeksjonsgruppe (tom, manglende eller
G-UNKNOWN) holdes utenfor kandidatdatasettet. Ellers havner bilder fra ulike
inspeksjoner i én felles gruppe i splitten.
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import export_review_candidate_dataset as export  # noqa: E402

BOX = {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2}


class SourceVerifiedTest(unittest.TestCase):
    def test_unknown_groups_are_not_verified(self):
        for group in ("", "   ", None, "G-UNKNOWN-abc", " G-UNKNOWN-abc"):
            with self.subTest(group=group):
                self.assertFalse(export.source_verified({"group": group, "context_checked": True}))
        self.assertFalse(export.source_verified({"context_checked": True}))

    def test_known_group_needs_checked_context(self):
        self.assertTrue(export.source_verified({"group": "G-AM0001", "context_checked": True}))
        self.assertFalse(export.source_verified({"group": "G-AM0001", "context_checked": False}))
        self.assertFalse(export.source_verified({"group": "G-AM0001"}))


class ExportTest(unittest.TestCase):
    def test_records_without_known_group_are_skipped(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            images = root / "images"
            images.mkdir()
            records = {}

            def add(key, group, decision, boxes):
                image = images / f"{key}.jpg"
                image.write_bytes(f"bilde-{key}".encode())
                records[key] = {"id": key, "image": str(image), "video": "", "seconds": None, "group": group,
                                "decision": decision, "boxes": boxes, "context_checked": True, "note": ""}

            for index in range(60):
                group = f"G-{index:03d}"
                add(f"tk{index}", group, "TK", [{"class": "TK", **BOX}])
                add(f"re{index}", group, "RE", [{"class": "RE", **BOX}])
                add(f"neg{index}", group, "CONFIRMED_NEGATIVE", [])
            unknown = {"tom": "", "mellomrom": "   ", "mangler": None, "ukjent": "G-UNKNOWN-1234"}
            for key, group in unknown.items():
                add(key, group, "TK", [{"class": "TK", **BOX}])

            state = root / "state.json"
            state.write_text(json.dumps(records), encoding="utf-8")
            out = root / "out"
            argv = ["export_review_candidate_dataset.py", "--state", str(state), "--out", str(out), "--seed", "7"]
            with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
                export.main()

            manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
            exported = {item["id"] for item in manifest["items"]}
            self.assertEqual(len(exported), 180)
            self.assertFalse(exported & set(unknown))
            self.assertEqual(manifest["skipped"], {"SOURCE_UNVERIFIED": len(unknown)})
            self.assertNotIn("", {item["group"] for item in manifest["items"]})


if __name__ == "__main__":
    unittest.main()
