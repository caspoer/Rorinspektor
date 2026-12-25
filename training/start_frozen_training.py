"""Submit the app's frozen dataset to the local YOLO training API."""
from __future__ import annotations

import argparse
import base64
import hashlib
import http.cookiejar
import json
import sys
import tempfile
from pathlib import Path
from urllib.request import HTTPCookieProcessor, Request, build_opener


class Api:
    def __init__(self, base: str):
        self.base = base.rstrip("/")
        self.opener = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def get(self, path: str, binary: bool = False):
        with self.opener.open(self.base + path, timeout=60) as response:
            return response.read() if binary else json.load(response)

    def post(self, path: str, body: dict):
        request = Request(self.base + path, data=json.dumps(body).encode("utf-8"),
                          headers={"Content-Type": "application/json"})
        with self.opener.open(request, timeout=120) as response:
            return json.load(response)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-id", required=True)
    parser.add_argument("--credentials", type=Path, required=True)
    parser.add_argument("--app-url", default="http://127.0.0.1:8787")
    parser.add_argument("--trainer-url", default="http://127.0.0.1:8000")
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--prepare-dir", type=Path)
    args = parser.parse_args()
    if not 10 <= args.epochs <= 200:
        raise SystemExit("Epochs must be between 10 and 200")
    login = json.loads(args.credentials.read_text(encoding="utf-8"))
    app = Api(args.app_url)
    app.post("/api/auth/login", {"email": login["email"], "password": login["password"]})
    dataset = next((d for d in app.get("/api/datasets")["datasets"] if d["id"] == args.dataset_id), None)
    if not dataset or dataset["status"] != "frozen" or dataset["taxonomyVersion"] != "fp-tk-re-v1":
        raise SystemExit("Required frozen fp-tk-re-v1 dataset not found")
    items = app.get(f"/api/datasets/{args.dataset_id}/items")["items"]
    if not items or any(item["reviewStatus"] != "approved" for item in items):
        raise SystemExit("Frozen dataset item count or approval status differs")

    entries = []
    for item in items:
        image_bytes = app.get(item["imageUrl"], binary=True)
        if hashlib.sha256(image_bytes).hexdigest().upper() != item["imageSha256"]:
            raise SystemExit(f"Server image SHA-256 differs: {item['clientEntryId']}")
        image_url = "data:image/jpeg;base64," + base64.b64encode(image_bytes).decode("ascii")
        common = {"image_url": image_url, "group_id": item["inspectionGroup"], "verified": True,
                  "source_file": item["sourceImagePath"]}
        if item["isNegative"]:
            if item["annotations"]:
                raise SystemExit("Negative image has annotations")
            entries.append({**common, "observation_type": "normal", "negative_confirmed": True})
        else:
            for annotation in item["annotations"]:
                entries.append({**common, "observation_type": annotation["className"],
                                "bbox": annotation["bbox"]})

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
    from dataset_preparation import prepare_detection_dataset, validate_frozen_manifest

    manifest = dataset["splitManifest"]
    with tempfile.TemporaryDirectory(prefix="rorinspektor_train_preflight_") as temp:
        summary = prepare_detection_dataset(entries, Path(temp), taxonomy_version="fp-tk-re-v1",
                                            seed=dataset["splitSeed"])
        validate_frozen_manifest(summary, manifest, dataset["splitSeed"])
    print(json.dumps({"preflight": "passed", "images": summary["unique_images"],
                      "class_counts": summary["class_counts"], "negatives": summary["confirmed_negatives"]}), flush=True)

    if args.prepare_dir:
        args.prepare_dir.mkdir(parents=True, exist_ok=False)
        summary = prepare_detection_dataset(entries, args.prepare_dir, taxonomy_version=dataset["taxonomyVersion"],
                                            seed=dataset["splitSeed"])
        validate_frozen_manifest(summary, manifest, dataset["splitSeed"])
        metadata = {"dataset": {"version_id": dataset["id"], "fingerprint": dataset["sourceFingerprint"]}}
        (args.prepare_dir / "training_metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
        return
    trainer = Api(args.trainer_url)
    status = trainer.get("/training-status")
    if status["running"]:
        raise SystemExit("Another training run is already active")
    policy = manifest["freezePolicy"]
    request = {"entries": entries, "epochs": args.epochs, "seed": dataset["trainingSeed"],
               "split_seed": dataset["splitSeed"], "minimum_class_boxes": policy["minBoxesPerClass"],
               "maximum_class_ratio": policy["maxClassRatio"],
               "minimum_confirmed_negatives": policy["minConfirmedNegatives"],
               "dataset_version_id": dataset["id"], "dataset_fingerprint": dataset["sourceFingerprint"],
               "dataset_status": dataset["status"], "taxonomy_version": dataset["taxonomyVersion"],
               "split_manifest": manifest}
    result = trainer.post("/train", request)
    print(json.dumps({"training": result["status"], "epochs": result["epochs"],
                      "dataset_version_id": result["dataset_version_id"]}), flush=True)


if __name__ == "__main__":
    main()
