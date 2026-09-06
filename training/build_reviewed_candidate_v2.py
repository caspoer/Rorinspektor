"""Build the CORRECTED TK/RE candidate (v2), fixing the known problems in
build_reviewed_candidate.py (v1, never committed):

  1. REFUTE no longer silently becomes NO_FINDING. A disagreement between
     reviewer and verifier becomes USER_REVIEW / VERIFY_DISAGREEMENT.
  2. NO_FINDING never becomes a hard CONFIRMED_NEGATIVE by itself. A false
     candidate box only proves that ONE box is wrong, not that the whole
     image was checked for both TK and RE. Every NO_FINDING-derived image
     is exported as CANDIDATE_NEGATIVE and is NOT counted in the
     authoritative freeze-gate run.
  3. YOLO_normaler_godkjent is NOT treated as confirmed. It is included as
     UNVERIFIED_NEGATIVE_CANDIDATE (visible in the manifest for audit) but
     excluded from confirmedNegatives, per the explicit choice documented
     in YOLO_NORMALER_GODKJENT_PROVENANCE_20260905.md (option B).
  4. Geometry is checked at FULL SOURCE PRECISION (training/full_precision_bbox.py),
     not the 6-decimal-rounded intermediate CSV, so a box sitting exactly on
     a boundary is not flipped by round-trip rounding alone.
  5. Every raw field is preserved distinctly and never overwritten:
     initial_decision, verify_verdict_v1, raw_final_decision,
     post_check_decision, post_check_reason. Composite identity is
     (run, review_id) throughout - review_id alone is reused across runs by
     design and must never be deduplicated on its own.
  6. Genuine re-verification (training/reverify results) takes precedence
     over the original run's decision wherever it exists, since the
     original run's own verify step was a 100%-CONFIRM rubber stamp for TK
     and RE batches 00-12.
  7. The build is atomic: written to a temp directory, then renamed into
     place. Refuses to touch an existing non-empty --out-dir unless
     --overwrite is given, and never leaves a stale label file behind
     (labels/ is always freshly written, never merged with a prior run).

Only genuinely confirmed items (positive boxes that survived every check,
and explicit CONFIRMED_NEGATIVE - currently none) feed the authoritative
freeze-gate Item list. CANDIDATE_NEGATIVE, UNVERIFIED_NEGATIVE_CANDIDATE,
USER_REVIEW and EXCLUDE are written to the manifest for audit but excluded
from the gate. It is expected and acceptable for this to fail the gate.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from full_precision_bbox import get_full_precision_bbox  # noqa: E402

SIM_PATH = REPO_ROOT / "training" / "simulate_freeze_gate.py"
GROUP_PATTERN = re.compile(r"^[A-Za-z]{1,3}\d{2,6}$")
IN_SCOPE_CLASSES = {"stikkledning", "retningsendring"}
OUT_OF_SCOPE_CLASSES = {"rorbrudd", "skjot_forsk"}
CLASS_ID = {"stikkledning": 0, "retningsendring": 1}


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


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest().upper()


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


def stem_of(review_id: str) -> str:
    return review_id.split("#", 1)[0]


def load_reverify_results(reverify_dir: Path) -> dict[tuple[str, str], dict]:
    out = {}
    for path in sorted(reverify_dir.glob("batch_*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for row in data.get("rows", []):
            out[(row["run"], row["review_id"])] = row
    return out


def load_boxes_csv(path: Path) -> dict[str, dict]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return {row["review_id"]: row for row in csv.DictReader(handle)}


def build_entries(composite_rows: list[dict], reverify_map: dict, boxes_by_run: dict) -> list[dict]:
    """One entry per (run, review_id) with every field kept distinct."""
    entries = []
    for row in composite_rows:
        run, review_id = row["_run"], row["review_id"]
        orig = boxes_by_run[run].get(review_id)
        if orig is None:
            entries.append({"run": run, "review_id": review_id, "problem": "ingen original boks funnet"})
            continue

        initial_decision = row["decision"]
        verify_verdict_v1 = row.get("verify_verdict")
        raw_final_decision = row["final_decision"]
        default_class = "stikkledning" if run == "TK" else "retningsendring"

        entry = {
            "run": run, "review_id": review_id, "stem": stem_of(review_id),
            "group": orig["inspection_group"], "origin": orig["origin"],
            "image_path": Path(orig["source_path"]),
            "initial_decision": initial_decision,
            "verify_verdict_v1": verify_verdict_v1,
            "raw_final_decision": raw_final_decision,
            "reverified": False,
            "post_check_decision": None,
            "post_check_reason": "",
            "className": None,
            "bbox": None,
        }

        reverify = reverify_map.get((run, review_id))
        if reverify is not None:
            entry["reverified"] = True
            proposed_class = row.get("new_class") if initial_decision == "RECLASSIFY" else default_class
            verdict = reverify["verdict"]
            if verdict == "KEEP":
                entry["post_check_decision"] = "KEEP"
                entry["post_check_reason"] = f"Genuint reverifisert: {reverify.get('reason', '')}"
                entry["className"] = proposed_class
                fp = get_full_precision_bbox(review_id, orig["origin"], run, REPO_ROOT)
                entry["bbox"] = fp or {k: float(orig[k]) for k in ("cx", "cy", "w", "h")}
            elif verdict == "ADJUST":
                entry["post_check_decision"] = "ADJUST"
                entry["post_check_reason"] = f"Genuint reverifisert, boks korrigert: {reverify.get('reason', '')}"
                entry["className"] = proposed_class
                nb = reverify.get("new_bbox") or {}
                if isinstance(nb, (list, tuple)) and len(nb) == 4:
                    nb = dict(zip(("cx", "cy", "w", "h"), nb))
                try:
                    entry["bbox"] = {k: float(nb[k]) for k in ("cx", "cy", "w", "h")}
                except (KeyError, TypeError, ValueError):
                    entry["post_check_decision"] = "USER_REVIEW"
                    entry["post_check_reason"] = f"ADJUST fra reverifisering uten gyldig new_bbox ({nb!r})"
            else:  # USER_REVIEW from reverification
                entry["post_check_decision"] = "USER_REVIEW"
                reason = reverify.get("reason", "")
                if reverify.get("needs_temporal_context"):
                    reason = f"TEMPORAL_CONTEXT_NEEDED: {reason}"
                entry["post_check_reason"] = reason
        else:
            # Not in the real-reverification target set: either never a
            # positive claim (EXCLUDE/NO_FINDING/USER_REVIEW), or a RE
            # batch 13-18 KEEP that already had genuine independent
            # verification in the original run.
            if initial_decision in ("KEEP", "ADJUST", "RECLASSIFY") and verify_verdict_v1 == "REFUTE":
                entry["post_check_decision"] = "USER_REVIEW"
                entry["post_check_reason"] = f"VERIFY_DISAGREEMENT: {row.get('verify_reason', '')}"
            elif initial_decision == "KEEP":
                entry["post_check_decision"] = "KEEP"
                entry["post_check_reason"] = "RE batch 13-18: genuint uavhengig verifisert (CONFIRM)"
                entry["className"] = default_class
                fp = get_full_precision_bbox(review_id, orig["origin"], run, REPO_ROOT)
                entry["bbox"] = fp or {k: float(orig[k]) for k in ("cx", "cy", "w", "h")}
            else:
                entry["post_check_decision"] = initial_decision
                entry["post_check_reason"] = row.get("reason", "")

        entries.append(entry)
    return entries


def apply_geometry_and_scope_checks(sim, entries: list[dict]) -> dict:
    audit = {"geometry_rejections": [], "out_of_scope": [], "cross_class_conflicts": []}

    for e in entries:
        if e.get("bbox") is None:
            continue
        b = e["bbox"]
        if not sim.box_passes_gate(b["cx"], b["cy"], b["w"], b["h"]):
            audit["geometry_rejections"].append({"run": e["run"], "review_id": e["review_id"], "bbox": b})
            e["post_check_decision"] = "USER_REVIEW"
            e["post_check_reason"] = f"GEOMETRY_INVALID (fullpresisjon): {b}; {e['post_check_reason']}"
            e["bbox"] = None
            e["className"] = None

    for e in entries:
        if e.get("className") in OUT_OF_SCOPE_CLASSES:
            audit["out_of_scope"].append({"run": e["run"], "review_id": e["review_id"], "className": e["className"]})

    by_stem: dict[str, list[dict]] = {}
    for e in entries:
        if e.get("bbox") is not None and e.get("className") in IN_SCOPE_CLASSES:
            by_stem.setdefault(e["stem"], []).append(e)
    for stem, group in by_stem.items():
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                a, b = group[i], group[j]
                if a["className"] != b["className"] and iou(a["bbox"], b["bbox"]) > 0.5:
                    audit["cross_class_conflicts"].append(
                        (a["review_id"], b["review_id"], stem, a["className"], b["className"]))
                    for x in (a, b):
                        x["post_check_decision"] = "USER_REVIEW"
                        x["post_check_reason"] = f"CROSS_CLASS_CONFLICT with {b['review_id'] if x is a else a['review_id']}; {x['post_check_reason']}"
                        x["bbox"] = None
                        x["className"] = None
    return audit


def classify_stems(entries: list[dict]) -> dict:
    """Group entries by stem and decide each stem's status.

    A stem becomes CANDIDATE_NEGATIVE (never CONFIRMED_NEGATIVE) only when
    every entry for it is NO_FINDING - and even then it is not proof the
    whole image was checked for both TK and RE, just that no candidate box
    on it survived review.
    """
    positives_by_stem: dict[str, list[dict]] = {}
    decision_by_stem: dict[str, set[str]] = {}
    rep_by_stem: dict[str, dict] = {}
    for e in entries:
        decision_by_stem.setdefault(e["stem"], set()).add(e["post_check_decision"])
        rep_by_stem[e["stem"]] = e
        if e["bbox"] is not None and e["className"] in IN_SCOPE_CLASSES:
            positives_by_stem.setdefault(e["stem"], []).append(e)

    candidate_negative_stems, user_review_stems, excluded_stems = [], [], []
    for stem, decisions in decision_by_stem.items():
        if stem in positives_by_stem:
            continue
        if "USER_REVIEW" in decisions:
            user_review_stems.append(stem)
        elif "EXCLUDE" in decisions:
            excluded_stems.append(stem)
        elif decisions == {"NO_FINDING"}:
            candidate_negative_stems.append(stem)

    return {
        "positives_by_stem": positives_by_stem,
        "candidate_negative_stems": candidate_negative_stems,
        "user_review_stems": user_review_stems,
        "excluded_stems": excluded_stems,
        "rep_by_stem": rep_by_stem,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--composite-rows", type=Path, required=True)
    ap.add_argument("--reverify-dir", type=Path, required=True)
    ap.add_argument("--tk-boxes-csv", type=Path, required=True)
    ap.add_argument("--re-boxes-csv", type=Path, required=True)
    ap.add_argument("--unverified-negatives", type=Path, action="append", default=[],
                     help="e.g. YOLO_normaler_godkjent - included as UNVERIFIED_NEGATIVE_CANDIDATE, never counted as confirmed")
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--seed-sweep", default="0:1000")
    args = ap.parse_args()

    if args.out_dir.exists() and any(args.out_dir.iterdir()) and not args.overwrite:
        raise SystemExit(f"FEIL: --out-dir {args.out_dir} finnes og er ikke tom. Bruk --overwrite for å bygge på nytt.")

    sim = load_simulator()
    policy, class_names = sim.load_policy("fp-tk-re-v1")

    composite_rows = json.loads(args.composite_rows.read_text(encoding="utf-8"))
    reverify_map = load_reverify_results(args.reverify_dir)
    boxes_by_run = {"TK": load_boxes_csv(args.tk_boxes_csv), "RE": load_boxes_csv(args.re_boxes_csv)}

    entries = build_entries(composite_rows, reverify_map, boxes_by_run)
    problems = [e for e in entries if "problem" in e]
    entries = [e for e in entries if "problem" not in e]

    malformed_groups = sorted({e["group"] for e in entries if not GROUP_PATTERN.match(e["group"])})
    audit = apply_geometry_and_scope_checks(sim, entries)
    audit["malformed_groups"] = malformed_groups
    audit["problems_no_original_box"] = problems

    # --- Classify every stem by its final status ---
    classified = classify_stems(entries)
    positives_by_stem = classified["positives_by_stem"]
    candidate_negative_stems = classified["candidate_negative_stems"]
    user_review_stems = classified["user_review_stems"]
    excluded_stems = classified["excluded_stems"]
    rep_by_stem = classified["rep_by_stem"]

    def digest_for(path: Path) -> str:
        return sha256_file(path) if path.is_file() else f"MISSING:{path}"

    Item = sim.Item
    manifest_rows = []
    gate_items: list = []
    seen_digest: dict[str, str] = {}
    dup_report = []

    for stem, group in positives_by_stem.items():
        rep = group[0]
        digest = digest_for(rep["image_path"])
        if digest in seen_digest:
            dup_report.append((stem, seen_digest[digest]))
            continue
        seen_digest[digest] = stem
        classes: dict[str, int] = {}
        for e in group:
            classes[e["className"]] = classes.get(e["className"], 0) + 1
        gate_items.append(Item(key=stem, group=rep["group"], digest=digest, negative=False,
                                classes=classes, origin=f"reviewed:{rep['run']}"))
        manifest_rows.append({
            "stem": stem, "group": rep["group"], "status": "TRAINING_POSITIVE",
            "classes": classes, "source_image_path": str(rep["image_path"]),
            "boxes": [{"run": e["run"], "review_id": e["review_id"], "className": e["className"],
                       "bbox": e["bbox"], "post_check_reason": e["post_check_reason"]} for e in group],
        })

    for stem in candidate_negative_stems:
        rep = rep_by_stem[stem]
        digest = digest_for(rep["image_path"])
        if digest in seen_digest:
            dup_report.append((stem, seen_digest[digest]))
            continue
        seen_digest[digest] = stem
        # CANDIDATE_NEGATIVE is exported for audit but NEVER fed into the
        # authoritative gate_items list - see module docstring point 2.
        manifest_rows.append({
            "stem": stem, "group": rep["group"], "status": "CANDIDATE_NEGATIVE",
            "classes": {}, "source_image_path": str(rep["image_path"]),
            "evidence": "Alle vurderte kandidatbokser på bildet endte NO_FINDING; "
                        "IKKE hele-bilde-kontrollert for både TK og RE.",
            "full_image_reviewed_documented": False,
        })

    # USER_REVIEW and EXCLUDE stems are deliberately NOT written into the
    # dataset manifest/labels at all - "unresolved" has no meaningful label,
    # not even an empty one, and oppgave 7 explicitly bars them from the
    # training candidate. They remain fully traceable in review_audit.json
    # (stem lists below) and in the dedicated queue CSVs from
    # export_review_queues.py, which read box-level detail from
    # all_entries_post_check.json.

    unverified_negative_count = 0
    for root in args.unverified_negatives:
        for image in sorted(root.iterdir()):
            if image.suffix.lower() in sim.IMAGE_SUFFIXES:
                digest = digest_for(image)
                if digest in seen_digest:
                    dup_report.append((image.stem, seen_digest[digest]))
                    continue
                seen_digest[digest] = image.stem
                unverified_negative_count += 1
                manifest_rows.append({
                    "stem": image.stem, "group": sim.group_for_stem(image.stem),
                    "status": "UNVERIFIED_NEGATIVE_CANDIDATE",
                    "classes": {}, "source_image_path": str(image),
                    "evidence": f"Fra {root.name}; ikke eksplisitt bekreftet av Casper. "
                                "Se YOLO_NORMALER_GODKJENT_PROVENANCE_20260905.md.",
                })
                # NOT added to gate_items - never counted as confirmed.

    # --- Atomic build: write everything to a temp dir, then rename into place ---
    if args.out_dir.exists() and args.overwrite:
        shutil.rmtree(args.out_dir)
    tmp_dir = Path(tempfile.mkdtemp(prefix="candidate_v2_build_", dir=str(args.out_dir.parent)))
    labels_dir = tmp_dir / "labels"
    labels_dir.mkdir()
    for row in manifest_rows:
        if row["status"] != "TRAINING_POSITIVE":
            continue
        lines = [f"{CLASS_ID[b['className']]} {b['bbox']['cx']:.8f} {b['bbox']['cy']:.8f} "
                 f"{b['bbox']['w']:.8f} {b['bbox']['h']:.8f}" for b in row["boxes"]]
        (labels_dir / f"{row['stem']}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    # Every negative status (CANDIDATE_NEGATIVE, UNVERIFIED_NEGATIVE_CANDIDATE)
    # also gets an empty label file so manifest stems == label stems exactly,
    # matching what a real training run would expect on disk; they are still
    # excluded from gate_items regardless of the empty label file existing.
    for row in manifest_rows:
        if row["status"] in ("CANDIDATE_NEGATIVE", "UNVERIFIED_NEGATIVE_CANDIDATE"):
            (labels_dir / f"{row['stem']}.txt").write_text("", encoding="utf-8")

    manifest_path = tmp_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest_rows, indent=2, ensure_ascii=False), encoding="utf-8")
    audit["duplicate_images"] = dup_report
    audit["user_review_stems"] = user_review_stems
    audit["excluded_stems"] = excluded_stems
    audit["candidate_negative_stems"] = candidate_negative_stems
    (tmp_dir / "review_audit.json").write_text(json.dumps(audit, indent=2, ensure_ascii=False), encoding="utf-8")

    # Box-level export of every entry with every field kept distinct, for the
    # clean USER_REVIEW / CANDIDATE_NEGATIVE queue builders (a stem-level
    # manifest status alone loses the per-box reason/geometry needed there).
    entries_export = [
        {
            "run": e["run"], "review_id": e["review_id"], "group": e["group"], "origin": e["origin"],
            "image_path": str(e["image_path"]),
            "initial_decision": e["initial_decision"], "verify_verdict_v1": e["verify_verdict_v1"],
            "raw_final_decision": e["raw_final_decision"], "reverified": e["reverified"],
            "post_check_decision": e["post_check_decision"], "post_check_reason": e["post_check_reason"],
            "className": e["className"], "bbox": e["bbox"],
        }
        for e in entries
    ]
    (tmp_dir / "all_entries_post_check.json").write_text(
        json.dumps(entries_export, indent=2, ensure_ascii=False), encoding="utf-8")

    # --- Integrity proof: manifest stems == label stems exactly ---
    manifest_stems = {r["stem"] for r in manifest_rows}
    label_stems = {p.stem for p in labels_dir.glob("*.txt")}
    stem_mismatch = manifest_stems.symmetric_difference(label_stems)

    # --- Freeze gate on gate_items only (real positives; confirmed negatives: none) ---
    ok, errors, detail = sim.evaluate(gate_items, args.seed, policy, class_names)
    sweep_report = {}
    if args.seed_sweep:
        lo, _, hi = args.seed_sweep.partition(":")
        lo, hi = int(lo), int(hi)
        passing = [seed for seed in range(lo, hi) if sim.evaluate(gate_items, seed, policy, class_names)[0]]
        sweep_report = {"passing_count": len(passing), "total": hi - lo, "first_20": passing[:20]}

    status_counts: dict[str, int] = {}
    for r in manifest_rows:
        status_counts[r["status"]] = status_counts.get(r["status"], 0) + 1

    fingerprint = sha256_text(json.dumps(manifest_rows, sort_keys=True, ensure_ascii=False))
    freeze_gate_result = {
        "candidate_dir": str(args.out_dir),
        "manifest_rows": len(manifest_rows),
        "label_files": len(list(labels_dir.glob("*.txt"))),
        "manifest_label_stems_match": not stem_mismatch,
        "stem_mismatch": sorted(stem_mismatch),
        "status_counts": status_counts,
        "class_counts": detail["classCounts"],
        "confirmed_negatives_in_gate": detail["confirmedNegatives"],
        "unverified_negative_candidates_excluded": unverified_negative_count,
        "user_review_excluded": len(user_review_stems),
        "excluded_excluded": len(excluded_stems),
        "candidate_negative_excluded": len(candidate_negative_stems),
        "ratio": None if detail["ratio"] == float("inf") else detail["ratio"],
        "splits": {s: {"images": d["images"], "groups": len(d["groups"]), "negatives": d["negatives"],
                        "classes": d["classes"]} for s, d in detail["splits"].items()},
        "gate_seed42_pass": ok,
        "gate_seed42_errors": errors,
        "seed_sweep": sweep_report,
        "candidate_fingerprint_sha256": fingerprint,
        "audit_summary": {k: (v if not isinstance(v, list) else len(v)) for k, v in audit.items()},
    }
    (tmp_dir / "freeze_gate_result.json").write_text(
        json.dumps(freeze_gate_result, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.out_dir.exists():
        shutil.rmtree(args.out_dir)
    tmp_dir.rename(args.out_dir)

    print(json.dumps(freeze_gate_result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
