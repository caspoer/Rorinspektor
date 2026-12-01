"""Append provisional LCA candidates to the running review app without labeling them."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from urllib.request import Request, urlopen


def request(base: str, endpoint: str, payload: dict | None = None):
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    with urlopen(Request(base + endpoint, data=body, headers={"Content-Type": "application/json"}), timeout=30) as response:
        return json.load(response)


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument("--base", default="http://127.0.0.1:8765")
    parser.add_argument("--code", choices=("LCA", "BDB"), default="LCA")
    args = parser.parse_args()
    with args.csv.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    items = request(args.base, "/api/items")
    known_paths = {str(Path(item["image"]).resolve()).casefold() for item in items}
    hashes = {digest(Path(item["image"])) for item in items if Path(item["image"]).is_file()}
    counts = Counter()
    for row in rows:
        image = Path(row["image"]).resolve()
        if not image.is_file():
            counts["missing"] += 1
            continue
        if str(image).casefold() in known_paths:
            counts["existing_path"] += 1
            continue
        fingerprint = digest(image)
        if fingerprint in hashes:
            counts["existing_content"] += 1
            continue
        result = request(args.base, "/api/add", {"path": str(image), "limit": 1})
        if result["added"] != 1:
            counts["not_added"] += 1
            continue
        key = hashlib.sha256(str(image).casefold().encode()).hexdigest()[:20]
        request(args.base, "/api/save", {"id": key, "group": row["group"], "decision": "", "boxes": [],
                                          "context_checked": False,
                                          "note": f"{args.code}-kandidat fra eldre data. Bekreft type og inspeksjon."})
        known_paths.add(str(image).casefold())
        hashes.add(fingerprint)
        counts["added_unreviewed"] += 1
    print(json.dumps(dict(counts), ensure_ascii=False))


if __name__ == "__main__":
    main()
