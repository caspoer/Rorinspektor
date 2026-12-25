"""Inventory and reversibly pseudonymize the Zapit media tree.

The private plan and journal live outside the repository. This only changes
names and moves exact byte duplicates to a recovery directory; it does not
change video content or certify that the media is anonymous.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import secrets
from collections import defaultdict
from datetime import datetime
from pathlib import Path


CODE = re.compile(r"#([A-Z]{2}\d{4})", re.IGNORECASE)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def private_id(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(8).upper()}"


def inventory(root: Path, vault: Path) -> Path:
    if not root.is_dir() or not vault.is_dir():
        raise ValueError("Root and private vault must already exist")
    if vault == root or root in vault.parents:
        raise ValueError("The private vault must be outside the media tree")
    files = sorted((p for p in root.rglob("*") if p.is_file()), key=lambda p: str(p).casefold())
    directories = sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name.casefold())
    if any(p.parent != root and p.parent.parent != root for p in files):
        raise ValueError("Unexpected deep directory layout; inspect before renaming")
    if any(p.suffix.lower() not in {".mp4", ".avi"} for p in files):
        raise ValueError("Unexpected file type; inspect before renaming")

    by_size: dict[int, list[Path]] = defaultdict(list)
    for path in files:
        by_size[path.stat().st_size].append(path)
    duplicates: set[Path] = set()
    duplicate_hashes: dict[Path, str] = {}
    for group in by_size.values():
        if len(group) < 2:
            continue
        by_hash: dict[str, list[Path]] = defaultdict(list)
        for path in group:
            digest = sha256(path)
            by_hash[digest].append(path)
            duplicate_hashes[path] = digest
        for matches in by_hash.values():
            if len(matches) < 2:
                continue
            # Prefer the root copy, which avoids retaining a media file in an
            # otherwise empty descriptive directory.
            matches.sort(key=lambda p: (p.parent != root, str(p).casefold()))
            duplicates.update(matches[1:])

    group_ids: dict[str, str] = {}
    entries = []
    for path in files:
        match = CODE.search(path.name)
        original_group = match.group(1).upper() if match else None
        group_key = original_group or f"UNKNOWN:{path.relative_to(root)}"
        group_id = group_ids.setdefault(group_key, private_id("G"))
        media_id = private_id("V")
        entries.append({
            "kind": "media", "original": str(path), "new_name": media_id + path.suffix.lower(),
            "media_id": media_id, "group_id": group_id, "original_group": original_group,
            "bytes": path.stat().st_size, "duplicate": path in duplicates,
            "sha256": duplicate_hashes.get(path),
        })
    for path in directories:
        match = CODE.search(path.name)
        original_group = match.group(1).upper() if match else None
        group_id = group_ids.setdefault(original_group, private_id("G")) if original_group else None
        entries.append({
            "kind": "directory", "original": str(path), "new_name": private_id("F"),
            "group_id": group_id, "original_group": original_group,
        })
    plan = {
        "created": datetime.now().isoformat(), "root": str(root),
        "recovery": str(root.parent / private_id("zapit_recovery")),
        "entries": entries,
    }
    plan_path = vault / f"zapit_private_plan_{datetime.now():%Y%m%d_%H%M%S}.json"
    with plan_path.open("x", encoding="utf-8") as target:
        json.dump(plan, target, ensure_ascii=False, indent=2)
    return plan_path


def apply(plan_path: Path) -> None:
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    root = Path(plan["root"])
    recovery = Path(plan["recovery"])
    journal = plan_path.with_suffix(".journal.jsonl")
    if journal.exists():
        raise ValueError("Journal already exists; inspect partial work before retrying")
    if recovery.exists():
        raise ValueError("Recovery directory already exists")
    entries = plan["entries"]
    originals = [Path(entry["original"]) for entry in entries]
    if not all(path.exists() for path in originals):
        raise ValueError("Source changed since the plan was made")
    if any(Path(entry["original"]).name == entry["new_name"] for entry in entries):
        raise ValueError("Plan contains an unchanged target")
    recovery.mkdir()
    media = [entry for entry in entries if entry["kind"] == "media"]
    dirs = [entry for entry in entries if entry["kind"] == "directory"]
    with journal.open("x", encoding="utf-8", buffering=1) as log:
        for entry in media:
            original = Path(entry["original"])
            if entry["duplicate"]:
                destination = recovery / entry["new_name"]
            else:
                destination = original.with_name(entry["new_name"])
            if destination.exists():
                raise ValueError(f"Target already exists: {destination}")
            os.replace(original, destination)
            log.write(json.dumps({"from": str(original), "to": str(destination)}, ensure_ascii=False) + "\n")
        for entry in dirs:
            original = Path(entry["original"])
            destination = root / entry["new_name"]
            if destination.exists():
                raise ValueError(f"Target already exists: {destination}")
            os.replace(original, destination)
            log.write(json.dumps({"from": str(original), "to": str(destination)}, ensure_ascii=False) + "\n")

    public_path = plan_path.with_name(plan_path.stem.replace("private_plan", "review_inventory") + ".csv")
    with public_path.open("x", newline="", encoding="utf-8-sig") as target:
        writer = csv.DictWriter(target, fieldnames=["media_id", "group_id", "path", "bytes", "status"])
        writer.writeheader()
        directory_targets = {entry["original"]: entry["new_name"] for entry in dirs}
        for entry in media:
            if entry["duplicate"]:
                continue
            original = Path(entry["original"])
            parent = "" if original.parent == root else directory_targets[str(original.parent)] + "/"
            writer.writerow({
                "media_id": entry["media_id"], "group_id": entry["group_id"],
                "path": parent + entry["new_name"], "bytes": entry["bytes"],
                "status": "NEEDS_GROUP_REVIEW" if not entry["original_group"] else "UNREVIEWED",
            })
    print(json.dumps({
        "retained_media": sum(not e["duplicate"] for e in media),
        "exact_duplicates_in_recovery": sum(e["duplicate"] for e in media),
        "directories_renamed": len(dirs),
        "ungrouped_media": sum(not e["original_group"] and not e["duplicate"] for e in media),
        "private_plan": str(plan_path), "review_inventory": str(public_path),
        "recovery": str(recovery),
    }, ensure_ascii=False))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path)
    parser.add_argument("--vault", type=Path)
    parser.add_argument("--apply-plan", type=Path)
    args = parser.parse_args()
    if args.apply_plan:
        apply(args.apply_plan.resolve())
    else:
        if not args.root or not args.vault:
            parser.error("--root and --vault are required for planning")
        print(inventory(args.root.resolve(), args.vault.resolve()))


if __name__ == "__main__":
    main()
