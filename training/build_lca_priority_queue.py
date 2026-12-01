"""Make a small, inspection-diverse code candidate queue from a VLM dataset.

The VLM code is only a suggestion, never a YOLO label.
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

import cv2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--max-groups", type=int, default=30)
    parser.add_argument("--per-group", type=int, default=2)
    parser.add_argument("--code", choices=("LCA", "BDB"), default="LCA")
    parser.add_argument("--private-map", type=Path, required=True, help="Private group mapping outside the repository")
    parser.add_argument("--reuse-private-map", type=Path, help="Reuse pseudonyms for groups already seen in another queue")
    args = parser.parse_args()
    data, out = args.data.resolve(), args.out.resolve()
    private_map = args.private_map.resolve()
    repository = Path(__file__).resolve().parents[1]
    if private_map == repository or repository in private_map.parents:
        raise SystemExit("Private group mapping must be outside the repository")
    if out in private_map.parents or private_map == out:
        raise SystemExit("Private group mapping must be outside the output directory")
    if out.exists() and any(out.iterdir()):
        raise SystemExit("Output directory is not empty")
    groups = json.loads((data / "grupper.json").read_text(encoding="utf-8"))
    candidates = {}
    for split in ("vlm_sft.jsonl", "vlm_val.jsonl", "vlm_test.jsonl"):
        with (data / split).open(encoding="utf-8") as source:
            for line in source:
                record = json.loads(line)
                answer = next((m["content"] for m in record["messages"] if m["role"] == "assistant"), "")
                try:
                    observations = json.loads(answer).get("observasjoner", [])
                except (ValueError, TypeError):
                    continue
                if not any(item.get("kode") == args.code for item in observations):
                    continue
                for name in record.get("images", []):
                    basename = Path(name).name
                    meta = groups.get(basename)
                    image = (data / name).resolve()
                    if meta and image.is_file():
                        candidates.setdefault(basename, {"image": image, "group": meta["gruppe"],
                                                         "source": meta["kilde"], "split": meta["split"]})
    by_group = defaultdict(list)
    for item in candidates.values():
        by_group[item["group"]].append(item)
    ordered = sorted(by_group.items(), key=lambda pair: (0 if any(x["source"] == "report" for x in pair[1]) else 1, pair[0]))
    selected = []
    for group, images in ordered[:args.max_groups]:
        selected.extend(sorted(images, key=lambda x: (x["source"] != "report", str(x["image"])))[:args.per_group])
    # Source groups can be addresses rather than verified inspection IDs.
    reused = json.loads(args.reuse_private_map.read_text(encoding="utf-8")) if args.reuse_private_map else {}
    pseudonyms = {group: reused.get(group, f"G-UNKNOWN-{args.code}-{index:04d}")
                  for index, (group, _) in enumerate(ordered[:args.max_groups], start=1)}
    private_map.parent.mkdir(parents=True, exist_ok=True)
    with private_map.open("x", encoding="utf-8") as target:
        json.dump(pseudonyms, target, ensure_ascii=False, indent=2)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "candidates.csv").open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=["group", "image", "source", "source_split", "decision", "context_checked", "note"])
        writer.writeheader()
        for item in selected:
            writer.writerow({"group": pseudonyms[item["group"]], "image": str(item["image"]), "source": item["source"],
                             "source_split": item["split"], "decision": "", "context_checked": "", "note": ""})
    width, height, pad = 320, 240, 12
    pages = 0
    for start in range(0, len(selected), 12):
        pages += 1
        canvas = __import__("numpy").full((4 * (height + 42) + 5 * pad, 3 * width + 4 * pad, 3), 35, dtype="uint8")
        for slot, item in enumerate(selected[start:start + 12]):
            image = cv2.imread(str(item["image"]))
            if image is None:
                continue
            image = cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA)
            x = pad + (slot % 3) * (width + pad)
            y = pad + (slot // 3) * (height + 42 + pad)
            canvas[y:y + height, x:x + width] = image
            cv2.putText(canvas, f"{start+slot+1:03d} {pseudonyms[item['group']]}", (x + 3, y + height + 24),
                        cv2.FONT_HERSHEY_SIMPLEX, .43, (245, 245, 245), 1, cv2.LINE_AA)
        cv2.imwrite(str(out / f"{args.code.lower()}_{pages:02d}.jpg"), canvas)
    print(json.dumps({"code": args.code, "candidate_images": len(selected), "groups": len({x["group"] for x in selected}),
                      "contact_sheets": pages, "source_counts": {k: sum(x["source"] == k for x in selected)
                                                               for k in {x["source"] for x in selected}}}, ensure_ascii=False))


if __name__ == "__main__":
    main()
