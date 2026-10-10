"""Build a small, prioritized, resumable first assessment package for Casper
from EXISTING review data only - no new visual review of the same stills,
no new fasit decisions. Writes everything to a NEW directory; never touches
review queues, original sources, or candidate v2.

Three outputs:
  1. video_link_status.csv - all 64 TEMPORAL_CONTEXT_NEEDED rows, cross-
     referenced against an F:\\ video listing by inspection group. Status is
     KANDIDAT (a video file exists for the group) or MANGLENDE (none found).
     Never VERIFIED - no exact frame/timestamp-match metadata exists in this
     environment (match_videos.py/frame_align.py were never run against
     these specific stems), so no clip is extracted and no timestamp is
     guessed from a similar filename.
  2. priority_tk_batch.csv - up to --max-tk TK USER_REVIEW rows, at most one
     per inspection group first (diversity), ranked by a keyword heuristic
     over the EXISTING reason text only (no new image look). This is a work
     suggestion, never a new ground-truth decision.
  3. candidate_negative_batch.csv - up to --max-negatives CANDIDATE_NEGATIVE
     stems, diverse across groups, for whole-image TK+RE negative review.

Every row keeps composite (run, review_id) identity, current status, a
source/context reference, a concrete assessment question, and empty columns
for the operator's decision.
"""

from __future__ import annotations

import argparse
import csv
import re
from collections import Counter
from pathlib import Path

POSITIVE_HINTS = re.compile(
    r"tydelig|distinkt|klar[ e]* kant|leppe|avgrenset åpning|reell sidegren|synlig tilkobling",
    re.IGNORECASE,
)
NEGATIVE_HINTS = re.compile(
    r"usikker|tvilsom|kan like gjerne være|ikke mulig|umulig|uklart|for uskarpt|"
    r"avleiring|rotinntrengning|ingen synlig|kunne ikke",
    re.IGNORECASE,
)


def score_reason(reason: str) -> int:
    """Heuristic only, over already-recorded text - never a new image look."""
    score = 0
    score += len(POSITIVE_HINTS.findall(reason))
    score -= len(NEGATIVE_HINTS.findall(reason))
    return score


def load_video_index(index_path: Path) -> dict[str, list[str]]:
    import json
    return json.loads(index_path.read_text(encoding="utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--user-review-csv", type=Path, required=True)
    ap.add_argument("--candidate-negative-csv", type=Path, required=True)
    ap.add_argument("--video-index", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--max-tk", type=int, default=20)
    ap.add_argument("--max-negatives", type=int, default=30)
    args = ap.parse_args()

    if args.out_dir.exists() and any(args.out_dir.iterdir()):
        raise SystemExit(f"FEIL: --out-dir {args.out_dir} finnes og er ikke tom - avbryter for å ikke overskrive")
    args.out_dir.mkdir(parents=True, exist_ok=True)

    ur_rows = list(csv.DictReader(args.user_review_csv.open(encoding="utf-8-sig")))
    cn_rows = list(csv.DictReader(args.candidate_negative_csv.open(encoding="utf-8-sig")))
    video_index = load_video_index(args.video_index)

    # --- 1. Video link status for all TEMPORAL_CONTEXT_NEEDED rows ---
    temporal_rows = [r for r in ur_rows if "TEMPORAL_CONTEXT_NEEDED" in r["post_check_reason"]]
    link_fields = ["run", "review_id", "group", "video_link_status", "candidate_video_files",
                   "reasoning", "clip_made"]
    link_out = args.out_dir / "video_link_status.csv"
    status_counts = Counter()
    with link_out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=link_fields)
        writer.writeheader()
        for r in temporal_rows:
            candidates = video_index.get(r["group"], [])
            if candidates:
                status = "KANDIDAT"
                reasoning = (f"{len(candidates)} videofil(er) funnet for gruppe {r['group']} på F:\\, "
                             "men ingen bekreftet ramme-/tidsstempel-kobling til denne spesifikke boksen "
                             "finnes i dette miljøet (match_videos.py/frame_align.py er ikke kjørt mot "
                             "denne raden) - eksakt posisjon er IKKE dokumentert.")
            else:
                status = "MANGLENDE"
                reasoning = f"Ingen videofil funnet for gruppe {r['group']} på F:\\."
            status_counts[status] += 1
            writer.writerow({
                "run": r["run"], "review_id": r["review_id"], "group": r["group"],
                "video_link_status": status,
                "candidate_video_files": ";".join(candidates) if candidates else "",
                "reasoning": reasoning,
                "clip_made": "NEI - posisjon kan ikke dokumenteres, se begrunnelse",
            })
    print(f"video_link_status.csv: {len(temporal_rows)} rader, {dict(status_counts)}")

    # --- 2. Priority TK batch (heuristic over existing text only) ---
    tk_ur = [r for r in ur_rows if r["run"] == "TK"]
    for r in tk_ur:
        r["_score"] = score_reason(r["post_check_reason"])
    tk_ur.sort(key=lambda r: r["_score"], reverse=True)

    selected: list[dict] = []
    seen_groups: set[str] = set()
    # Pass 1: at most one per group, highest score first, for diversity.
    for r in tk_ur:
        if len(selected) >= args.max_tk:
            break
        if r["group"] not in seen_groups:
            selected.append(r)
            seen_groups.add(r["group"])
    # Pass 2: only if the diverse pool didn't fill the quota, add remaining
    # highest-scored rows regardless of group repetition.
    if len(selected) < args.max_tk:
        remaining = [r for r in tk_ur if r not in selected]
        selected.extend(remaining[: args.max_tk - len(selected)])

    priority_fields = ["run", "review_id", "group", "current_status", "context_reference",
                        "assessment_question", "heuristic_note",
                        "operator_decision", "operator_new_class", "operator_new_bbox",
                        "reviewer", "timestamp", "operator_note"]
    priority_out = args.out_dir / "priority_tk_batch.csv"
    with priority_out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=priority_fields)
        writer.writeheader()
        for r in selected:
            writer.writerow({
                "run": r["run"], "review_id": r["review_id"], "group": r["group"],
                "current_status": "USER_REVIEW",
                "context_reference": r["path"],
                "assessment_question": "Er dette en ekte, avgrenset stikkledning (TK)? Hvis ja: er boksen "
                                        "tett rundt kun tilkoblingspunktet, eller trengs en ny boks?",
                "heuristic_note": f"tekstscore={r['_score']} (arbeidsforslag, ikke fasit) - basert på "
                                   "allerede registrert begrunnelse, ikke ny bildevurdering",
                "operator_decision": "", "operator_new_class": "", "operator_new_bbox": "",
                "reviewer": "", "timestamp": "", "operator_note": "",
            })
    print(f"priority_tk_batch.csv: {len(selected)} av {len(tk_ur)} tilgjengelige TK USER_REVIEW-rader "
          f"({len(seen_groups)} unike grupper)")

    # --- 3. Candidate-negative batch, diverse across groups ---
    by_group: dict[str, list[dict]] = {}
    for r in cn_rows:
        by_group.setdefault(r["group"], []).append(r)
    cn_selected: list[dict] = []
    group_list = sorted(by_group.keys())
    idx = 0
    while len(cn_selected) < args.max_negatives and any(by_group.values()):
        g = group_list[idx % len(group_list)]
        if by_group[g]:
            cn_selected.append(by_group[g].pop(0))
        idx += 1
        if idx > 10000:
            break

    neg_fields = ["run", "review_id_or_stem", "group", "current_status", "context_reference",
                  "assessment_question", "operator_decision_TK", "operator_decision_RE",
                  "reviewer", "timestamp", "operator_note"]
    neg_out = args.out_dir / "candidate_negative_batch.csv"
    with neg_out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=neg_fields)
        writer.writeheader()
        for r in cn_selected:
            writer.writerow({
                "run": r["run"], "review_id_or_stem": r["stem"], "group": r["group"],
                "current_status": "CANDIDATE_NEGATIVE",
                "context_reference": r["image_path"],
                "assessment_question": "Se HELE bildet (ikke bare den tidligere kandidatboksen): finnes "
                                        "det en reell TK ELLER RE noe sted i bildet? Kun 'nei til begge' "
                                        "gjør bildet til en faktisk bekreftet negativ.",
                "operator_decision_TK": "", "operator_decision_RE": "",
                "reviewer": "", "timestamp": "", "operator_note": "",
            })
    print(f"candidate_negative_batch.csv: {len(cn_selected)} av {len(cn_rows)} tilgjengelige "
          f"({len(group_list)} unike grupper)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
