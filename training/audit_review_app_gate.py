"""Read-only freeze-gate preview for operator decisions in the local review app."""

from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path

from simulate_freeze_gate import Item, box_passes_gate, evaluate, load_policy, sha256_file


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--sweep", type=int, default=1000)
    args = parser.parse_args()
    records = json.loads(args.state.read_text(encoding="utf-8"))
    policy, names = load_policy("fp-tk-re-v1")
    mapping = {"TK": "stikkledning", "RE": "retningsendring"}
    rejected = collections.Counter()
    items = []
    for record in records.values():
        decision = record["decision"]
        if decision not in {"TK", "RE", "CONFIRMED_NEGATIVE"}:
            rejected[decision or "UNRESOLVED"] += 1
            continue
        if not record["group"] or record["group"].startswith("G-UNKNOWN"):
            rejected["UNKNOWN_GROUP"] += 1
            continue
        if not record["context_checked"]:
            rejected["CONTEXT_UNCHECKED"] += 1
            continue
        boxes = collections.Counter()
        if decision in mapping:
            if any(box["class"] != decision for box in record["boxes"]):
                rejected["BOX_DECISION_MISMATCH"] += 1
                continue
            invalid_box = False
            for box in record["boxes"]:
                cx = box["x"] + box["w"] / 2
                cy = box["y"] + box["h"] / 2
                if box_passes_gate(cx, cy, box["w"], box["h"]):
                    boxes[mapping[box["class"]]] += 1
                else:
                    rejected["BOX_GEOMETRY"] += 1
                    invalid_box = True
            if invalid_box:
                continue
            if not boxes:
                rejected["POSITIVE_WITHOUT_VALID_BOX"] += 1
                continue
        image = Path(record["image"])
        if not image.is_file():
            rejected["MISSING_IMAGE"] += 1
            continue
        items.append(Item(record["id"], record["group"], sha256_file(image),
                          decision == "CONFIRMED_NEGATIVE", boxes, "review_app"))
    passed, errors, detail = evaluate(items, args.seed, policy, names)
    sweep = sum(evaluate(items, seed, policy, names)[0] for seed in range(args.sweep))
    print(json.dumps({"ready": passed, "eligible_images": len(items), "rejected": rejected,
                      "class_counts": detail["classCounts"], "confirmed_negatives": detail["confirmedNegatives"],
                      "seed": args.seed, "errors": errors, "passing_seeds": sweep, "tested_seeds": args.sweep,
                      "split": {name: {"images": stat["images"], "groups": len(stat["groups"]),
                                       "negatives": stat["negatives"], "classes": stat["classes"]}
                                for name, stat in detail["splits"].items()}}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
