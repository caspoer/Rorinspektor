"""Build the two clean operator queues from all_entries_post_check.json:

  * USER_REVIEW queue - ONLY rows whose post_check_decision is USER_REVIEW.
    No ordinary EXCLUDE, no ordinary NO_FINDING, no clean KEEP/ADJUST.
  * CANDIDATE_NEGATIVE queue - images where every candidate box ended
    NO_FINDING, explicitly marked as unconfirmed (not CONFIRMED_NEGATIVE)
    with the evidence basis and full-image-review status recorded per row.

Also writes a compact JSON summary (totals per run + reason category) for
each queue.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path


def reason_category(reason: str) -> str:
    reason = reason or ""
    if "VERIFY_DISAGREEMENT" in reason:
        return "VERIFY_DISAGREEMENT"
    if "TEMPORAL_CONTEXT_NEEDED" in reason:
        return "TEMPORAL_CONTEXT_NEEDED"
    if "GEOMETRY_INVALID" in reason:
        return "GEOMETRY_INVALID"
    if "CROSS_CLASS_CONFLICT" in reason:
        return "CROSS_CLASS_CONFLICT"
    if "MISSING_SOURCE" in reason:
        return "MISSING_SOURCE"
    if "uspesifisert" in reason.lower() or "annet" in reason.lower():
        return "UNSPECIFIED_CLASS"
    return "OTHER"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--entries", type=Path, required=True, help="all_entries_post_check.json")
    ap.add_argument("--user-review-out", type=Path, required=True)
    ap.add_argument("--candidate-negative-out", type=Path, required=True)
    ap.add_argument("--summary-out", type=Path, required=True)
    args = ap.parse_args()

    entries = json.loads(args.entries.read_text(encoding="utf-8"))

    user_review_rows = [e for e in entries if e["post_check_decision"] == "USER_REVIEW"]

    # Group by the same stem convention classify_stems() uses in the candidate builder.
    stem_re = re.compile(r"^(?P<stem>.+)#[BM]\d+$")

    def stem_of(review_id: str) -> str:
        m = stem_re.match(review_id)
        return m["stem"] if m else review_id

    by_stem: dict[str, list[dict]] = {}
    for e in entries:
        by_stem.setdefault(stem_of(e["review_id"]), []).append(e)

    candidate_negative_rows = []
    for stem, group in by_stem.items():
        decisions = {e["post_check_decision"] for e in group}
        if decisions == {"NO_FINDING"}:
            rep = group[0]
            candidate_negative_rows.append({
                "stem": stem, "group": rep["group"], "run": rep["run"], "origin": rep["origin"],
                "image_path": rep["image_path"], "status": "CANDIDATE_NEGATIVE",
                "boxes_checked": len(group),
                "evidence": "Alle vurderte kandidatbokser endte NO_FINDING",
                "full_image_reviewed_for_TK_and_RE_documented": False,
                "note": "IKKE CONFIRMED_NEGATIVE - kun de foreslåtte kandidatboksene er avkreftet, "
                        "ikke hele bildet kontrollert for begge klasser.",
            })

    fieldnames = [
        "run", "review_id", "group", "origin", "path", "orig_cx", "orig_cy", "orig_w", "orig_h",
        "initial_decision", "verify_verdict_v1", "post_check_decision", "post_check_reason",
        "proposed_new_class", "proposed_new_bbox",
        "user_final_decision", "user_new_class", "user_new_bbox", "user_note",
    ]
    args.user_review_out.parent.mkdir(parents=True, exist_ok=True)
    with args.user_review_out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for e in user_review_rows:
            writer.writerow({
                "run": e["run"], "review_id": e["review_id"], "group": e["group"], "origin": e["origin"],
                "path": e["image_path"],
                "orig_cx": "", "orig_cy": "", "orig_w": "", "orig_h": "",
                "initial_decision": e["initial_decision"], "verify_verdict_v1": e["verify_verdict_v1"] or "",
                "post_check_decision": e["post_check_decision"], "post_check_reason": e["post_check_reason"],
                "proposed_new_class": e["className"] or "",
                "proposed_new_bbox": json.dumps(e["bbox"]) if e["bbox"] else "",
                "user_final_decision": "", "user_new_class": "", "user_new_bbox": "", "user_note": "",
            })

    with args.candidate_negative_out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(candidate_negative_rows[0].keys()) if candidate_negative_rows else
                                 ["stem", "group", "run", "origin", "image_path", "status", "boxes_checked",
                                  "evidence", "full_image_reviewed_for_TK_and_RE_documented", "note"])
        writer.writeheader()
        writer.writerows(candidate_negative_rows)

    summary = {
        "user_review": {
            "total_rows": len(user_review_rows),
            "by_run": dict(Counter(e["run"] for e in user_review_rows)),
            "by_reason_category": dict(Counter(reason_category(e["post_check_reason"]) for e in user_review_rows)),
        },
        "candidate_negative": {
            "total_stems": len(candidate_negative_rows),
            "by_run": dict(Counter(r["run"] for r in candidate_negative_rows)),
            "confirmed_negative_count": 0,
            "note": "Ingen av disse er CONFIRMED_NEGATIVE. Alle krever eksplisitt "
                    "helbildeproveniens før de kan telle som bekreftet negativ.",
        },
    }
    args.summary_out.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"USER_REVIEW: {len(user_review_rows)} rader -> {args.user_review_out}")
    print(f"CANDIDATE_NEGATIVE: {len(candidate_negative_rows)} bilder -> {args.candidate_negative_out}")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
