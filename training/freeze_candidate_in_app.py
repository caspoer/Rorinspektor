"""Load a checked candidate into the local app API and run its formal freeze gate."""
from __future__ import annotations

import argparse
import hashlib
import http.cookiejar
import json
import mimetypes
import secrets
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPCookieProcessor, Request, build_opener


class Api:
    def __init__(self, base: str):
        self.base = base.rstrip("/")
        self.opener = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, path: str, payload=None, raw: bytes | None = None, content_type: str = "application/json"):
        data = raw if raw is not None else (json.dumps(payload).encode("utf-8") if payload is not None else None)
        request = Request(self.base + path, data=data,
                          headers={"Content-Type": content_type} if data is not None else {})
        try:
            with self.opener.open(request, timeout=60) as response:
                return json.load(response)
        except HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"API {path} returned {error.code}: {detail}") from error


def sha256(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest().upper()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--credentials", type=Path, required=True)
    parser.add_argument("--app-url", default="http://127.0.0.1:8787")
    parser.add_argument("--expected-images", type=int, default=92)
    parser.add_argument("--version", default="1.0.0")
    parser.add_argument("--name")
    args = parser.parse_args()
    root = args.manifest.resolve().parent
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    if manifest["status"] != "candidate_only" or manifest["taxonomy"] != "fp-tk-re-v1":
        raise SystemExit("Expected an fp-tk-re-v1 candidate manifest")
    if len(manifest["items"]) != args.expected_images:
        raise SystemExit("Candidate item count changed; recheck before freezing")
    for item in manifest["items"]:
        image = root / item["image"]
        if not image.is_file() or sha256(image) != item["sha256"]:
            raise SystemExit(f"Image verification failed: {item['id']}")

    repository = Path(__file__).resolve().parents[1]
    credentials = args.credentials.resolve()
    if credentials == repository or repository in credentials.parents:
        raise SystemExit("Credentials must be outside the repository")
    credentials.parent.mkdir(parents=True, exist_ok=True)
    if credentials.exists():
        login = json.loads(credentials.read_text(encoding="utf-8"))
    else:
        login = {"email": "operator@rorinspektor.local", "fullName": "Lokal operatør",
                 "password": secrets.token_urlsafe(36)}
        with credentials.open("x", encoding="utf-8") as target:
            json.dump(login, target)

    api = Api(args.app_url)
    if api.call("/api/health")["requiresBootstrap"]:
        api.call("/api/auth/bootstrap", login)
    else:
        api.call("/api/auth/login", {"email": login["email"], "password": login["password"]})

    key = "SHA256:" + manifest["state_sha256"].upper()
    datasets = api.call("/api/datasets")["datasets"]
    existing = next((item for item in datasets if item["sourceFingerprint"] == key), None)
    if existing is None:
        existing = api.call("/api/datasets", {
            "name": args.name or "Rørinspektør FP TK/RE 2026-11-25", "semanticVersion": args.version,
            "sourceFingerprint": key, "splitSeed": manifest["split_seed"],
            "trainingSeed": manifest["split_seed"], "taxonomyVersion": "fp-tk-re-v1",
            "classMap": {"0": "stikkledning", "1": "retningsendring"}, "splitManifest": {},
        })["dataset"]
    dataset_id = existing["id"]
    if existing["status"] == "frozen":
        print(json.dumps({"status": "already_frozen", "dataset_id": dataset_id}))
        return

    path = f"/api/datasets/{quote(dataset_id)}/items"
    current = {item["clientEntryId"]: item for item in api.call(path)["items"]}
    for index, item in enumerate(manifest["items"], 1):
        annotations = []
        for line in (root / item["label"]).read_text(encoding="ascii").splitlines():
            class_id, cx, cy, w, h = line.split()
            annotations.append({"className": {"0": "stikkledning", "1": "retningsendring"}[class_id],
                                "bbox": {"cx": float(cx), "cy": float(cy), "w": float(w), "h": float(h)}})
        if item["id"] in current:
            existing_item = current[item["id"]]
            if existing_item["imageSha256"] != item["sha256"] or existing_item["inspectionGroup"] != item["group"]:
                raise SystemExit(f"Existing app item differs: {item['id']}")
            if existing_item["annotations"] == annotations:
                continue
            file_id = existing_item["imageFileId"]
        else:
            image = root / item["image"]
            content_type = mimetypes.guess_type(image.name)[0] or "image/jpeg"
            uploaded = api.call(f"/api/uploads?kind=dataset_image&filename={quote(image.name)}",
                                raw=image.read_bytes(), content_type=content_type)["file"]
            if uploaded["sha256"] != item["sha256"]:
                raise SystemExit(f"Server upload hash differs: {item['id']}")
            file_id = uploaded["id"]
        api.call(path, {"imageFileId": file_id, "clientEntryId": item["id"],
                        "inspectionGroup": item["group"], "sourceImagePath": f"candidate:{item['id']}",
                        "sourceLabelPath": item["label"], "split": item["split"],
                        "isNegative": item["decision"] == "CONFIRMED_NEGATIVE",
                        "reviewStatus": "approved", "annotations": annotations})
        if index % 20 == 0 or index == len(manifest["items"]):
            print(json.dumps({"imported_up_to": index, "total": len(manifest["items"])}), flush=True)

    before_freeze = api.call(path)["items"]
    if len(before_freeze) != len(manifest["items"]) or any(item["reviewStatus"] != "approved" for item in before_freeze):
        raise SystemExit("App item count or approval status differs; freeze was not requested")
    frozen = api.call(f"/api/datasets/{quote(dataset_id)}/freeze", {"confirmed": True})
    if frozen["dataset"]["status"] != "frozen":
        raise SystemExit("App did not return a frozen dataset")
    print(json.dumps({"status": "frozen", "dataset_id": dataset_id,
                      "items": len(before_freeze), "split_seed": manifest["split_seed"]}))


if __name__ == "__main__":
    main()
