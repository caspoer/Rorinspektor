"""Validate the raw TK/RE review batch files without modifying them.

Reads every batch_XX.json (plus zap_0099_missing_source.json for RE) as-is,
checks structure, and writes a machine-readable validation report. Never
rewrites a batch file unless it is syntactically invalid (a trailing-junk
repair is a separate, explicit, logged operation - see repair_batch_json.py).

Identity used throughout: composite (run, review_id) - review_id alone is
NOT unique across the TK and RE runs and must never be deduplicated on its
own.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

ALLOWED_DECISIONS = {"KEEP", "ADJUST", "RECLASSIFY", "EXCLUDE", "NO_FINDING", "USER_REVIEW"}
ALLOWED_CLASSES = {"stikkledning", "retningsendring", "rorbrudd", "skjot_forsk", "annet"}
REQUIRED_FIELDS = {"review_id", "group", "origin", "decision", "reason", "final_decision"}


def load_json_strict(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def validate_run(run_name: str, results_dir: Path, batches_dir: Path, n_batches: int,
                  extra_files: list[Path]) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    all_rows: list[dict] = []
    per_batch: dict[str, int] = {}

    for i in range(n_batches):
        batch_name = f"batch_{i:02d}"
        rf = results_dir / f"{batch_name}.json"
        bf = batches_dir / f"{batch_name}.csv"
        if not rf.is_file():
            errors.append(f"{run_name}/{batch_name}: resultatfil mangler")
            continue
        try:
            data = load_json_strict(rf)
        except Exception as e:
            errors.append(f"{run_name}/{batch_name}: JSON-parsefeil: {e}")
            continue
        rows = data.get("rows")
        if not isinstance(rows, list):
            errors.append(f"{run_name}/{batch_name}: mangler eller ugyldig 'rows'-felt")
            continue
        expected = None
        if bf.is_file():
            expected = sum(1 for _ in csv.DictReader(bf.open(encoding="utf-8-sig")))
            if len(rows) != expected:
                errors.append(f"{run_name}/{batch_name}: {len(rows)} rader, forventet {expected} (fra {bf.name})")
        per_batch[batch_name] = len(rows)

        seen_ids_in_batch: set[str] = set()
        for r in rows:
            rid = r.get("review_id")
            if rid in seen_ids_in_batch:
                errors.append(f"{run_name}/{batch_name}: duplikat review_id internt i batch: {rid}")
            seen_ids_in_batch.add(rid)

            missing = REQUIRED_FIELDS - set(r.keys())
            if missing:
                errors.append(f"{run_name}/{batch_name}/{rid}: mangler felt {sorted(missing)}")
                continue
            if r["decision"] not in ALLOWED_DECISIONS:
                errors.append(f"{run_name}/{batch_name}/{rid}: ugyldig decision {r['decision']!r}")
            if r["final_decision"] not in ALLOWED_DECISIONS:
                errors.append(f"{run_name}/{batch_name}/{rid}: ugyldig final_decision {r['final_decision']!r}")
            if r["decision"] == "ADJUST":
                nb = r.get("new_bbox")
                valid = False
                if isinstance(nb, dict) and all(k in nb for k in ("cx", "cy", "w", "h")):
                    valid = True
                elif isinstance(nb, (list, tuple)) and len(nb) == 4:
                    valid = True
                    warnings.append(f"{run_name}/{batch_name}/{rid}: new_bbox er liste, ikke objekt (akseptert, men avvik fra skjema)")
                if not valid:
                    errors.append(f"{run_name}/{batch_name}/{rid}: ADJUST uten gyldig new_bbox ({nb!r})")
            if r["decision"] == "RECLASSIFY":
                nc = r.get("new_class")
                if nc not in ALLOWED_CLASSES:
                    errors.append(f"{run_name}/{batch_name}/{rid}: RECLASSIFY med ugyldig new_class ({nc!r})")

            row_copy = dict(r)
            row_copy["_run"] = run_name
            row_copy["_batch"] = batch_name
            all_rows.append(row_copy)

        if bf.is_file():
            csv_ids = {row["review_id"] for row in csv.DictReader(bf.open(encoding="utf-8-sig"))}
            json_ids = {r.get("review_id") for r in rows}
            if csv_ids != json_ids:
                missing_ids = csv_ids - json_ids
                extra_ids = json_ids - csv_ids
                if missing_ids:
                    errors.append(f"{run_name}/{batch_name}: review_id i kilde-CSV men ikke i JSON: {sorted(missing_ids)}")
                if extra_ids:
                    errors.append(f"{run_name}/{batch_name}: review_id i JSON men ikke i kilde-CSV: {sorted(extra_ids)}")

    for ef in extra_files:
        if not ef.is_file():
            errors.append(f"{run_name}: ekstra-fil mangler: {ef}")
            continue
        try:
            data = load_json_strict(ef)
        except Exception as e:
            errors.append(f"{run_name}/{ef.name}: JSON-parsefeil: {e}")
            continue
        rows = data.get("rows", [])
        for r in rows:
            row_copy = dict(r)
            row_copy["_run"] = run_name
            row_copy["_batch"] = ef.stem
            all_rows.append(row_copy)
        per_batch[ef.stem] = len(rows)

    composite_ids = [(run_name, r.get("review_id")) for r in all_rows]
    dupe_composite = len(composite_ids) - len(set(composite_ids))
    if dupe_composite:
        errors.append(f"{run_name}: {dupe_composite} duplikate (run, review_id)-par")

    bare_id_counter: dict[str, int] = {}
    for r in all_rows:
        bare_id_counter[r["review_id"]] = bare_id_counter.get(r["review_id"], 0) + 1
    bare_dupes = {k: v for k, v in bare_id_counter.items() if v > 1}
    if bare_dupes:
        warnings.append(f"{run_name}: {len(bare_dupes)} review_id opptrer flere ganger INNEN denne kjøringen alene "
                         f"(separat fra tvers-kjøring-kollisjon, som er forventet og OK): {list(bare_dupes)[:5]}")

    return {
        "run": run_name,
        "total_rows": len(all_rows),
        "per_batch_row_counts": per_batch,
        "errors": errors,
        "warnings": warnings,
        "rows": all_rows,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tk-results", type=Path, required=True)
    ap.add_argument("--tk-batches", type=Path, required=True)
    ap.add_argument("--tk-n-batches", type=int, default=31)
    ap.add_argument("--re-results", type=Path, required=True)
    ap.add_argument("--re-batches", type=Path, required=True)
    ap.add_argument("--re-n-batches", type=int, default=19)
    ap.add_argument("--re-extra", type=Path, action="append", default=[])
    ap.add_argument("--expected-tk-total", type=int, default=361)
    ap.add_argument("--expected-re-total", type=int, default=229)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    tk = validate_run("TK", args.tk_results, args.tk_batches, args.tk_n_batches, [])
    re_ = validate_run("RE", args.re_results, args.re_batches, args.re_n_batches, args.re_extra)

    if tk["total_rows"] != args.expected_tk_total:
        tk["errors"].append(f"TK totalsum {tk['total_rows']} != forventet {args.expected_tk_total}")
    if re_["total_rows"] != args.expected_re_total:
        re_["errors"].append(f"RE totalsum {re_['total_rows']} != forventet {args.expected_re_total}")

    # cross-run composite identity check: same (run, review_id) must be unique GLOBALLY;
    # the SAME review_id string appearing in both TK and RE is expected and fine.
    cross_dupe = set(("TK", r["review_id"]) for r in tk["rows"]) & set(("RE", r["review_id"]) for r in re_["rows"])

    report = {
        "generated_by": "training/validate_review_batches.py",
        "identity_model": "composite (run, review_id); review_id alone is reused across TK/RE by design",
        "tk": {k: v for k, v in tk.items() if k != "rows"},
        "re": {k: v for k, v in re_.items() if k != "rows"},
        "overall_ok": not tk["errors"] and not re_["errors"],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    all_rows = tk["rows"] + re_["rows"]
    rows_out_path = args.out.parent / "_all_rows_composite.json"
    rows_out_path.write_text(json.dumps(all_rows, ensure_ascii=False), encoding="utf-8")

    print(json.dumps({k: v for k, v in report.items() if k not in ("tk", "re")}, indent=2, ensure_ascii=False))
    print(f"TK: {tk['total_rows']} rader, {len(tk['errors'])} feil, {len(tk['warnings'])} advarsler")
    print(f"RE: {re_['total_rows']} rader, {len(re_['errors'])} feil, {len(re_['warnings'])} advarsler")
    for e in tk["errors"] + re_["errors"]:
        print(f"  FEIL: {e}")
    for w in tk["warnings"] + re_["warnings"]:
        print(f"  ADVARSEL: {w}")
    print(f"Rapport skrevet til {args.out}")
    print(f"Sammenslåtte rader (med _run/_batch) skrevet til {rows_out_path}")
    return 0 if report["overall_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
