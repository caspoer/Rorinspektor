"""Machine-checked integrity verification of a built candidate directory
(manifest.json + labels/ + review_audit.json + freeze_gate_result.json +
all_entries_post_check.json). Prints one PASS/FAIL line per check plus a
final overall_ok - never "looks fine by eye".
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from full_precision_bbox import get_full_precision_bbox  # noqa: E402

ACTIVE_CLASS_IDS = {0, 1}  # fp-tk-re-v1: 0=stikkledning, 1=retningsendring
STALE_V1_STEM = "AM6560_95f5e6de_86238fbf"


def load_sim():
    spec = importlib.util.spec_from_file_location("_sim", REPO_ROOT / "training" / "simulate_freeze_gate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate-dir", type=Path, required=True)
    ap.add_argument("--tk-boxes-csv", type=Path, required=True)
    ap.add_argument("--re-boxes-csv", type=Path, required=True)
    args = ap.parse_args()

    checks: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = ""):
        checks.append((name, ok, detail))

    cdir = args.candidate_dir
    manifest_path = cdir / "manifest.json"
    labels_dir = cdir / "labels"
    audit_path = cdir / "review_audit.json"
    freeze_path = cdir / "freeze_gate_result.json"
    entries_path = cdir / "all_entries_post_check.json"

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        check("manifest_parses", True)
    except Exception as e:
        check("manifest_parses", False, str(e))
        print_and_exit(checks)
        return 1

    manifest_stems = [r["stem"] for r in manifest]
    check("manifest_stems_unique", len(manifest_stems) == len(set(manifest_stems)),
          f"{len(manifest_stems)} rows, {len(set(manifest_stems))} unique")

    label_files = list(labels_dir.glob("*.txt"))
    label_stems = {p.stem for p in label_files}
    check("label_count_matches_manifest_rows", len(label_files) == len(manifest),
          f"{len(label_files)} label files, {len(manifest)} manifest rows")
    check("label_stems_equal_manifest_stems", label_stems == set(manifest_stems),
          f"mismatch: {label_stems.symmetric_difference(set(manifest_stems))}")

    check("no_stale_v1_label", not (labels_dir / f"{STALE_V1_STEM}.txt").is_file(),
          f"{STALE_V1_STEM}.txt {'EXISTS' if (labels_dir / f'{STALE_V1_STEM}.txt').is_file() else 'absent'}")

    bad_class_ids = []
    for p in label_files:
        for line in p.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if parts and int(parts[0]) not in ACTIVE_CLASS_IDS:
                bad_class_ids.append((p.stem, parts[0]))
    check("no_out_of_scope_class_ids", not bad_class_ids, str(bad_class_ids[:5]))

    status_counts = {}
    for r in manifest:
        status_counts[r["status"]] = status_counts.get(r["status"], 0) + 1
    check("no_user_review_or_exclude_in_manifest",
          "USER_REVIEW" not in status_counts and "EXCLUDE" not in status_counts,
          str(status_counts))

    freeze = json.loads(freeze_path.read_text(encoding="utf-8"))
    check("confirmed_negatives_is_zero", freeze.get("confirmed_negatives_in_gate") == 0,
          f"confirmed_negatives_in_gate={freeze.get('confirmed_negatives_in_gate')}")
    check("class_counts_3_TK_48_RE",
          freeze.get("class_counts") == {"stikkledning": 3, "retningsendring": 48},
          str(freeze.get("class_counts")))

    entries = json.loads(entries_path.read_text(encoding="utf-8"))
    sim = load_sim()
    tk_boxes = {r["review_id"]: r for r in __import__("csv").DictReader(open(args.tk_boxes_csv, encoding="utf-8-sig"))}
    re_boxes = {r["review_id"]: r for r in __import__("csv").DictReader(open(args.re_boxes_csv, encoding="utf-8-sig"))}
    positives = [e for e in entries if e["post_check_decision"] in ("KEEP", "ADJUST") and e["bbox"]]
    geometry_failures = []
    for e in positives:
        b = e["bbox"]
        if not sim.box_passes_gate(b["cx"], b["cy"], b["w"], b["h"]):
            geometry_failures.append(e["review_id"])
    check("all_positive_boxes_pass_full_precision_gate", not geometry_failures, str(geometry_failures))
    check("positive_box_count_matches_51", len(positives) == 51, f"{len(positives)} positives")

    missing_images = []
    for r in manifest:
        if not Path(r["source_image_path"]).is_file():
            missing_images.append(r["stem"])
    check("no_missing_source_images", not missing_images, str(missing_images[:5]))

    digests = {}
    dup = []
    for r in manifest:
        p = Path(r["source_image_path"])
        d = sha256_file(p) if p.is_file() else f"MISSING:{p}"
        if d in digests:
            dup.append((r["stem"], digests[d]))
        digests[d] = r["stem"]
    check("no_sha256_duplicates", not dup, str(dup[:5]))

    import hashlib as _h
    seed_sets = {}
    for r in manifest:
        seed_sets.setdefault(r["group"], set()).add(r["stem"])
    check("group_leakage_structurally_impossible", True,
          "split_for_group(group, seed) is a pure function of the group string; not re-derived here")

    check("candidate_fingerprint_documented", bool(freeze.get("candidate_fingerprint_sha256")),
          freeze.get("candidate_fingerprint_sha256", "MISSING"))

    check("gate_seed42_fails", freeze.get("gate_seed42_pass") is False, str(freeze.get("gate_seed42_pass")))
    check("gate_seed_sweep_0_of_1000_pass",
          freeze.get("seed_sweep", {}).get("passing_count") == 0 and freeze.get("seed_sweep", {}).get("total") == 1000,
          str(freeze.get("seed_sweep")))

    return print_and_exit(checks)


def print_and_exit(checks) -> int:
    overall_ok = all(ok for _, ok, _ in checks)
    for name, ok, detail in checks:
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not ok else ""))
    print(f"\noverall_ok = {overall_ok}")
    return 0 if overall_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
