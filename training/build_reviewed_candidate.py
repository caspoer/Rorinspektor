"""Consolidate the six-state TK/RE box review into a derived candidate
dataset, run cross-checks, and evaluate the fp-tk-re-v1 freeze gate against
it - without touching any original source file.

Inputs are the review-workflow result JSON files (one per class run), each a
list of objects with: review_id, group, origin, decision, reason,
used_neighbor_frames, new_bbox, new_class, verify_verdict, verify_reason,
final_decision. Original box geometry/source path is recovered by joining
back to the *_boxes.csv files produced by dump_tk_boxes_for_review.py.

Cross-checks performed:
  * geometry  - every surviving box (KEEP/ADJUST/RECLASSIFY) re-validated
                with the exact same box_passes_gate as the freeze gate.
  * cross-class - boxes from the TK run and RE run on the same source image
                whose geometry overlaps (IoU > 0.5) are flagged as a
                conflict and pulled OUT of the candidate build into
                USER_REVIEW, rather than silently double-counted.
  * duplicate - byte-identical images across the whole candidate build
                (positives + negatives) are rejected, same rule the
                official evaluate() already enforces.
  * leakage   - every group must resolve to exactly one split; this is
                structurally guaranteed by split_for_group(group, seed)
                being a pure function of the group string, so this step
                only asserts group-string well-formedness and reports any
                stem whose group doesn't match the expected AM/ML-prefix
                convention (a malformed group would silently create a
                bogus extra "group" and could leak across splits).

Nothing is written under the original source roots. The derived candidate
(manifest + YOLO-style labels) is written entirely under
training_run/<out-name>/, which is not one of the CLAUDE.md-locked files.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SIM_PATH = REPO_ROOT / "training" / "simulate_freeze_gate.py"
GROUP_PATTERN = re.compile(r"^[A-Za-z]{1,3}\d{2,6}$")


def load_simulator():
    spec = importlib.util.spec_from_file_location("_sim", SIM_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def iou(a, b) -> float:
    ax1, ay1, ax2, ay2 = a["cx"] - a["w"] / 2, a["cy"] - a["h"] / 2, a["cx"] + a["w"] / 2, a["cy"] + a["h"] / 2
    bx1, by1, bx2, by2 = b["cx"] - b["w"] / 2, b["cy"] - b["h"] / 2, b["cx"] + b["w"] / 2, b["cy"] + b["h"] / 2
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    area_a = max(1e-9, a["w"] * a["h"])
    area_b = max(1e-9, b["w"] * b["h"])
    return inter / (area_a + area_b - inter)


def load_original_boxes(csv_path: Path) -> dict[str, dict]:
    with csv_path.open(encoding="utf-8-sig", newline="") as handle:
        return {row["review_id"]: row for row in csv.DictReader(handle)}


def stem_of(review_id: str) -> str:
    # review_id is "<stem>#B<n>" or "<reviewId>#M<n>"; the stem is the part before '#'.
    return review_id.split("#", 1)[0]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tk-results", type=Path, required=True)
    ap.add_argument("--tk-boxes-csv", type=Path, required=True)
    ap.add_argument("--re-results", type=Path, required=True)
    ap.add_argument("--re-boxes-csv", type=Path, required=True)
    ap.add_argument("--negatives", type=Path, action="append", default=[])
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--seed-sweep", default="0:1000")
    args = ap.parse_args()

    sim = load_simulator()
    policy, class_names = sim.load_policy("fp-tk-re-v1")

    tk_results = json.loads(args.tk_results.read_text(encoding="utf-8"))
    re_results = json.loads(args.re_results.read_text(encoding="utf-8"))
    tk_boxes = load_original_boxes(args.tk_boxes_csv)
    re_boxes = load_original_boxes(args.re_boxes_csv)

    # --- Resolve each reviewed box to (stem, image_path, group, origin, className, bbox, provenance) ---
    def resolve(results: list[dict], boxes: dict[str, dict], default_class: str, run_label: str):
        resolved = []
        for r in results:
            review_id = r["review_id"]
            orig = boxes.get(review_id)
            if orig is None:
                resolved.append({"review_id": review_id, "problem": "ingen original boks funnet", "run": run_label})
                continue
            decision = r.get("final_decision") or r.get("decision")
            entry = {
                "review_id": review_id, "stem": stem_of(review_id),
                "image_path": Path(orig["source_path"]),
                "group": orig["inspection_group"], "origin": orig["origin"],
                "run": run_label, "decision": decision,
                "reason": r.get("reason", ""), "verify_verdict": r.get("verify_verdict"),
                "verify_reason": r.get("verify_reason"),
            }
            if decision == "KEEP":
                entry["className"] = default_class
                entry["bbox"] = {k: float(orig[k]) for k in ("cx", "cy", "w", "h")}
            elif decision == "ADJUST":
                nb = r.get("new_bbox") or {}
                entry["className"] = default_class
                try:
                    if isinstance(nb, (list, tuple)):
                        if len(nb) != 4:
                            raise ValueError(f"forventet 4 verdier, fikk {len(nb)}")
                        nb = dict(zip(("cx", "cy", "w", "h"), nb))
                    entry["bbox"] = {k: float(nb[k]) for k in ("cx", "cy", "w", "h")}
                except (KeyError, TypeError, ValueError):
                    entry["decision"] = "USER_REVIEW"
                    entry["reason"] = f"ADJUST uten gyldig new_bbox ({nb!r}); {entry['reason']}"
                    entry["bbox"] = None
                    entry["className"] = None
            elif decision == "RECLASSIFY":
                new_class = r.get("new_class")
                if new_class not in {"stikkledning", "retningsendring", "rorbrudd", "skjot_forsk"}:
                    entry["decision"] = "USER_REVIEW"
                    entry["reason"] = f"RECLASSIFY uten gyldig new_class ({new_class!r}); {entry['reason']}"
                    entry["bbox"] = None
                    entry["className"] = None
                else:
                    entry["className"] = new_class
                    entry["bbox"] = {k: float(orig[k]) for k in ("cx", "cy", "w", "h")}
            else:
                entry["className"] = None
                entry["bbox"] = None
            resolved.append(entry)
        return resolved

    tk_entries = resolve(tk_results, tk_boxes, "stikkledning", "TK")
    re_entries = resolve(re_results, re_boxes, "retningsendring", "RE")
    all_entries = [e for e in (tk_entries + re_entries) if "problem" not in e]
    problems = [e for e in (tk_entries + re_entries) if "problem" in e]

    # --- Geometry check on every surviving positive box ---
    for e in all_entries:
        if e["bbox"] is None:
            continue
        b = e["bbox"]
        if not sim.box_passes_gate(b["cx"], b["cy"], b["w"], b["h"]):
            e["decision"] = "USER_REVIEW"
            e["reason"] = f"Boks feiler geometrigaten etter korrigering ({b}); {e['reason']}"
            e["bbox"] = None
            e["className"] = None

    # --- Cross-class conflict check (same stem, overlapping box, different final class) ---
    by_stem: dict[str, list[dict]] = {}
    for e in all_entries:
        if e["bbox"] is not None:
            by_stem.setdefault(e["stem"], []).append(e)
    conflicts = []
    for stem, entries in by_stem.items():
        for i in range(len(entries)):
            for j in range(i + 1, len(entries)):
                a, b = entries[i], entries[j]
                if a["className"] != b["className"] and iou(a["bbox"], b["bbox"]) > 0.5:
                    conflicts.append((a["review_id"], b["review_id"], stem, a["className"], b["className"]))
                    a["decision"] = "USER_REVIEW"
                    a["reason"] = f"Kryssklassekonflikt med {b['review_id']} ({b['className']}); {a['reason']}"
                    b["decision"] = "USER_REVIEW"
                    b["reason"] = f"Kryssklassekonflikt med {a['review_id']} ({a['className']}); {b['reason']}"
                    a["bbox"] = b["bbox"] = None
                    a["className"] = b["className"] = None

    # --- Leakage / group well-formedness check ---
    malformed_groups = sorted({e["group"] for e in all_entries if not GROUP_PATTERN.match(e["group"])})

    # --- Aggregate per stem: positives, or a NO_FINDING-only stem becomes a confirmed negative ---
    # RECLASSIFY can target rorbrudd/skjot_forsk, which are only defined in the DRAFT
    # taxonomy pipe-findings-v2-draft, not the active fp-tk-re-v1 gate being evaluated
    # here. Such boxes are real findings but out of scope for this candidate/gate; they
    # are excluded from the fp-tk-re-v1 Item classes and reported separately instead of
    # either training as TK/RE or silently disappearing as a negative.
    IN_SCOPE_CLASSES = {"stikkledning", "retningsendring"}
    out_of_scope_entries = [e for e in all_entries if e["className"] in {"rorbrudd", "skjot_forsk"}]
    out_of_scope_stems = sorted({e["stem"] for e in out_of_scope_entries})

    stems_all = {e["stem"]: e for e in all_entries}  # last write wins for group/origin/path, fine (same stem)
    positives_by_stem: dict[str, list[dict]] = {}
    decision_by_stem: dict[str, set[str]] = {}
    for e in all_entries:
        decision_by_stem.setdefault(e["stem"], set()).add(e["decision"])
        if e["bbox"] is not None and e["className"] in IN_SCOPE_CLASSES:
            positives_by_stem.setdefault(e["stem"], []).append(e)

    excluded, user_review, no_finding_stems = [], [], []
    for stem, decisions in decision_by_stem.items():
        if stem in out_of_scope_stems and stem not in positives_by_stem:
            continue
        has_positive = stem in positives_by_stem
        if has_positive:
            continue
        if "USER_REVIEW" in decisions:
            user_review.append(stem)
        elif "EXCLUDE" in decisions:
            excluded.append(stem)
        elif decisions == {"NO_FINDING"}:
            no_finding_stems.append(stem)

    # --- Duplicate image check (sha256) across positives + no-finding negatives + external negatives ---
    def digest_for(path: Path) -> str:
        return sha256_file(path) if path.is_file() else f"MISSING:{path}"

    Item = sim.Item
    items: list = []
    seen_digest: dict[str, str] = {}
    dup_report = []
    image_path_by_key: dict[str, Path] = {}

    for stem, entries in positives_by_stem.items():
        rep = entries[0]
        digest = digest_for(rep["image_path"])
        if digest in seen_digest:
            dup_report.append((stem, seen_digest[digest]))
            continue
        seen_digest[digest] = stem
        classes: dict[str, int] = {}
        for e in entries:
            classes[e["className"]] = classes.get(e["className"], 0) + 1
        items.append(Item(key=stem, group=rep["group"], digest=digest, negative=False,
                           classes=classes, origin=f"reviewed:{rep['run']}"))
        image_path_by_key[stem] = rep["image_path"]

    for stem in no_finding_stems:
        rep = stems_all[stem]
        digest = digest_for(rep["image_path"])
        if digest in seen_digest:
            dup_report.append((stem, seen_digest[digest]))
            continue
        seen_digest[digest] = stem
        items.append(Item(key=stem, group=rep["group"], digest=digest, negative=True,
                           classes={}, origin="reviewed:NO_FINDING"))
        image_path_by_key[stem] = rep["image_path"]

    for root in args.negatives:
        for image in sorted(root.iterdir()):
            if image.suffix.lower() in sim.IMAGE_SUFFIXES:
                digest = digest_for(image)
                if digest in seen_digest:
                    dup_report.append((image.stem, seen_digest[digest]))
                    continue
                seen_digest[digest] = image.stem
                items.append(Item(key=image.stem, group=sim.group_for_stem(image.stem), digest=digest,
                                   negative=True, classes={}, origin=root.name))
                image_path_by_key[image.stem] = image

    # --- Write derived manifest + YOLO-style labels (new directory, originals untouched) ---
    args.out_dir.mkdir(parents=True, exist_ok=True)
    labels_dir = args.out_dir / "labels"
    labels_dir.mkdir(exist_ok=True)
    class_id = {"stikkledning": 0, "retningsendring": 1, "rorbrudd": 2, "skjot_forsk": 3}
    manifest = []
    for it in items:
        if it.negative:
            (labels_dir / f"{it.key}.txt").write_text("", encoding="utf-8")
        else:
            entries = positives_by_stem[it.key]
            lines = [f"{class_id[e['className']]} {e['bbox']['cx']:.6f} {e['bbox']['cy']:.6f} "
                     f"{e['bbox']['w']:.6f} {e['bbox']['h']:.6f}" for e in entries]
            (labels_dir / f"{it.key}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        manifest.append({
            "stem": it.key, "group": it.group, "origin": it.origin, "negative": it.negative,
            "classes": it.classes, "source_image_path": str(image_path_by_key[it.key]),
        })
    (args.out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    review_audit = {
        "problems_no_original_box": problems,
        "cross_class_conflicts": conflicts,
        "malformed_groups": malformed_groups,
        "duplicate_images": dup_report,
        "excluded_stems": excluded,
        "user_review_stems": user_review,
        "no_finding_stems": no_finding_stems,
        "out_of_scope_reclassified_boxes": [
            {"review_id": e["review_id"], "stem": e["stem"], "className": e["className"], "reason": e["reason"]}
            for e in out_of_scope_entries
        ],
    }
    (args.out_dir / "review_audit.json").write_text(json.dumps(review_audit, indent=2, ensure_ascii=False), encoding="utf-8")

    # --- Row-level export of everything that did NOT become a clean in-scope positive/negative,
    # using the POST cross-check decision (geometry/cross-class/scope downgrades included) ---
    needs_decision_path = args.out_dir / "needs_user_decision.csv"
    with needs_decision_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["run", "review_id", "group", "origin", "post_check_decision",
                          "className", "reason", "verify_verdict", "image_path"])
        for e in all_entries:
            if e["decision"] in ("KEEP", "ADJUST", "RECLASSIFY") and e["bbox"] is not None:
                continue  # survived every check as an in-scope positive
            if e["decision"] == "NO_FINDING" and e["stem"] in no_finding_stems:
                continue  # clean confirmed negative
            writer.writerow([e["run"], e["review_id"], e["group"], e["origin"], e["decision"],
                              e.get("className"), e["reason"], e.get("verify_verdict"), str(e["image_path"])])

    # --- Freeze-gate evaluation on the derived candidate, seed 42 + sweep ---
    ok, errors, detail = sim.evaluate(items, args.seed, policy, class_names)
    sweep_report = {"passing": [], "total": 0}
    if args.seed_sweep:
        lo, _, hi = args.seed_sweep.partition(":")
        lo, hi = int(lo), int(hi)
        passing = []
        for seed in range(lo, hi):
            good, _, _ = sim.evaluate(items, seed, policy, class_names)
            if good:
                passing.append(seed)
        sweep_report = {"passing_count": len(passing), "total": hi - lo, "first_20": passing[:20]}

    result = {
        "counts_before": {"TK": len(tk_boxes), "RE": len(re_boxes)},
        "final_decision_counts": {
            "TK": _count_decisions(tk_entries),
            "RE": _count_decisions(re_entries),
        },
        "items_in_candidate": len(items),
        "class_counts": detail["classCounts"],
        "confirmed_negatives": detail["confirmedNegatives"],
        "ratio": detail["ratio"] if detail["ratio"] != float("inf") else None,
        "splits": {s: {"images": d["images"], "groups": len(d["groups"]), "negatives": d["negatives"],
                        "classes": d["classes"]} for s, d in detail["splits"].items()},
        "gate_seed42_pass": ok,
        "gate_seed42_errors": errors,
        "seed_sweep": sweep_report,
        "review_audit": {k: (v if not isinstance(v, list) else len(v)) for k, v in review_audit.items()},
    }
    (args.out_dir / "freeze_gate_result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def _count_decisions(entries: list[dict]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for e in entries:
        counts[e["decision"]] = counts.get(e["decision"], 0) + 1
    return counts


if __name__ == "__main__":
    raise SystemExit(main())
