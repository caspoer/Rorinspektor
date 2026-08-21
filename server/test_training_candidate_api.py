from pathlib import Path
import tempfile
import unittest

from fastapi import HTTPException

import main


class TrainingCandidateApiTests(unittest.TestCase):
    def setUp(self):
        self.original_state = dict(main._training_state)

    def tearDown(self):
        main._training_state.clear()
        main._training_state.update(self.original_state)

    def test_manifest_hides_paths_and_artifacts_are_allow_listed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            files = {
                "weights": {"filename": "best.pt", "kind": "model"},
                "subtypeReport": {"filename": "subtype_report.json", "kind": "other"},
                "visualMissReport": {"filename": "visual_miss_report.pdf", "kind": "other"},
            }
            for key, artifact in files.items():
                path = root / artifact["filename"]
                path.write_bytes(key.encode("utf-8"))
                artifact.update({"path": str(path), "sha256": key.upper()})
            main._training_state.update({
                "phase": "candidate_ready",
                "artifact_dir": str(root),
                "registration_manifest": {"schemaVersion": 1, "files": files},
            })

            manifest = main.training_candidate_manifest()
            self.assertNotIn("path", manifest["files"]["weights"])
            status = main.training_status()
            self.assertIsNone(status["artifact_dir"])
            self.assertNotIn("path", status["registration_manifest"]["files"]["weights"])
            response = main.training_candidate_artifact("weights")
            self.assertEqual(Path(response.path), root / "best.pt")
            with self.assertRaises(HTTPException) as raised:
                main.training_candidate_artifact("training_metadata")
            self.assertEqual(raised.exception.status_code, 404)

    def test_artifact_path_outside_run_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as outside_directory:
            root = Path(directory)
            outside = Path(outside_directory) / "best.pt"
            outside.write_bytes(b"weights")
            main._training_state.update({
                "phase": "candidate_ready",
                "artifact_dir": str(root),
                "registration_manifest": {
                    "schemaVersion": 1,
                    "files": {
                        "weights": {
                            "filename": "best.pt",
                            "kind": "model",
                            "path": str(outside),
                            "sha256": "ABC",
                        },
                    },
                },
            })
            with self.assertRaises(HTTPException) as raised:
                main.training_candidate_artifact("weights")
            self.assertEqual(raised.exception.status_code, 409)


if __name__ == "__main__":
    unittest.main()
