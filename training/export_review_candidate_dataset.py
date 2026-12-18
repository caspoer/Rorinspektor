"""Export a gate-checked local YOLO candidate dataset, without starting training."""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import shutil
from pathlib import Path

from simulate_freeze_gate import Item, box_passes_gate, evaluate, load_policy, sha256_file, split_for_group


CLASS_ID = {"TK": 0, "RE": 1}
CLASS_NAME = {"TK": "stikkledning", "RE": "retningsendring"}


def source_verified(record: dict) -> bool:
    """Known inspection group and checked source context.

    An empty, missing or G-UNKNOWN group is unknown. Exporting it would merge
    unrelated inspections into one split group.
    """
    group = record.get("group")
    if not isinstance(group, str) or not group.strip() or group.strip().startswith("G-UNKNOWN"):
        return False
    return bool(record.get("context_checked"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    if out.exists() and any(out.iterdir()):
        raise SystemExit("Output directory is not empty")

    state_bytes = args.state.read_bytes()
    records = json.loads(state_bytes)
    policy, names = load_policy("fp-tk-re-v1")
    selected = []
    items = []
    skipped = collections.Counter()
    for record in records.values():
        decision = record["decision"]
        if decision not in {"TK", "RE", "CONFIRMED_NEGATIVE"}:
            skipped[decision or "UNRESOLVED"] += 1
            continue
        if not source_verified(record):
            skipped["SOURCE_UNVERIFIED"] += 1
            continue
        image = Path(record["image"])
        if not image.is_file():
            skipped["MISSING_IMAGE"] += 1
            continue
        boxes = record["boxes"]
        if decision == "CONFIRMED_NEGATIVE":
            if boxes:
                raise SystemExit(f"Negative image has boxes: {record['id']}")
        elif not boxes or any(box["class"] != decision or not box_passes_gate(
                box["x"] + box["w"] / 2, box["y"] + box["h"] / 2, box["w"], box["h"])
                for box in boxes):
            raise SystemExit(f"Positive image has invalid boxes: {record['id']}")
        counts = collections.Counter(CLASS_NAME[box["class"]] for box in boxes)
        fingerprint = sha256_file(image)
        items.append(Item(record["id"], record["group"], fingerprint,
                          decision == "CONFIRMED_NEGATIVE", counts, "review_app"))
        selected.append((record, image, fingerprint))

    passed, errors, details = evaluate(items, args.seed, policy, names)
    if not passed:
        raise SystemExit("Freeze preview failed: " + " ".join(errors))

    out.mkdir(parents=True, exist_ok=True)
    manifest_items = []
    for record, source, fingerprint in selected:
        split = split_for_group(record["group"], args.seed)
        basename = fingerprint[:20] + source.suffix.lower()
        image_target = out / "images" / split / basename
        label_target = out / "labels" / split / (fingerprint[:20] + ".txt")
        image_target.parent.mkdir(parents=True, exist_ok=True)
        label_target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, image_target)
        if sha256_file(image_target) != fingerprint:
            raise SystemExit(f"Copied image failed verification: {record['id']}")
        lines = []
        for box in record["boxes"]:
            lines.append(f"{CLASS_ID[box['class']]} {box['x'] + box['w'] / 2:.17g} "
                         f"{box['y'] + box['h'] / 2:.17g} {box['w']:.17g} {box['h']:.17g}")
        label_target.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="ascii")
        manifest_items.append({"id": record["id"], "group": record["group"], "split": split,
                               "decision": record["decision"], "sha256": fingerprint,
                               "image": str(image_target.relative_to(out)),
                               "label": str(label_target.relative_to(out))})

    (out / "data.yaml").write_text(
        f"path: {out.as_posix()}\ntrain: images/train\nval: images/val\ntest: images/test\n"
        "names:\n  0: stikkledning\n  1: retningsendring\n", encoding="utf-8")
    manifest = {"status": "candidate_only", "taxonomy": "fp-tk-re-v1", "split_seed": args.seed,
                "state_sha256": hashlib.sha256(state_bytes).hexdigest(), "class_counts": details["classCounts"],
                "confirmed_negatives": details["confirmedNegatives"], "skipped": dict(skipped),
                "items": manifest_items}
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"images": len(manifest_items), "class_counts": details["classCounts"],
                      "negatives": details["confirmedNegatives"], "seed": args.seed,
                      "splits": dict(collections.Counter(item["split"] for item in manifest_items))}, ensure_ascii=False))


if __name__ == "__main__":
    main()
