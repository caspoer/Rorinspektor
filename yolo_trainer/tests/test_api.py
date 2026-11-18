from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

import yolo_trainer.config as config

HAS_FASTAPI = importlib.util.find_spec("fastapi") is not None and importlib.util.find_spec("httpx") is not None


@unittest.skipUnless(HAS_FASTAPI, "fastapi/httpx er ikke installert")
class ApiTests(unittest.TestCase):
    def setUp(self) -> None:
        from fastapi.testclient import TestClient  # noqa: PLC0415

        from yolo_trainer import main as main_module  # noqa: PLC0415

        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self._old_workspace = config.WORKSPACE_DIR
        config.WORKSPACE_DIR = Path(self._temp.name) / "workspace"
        self.addCleanup(setattr, config, "WORKSPACE_DIR", self._old_workspace)
        self._old_token = main_module.TRAINER_TOKEN
        main_module.TRAINER_TOKEN = ""
        self.addCleanup(setattr, main_module, "TRAINER_TOKEN", self._old_token)
        self.main_module = main_module
        self.client = TestClient(main_module.app)

    def test_health_reports_default_taxonomy(self) -> None:
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["taxonomy"], "pipe-findings-v2-draft")
        self.assertEqual(payload["classes"][0], "stikkledning")
        self.assertIsNone(payload["activeRun"])

    def test_taxonomies_include_contract_versions(self) -> None:
        response = self.client.get("/taxonomies")
        self.assertEqual(response.status_code, 200)
        versions = response.json()["taxonomies"]
        self.assertIn("fp-tk-re-v1", versions)
        self.assertTrue(versions["pipe-findings-v2-draft"]["trainingSupported"])

    def test_empty_lists_and_gate_lookup(self) -> None:
        self.assertEqual(self.client.get("/projects").json(), {"projects": []})
        self.assertEqual(self.client.get("/datasets").json(), {"datasets": []})
        self.assertEqual(self.client.get("/frames/summary").status_code, 200)
        missing = self.client.get("/datasets/ds-missing")
        self.assertEqual(missing.status_code, 404)

    def test_unknown_taxonomy_is_rejected(self) -> None:
        response = self.client.post(
            "/projects", json={"name": "demo", "taxonomy_version": "finnes-ikke"}
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("Ukjent taksonomiversjon", response.json()["detail"])

    def test_invalid_project_name_is_rejected(self) -> None:
        response = self.client.post("/projects", json={"name": "../escape"})
        self.assertEqual(response.status_code, 422)

    def test_token_protects_mutating_endpoints(self) -> None:
        self.main_module.TRAINER_TOKEN = "hemmelig"
        self.assertEqual(self.client.post("/projects", json={"name": "demo"}).status_code, 401)
        allowed = self.client.post(
            "/projects",
            json={"name": "demo"},
            headers={"X-Trainer-Token": "hemmelig"},
        )
        self.assertNotEqual(allowed.status_code, 401)
        self.assertEqual(self.client.get("/health").status_code, 200)


if __name__ == "__main__":
    unittest.main()
