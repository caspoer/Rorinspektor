"""Record exact duplicate images across two candidate data sources.

The script never deletes or moves images.  It writes a stable manifest so a
later combined training build can select one canonical source copy and prevent
the same frame from leaking across train/validation/test splits.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def image_paths(root: Path) -> list[Path]:
    return sorted(path for path in root.rglob("*") if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-a", type=Path, required=True)
    parser.add_argument("--source-b", type=Path, required=True)
    parser.add_argument("--canonical", choices=("a", "b"), required=True, help="Which source remains canonical in a later build")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    source_a, source_b, output = args.source_a.resolve(), args.source_b.resolve(), args.out.resolve()
    if output.exists() and any(output.iterdir()):
        raise SystemExit(f"Nekter å overskrive ikke-tom målmappe: {output}")
    output.mkdir(parents=True, exist_ok=True)

    a_by_hash: dict[str, list[Path]] = defaultdict(list)
    for path in image_paths(source_a):
        a_by_hash[sha256(path)].append(path)
    b_by_hash: dict[str, list[Path]] = defaultdict(list)
    for path in image_paths(source_b):
        b_by_hash[sha256(path)].append(path)

    rows: list[dict[str, str]] = []
    for image_hash in sorted(set(a_by_hash) & set(b_by_hash)):
        for path_a in a_by_hash[image_hash]:
            for path_b in b_by_hash[image_hash]:
                rows.append({
                    "sha256": image_hash,
                    "source_a": str(path_a),
                    "source_b": str(path_b),
                    "canonical_source": "source_a" if args.canonical == "a" else "source_b",
                    "duplicate_action": "DO_NOT_IMPORT_NONCANONICAL_COPY",
                    "note": "Byte-identical frame across sources. Preserve originals; use only canonical copy in a combined dataset.",
                })
    fields = ["sha256", "source_a", "source_b", "canonical_source", "duplicate_action", "note"]
    with (output / "exact_cross_source_duplicates.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    summary = {
        "source_a": str(source_a),
        "source_b": str(source_b),
        "canonical_source": "source_a" if args.canonical == "a" else "source_b",
        "exact_duplicate_pairs": len(rows),
        "policy": "No original file was removed. Later combined dataset import must skip the noncanonical copy.",
    }
    (output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
