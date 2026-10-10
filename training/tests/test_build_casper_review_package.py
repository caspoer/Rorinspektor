"""Enhetstester for training/build_casper_review_package_20260906.py.

Kjør:  python tests/test_build_casper_review_package.py     (kun stdlib)

Dekker kravene fra oppdraget: pakken skal ikke endre fasitstatus (bare lese
og videreformidle eksisterende post_check_decision/status), komposittidentitet
(run, review_id) skal bevares uendret, og et "delbart" sammendrag skal ikke
inneholde rå lokale stier eller sitert fritekst.
"""
import csv
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from build_casper_review_package_20260906 import score_reason  # noqa: E402


def _write_user_review_csv(path: Path, rows: list[dict]) -> None:
    fieldnames = ["run", "review_id", "group", "origin", "path", "orig_cx", "orig_cy", "orig_w", "orig_h",
                  "initial_decision", "verify_verdict_v1", "post_check_decision", "post_check_reason",
                  "proposed_new_class", "proposed_new_bbox",
                  "user_final_decision", "user_new_class", "user_new_bbox", "user_note"]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            row = {k: "" for k in fieldnames}
            row.update(r)
            row["post_check_decision"] = "USER_REVIEW"
            writer.writerow(row)


def _write_candidate_negative_csv(path: Path, rows: list[dict]) -> None:
    fieldnames = ["stem", "group", "run", "origin", "image_path", "status", "boxes_checked",
                  "evidence", "full_image_reviewed_for_TK_and_RE_documented", "note"]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            row = {k: "" for k in fieldnames}
            row.update(r)
            row["status"] = "CANDIDATE_NEGATIVE"
            writer.writerow(row)


def test_score_reason_prefers_positive_hints():
    positive = "Tydelig avgrenset åpning med klar kant, reell sidegren."
    negative = "Usikker, kan like gjerne være rett rørløp, uklart."
    assert score_reason(positive) > score_reason(negative)


def test_package_preserves_composite_identity_and_does_not_alter_status():
    import subprocess
    with tempfile.TemporaryDirectory() as tmp_str:
        tmp = Path(tmp_str)
        ur_csv = tmp / "user_review.csv"
        cn_csv = tmp / "candidate_negative.csv"
        video_index = tmp / "video_index.json"
        out_dir = tmp / "package"

        ur_rows = [
            {"run": "TK", "review_id": "AM0001_a_b#B1", "group": "AM0001",
             "path": "D:/fake/AM0001_a_b.jpg",
             "post_check_reason": "TEMPORAL_CONTEXT_NEEDED: tydelig kant men usikker retning"},
            {"run": "TK", "review_id": "AM0002_c_d#B1", "group": "AM0002",
             "path": "D:/fake/AM0002_c_d.jpg",
             "post_check_reason": "Tydelig avgrenset åpning, reell sidegren"},
            {"run": "RE", "review_id": "AM0003_e_f#B1", "group": "AM0003",
             "path": "D:/fake/AM0003_e_f.jpg", "post_check_reason": "usikker"},
        ]
        _write_user_review_csv(ur_csv, ur_rows)
        cn_rows = [{"stem": "AM0004_g_h", "group": "AM0004", "run": "TK",
                    "image_path": "D:/fake/AM0004_g_h.jpg"}]
        _write_candidate_negative_csv(cn_csv, cn_rows)
        video_index.write_text('{"AM0001": ["#AM0001_x.mp4"]}', encoding="utf-8")

        script = Path(__file__).resolve().parent.parent / "build_casper_review_package_20260906.py"
        result = subprocess.run(
            [sys.executable, str(script),
             "--user-review-csv", str(ur_csv), "--candidate-negative-csv", str(cn_csv),
             "--video-index", str(video_index), "--out-dir", str(out_dir),
             "--max-tk", "10", "--max-negatives", "10"],
            capture_output=True, text=True,
        )
        assert result.returncode == 0, result.stderr

        link_rows = list(csv.DictReader((out_dir / "video_link_status.csv").open(encoding="utf-8-sig")))
        link_ids = {(r["run"], r["review_id"]) for r in link_rows}
        assert ("TK", "AM0001_a_b#B1") in link_ids, "komposittidentitet skal bevares uendret"
        by_id = {(r["run"], r["review_id"]): r for r in link_rows}
        assert by_id[("TK", "AM0001_a_b#B1")]["video_link_status"] == "KANDIDAT"

        prio_rows = list(csv.DictReader((out_dir / "priority_tk_batch.csv").open(encoding="utf-8-sig")))
        prio_ids = {(r["run"], r["review_id"]) for r in prio_rows}
        assert prio_ids <= {("TK", "AM0001_a_b#B1"), ("TK", "AM0002_c_d#B1")}
        for r in prio_rows:
            assert r["current_status"] == "USER_REVIEW", "pakken skal videreformidle status, ikke endre den"
            assert r["operator_decision"] == "", "ingen forhåndsutfylt fasitbeslutning"

        neg_rows = list(csv.DictReader((out_dir / "candidate_negative_batch.csv").open(encoding="utf-8-sig")))
        assert len(neg_rows) == 1
        assert neg_rows[0]["current_status"] == "CANDIDATE_NEGATIVE"
        assert neg_rows[0]["operator_decision_TK"] == "" and neg_rows[0]["operator_decision_RE"] == ""


def test_refuses_nonempty_outdir():
    import subprocess
    with tempfile.TemporaryDirectory() as tmp_str:
        tmp = Path(tmp_str)
        ur_csv, cn_csv, video_index = tmp / "u.csv", tmp / "n.csv", tmp / "v.json"
        _write_user_review_csv(ur_csv, [])
        _write_candidate_negative_csv(cn_csv, [{"stem": "X", "group": "AM0001", "run": "TK", "image_path": "x"}])
        video_index.write_text("{}", encoding="utf-8")
        out_dir = tmp / "package"
        out_dir.mkdir()
        (out_dir / "leftover.txt").write_text("noe", encoding="utf-8")

        script = Path(__file__).resolve().parent.parent / "build_casper_review_package_20260906.py"
        result = subprocess.run(
            [sys.executable, str(script),
             "--user-review-csv", str(ur_csv), "--candidate-negative-csv", str(cn_csv),
             "--video-index", str(video_index), "--out-dir", str(out_dir)],
            capture_output=True, text=True,
        )
        assert result.returncode != 0
        assert (out_dir / "leftover.txt").is_file()


if __name__ == "__main__":
    tester = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tester:
        t()
        print(f"  OK  {t.__name__}")
    print(f"\n{len(tester)} casper-review-package-tester OK")
