"""End-to-end integration tests for build_reviewed_candidate_v2.py's CLI:
atomic build, non-empty-output-dir protection, and stale-label protection.

Kjør:  python tests/test_build_reviewed_candidate_v2_integration.py
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

TRAINING_DIR = Path(__file__).resolve().parent.parent
SCRIPT = TRAINING_DIR / "build_reviewed_candidate_v2.py"
PYTHON = sys.executable or "python"


def _write_fixture(tmp: Path):
    """A minimal, self-contained fixture: one real positive, one NO_FINDING."""
    src_root = tmp / "Ny mappe"
    (src_root / "labels").mkdir(parents=True)
    (src_root / "images").mkdir(parents=True)
    (src_root / "labels" / "AM0001_a_b.txt").write_text("3 0.50000000 0.50000000 0.20000000 0.20000000\n",
                                                          encoding="utf-8")
    (src_root / "images" / "AM0001_a_b.jpg").write_bytes(b"fake-image-1")
    (src_root / "labels" / "AM0002_c_d.txt").write_text("3 0.30000000 0.30000000 0.10000000 0.10000000\n",
                                                          encoding="utf-8")
    (src_root / "images" / "AM0002_c_d.jpg").write_bytes(b"fake-image-2")

    tk_boxes_csv = tmp / "tk_boxes.csv"
    tk_boxes_csv.write_text(
        "review_id,inspection_group,source_path,origin,cx,cy,w,h,area\n"
        f"AM0001_a_b#B1,AM0001,{src_root / 'images' / 'AM0001_a_b.jpg'},Ny mappe,0.5,0.5,0.2,0.2,0.04\n"
        f"AM0002_c_d#B1,AM0002,{src_root / 'images' / 'AM0002_c_d.jpg'},Ny mappe,0.3,0.3,0.1,0.1,0.01\n",
        encoding="utf-8",
    )
    re_boxes_csv = tmp / "re_boxes.csv"
    re_boxes_csv.write_text("review_id,inspection_group,source_path,origin,cx,cy,w,h,area\n", encoding="utf-8")

    composite_rows = tmp / "composite_rows.json"
    composite_rows.write_text(json.dumps([
        {"_run": "TK", "review_id": "AM0001_a_b#B1", "decision": "KEEP", "final_decision": "KEEP",
         "verify_verdict": "CONFIRM", "reason": "ekte funn", "new_class": None, "new_bbox": None},
        {"_run": "TK", "review_id": "AM0002_c_d#B1", "decision": "NO_FINDING", "final_decision": "NO_FINDING",
         "verify_verdict": None, "reason": "ingen funn", "new_class": None, "new_bbox": None},
    ], ensure_ascii=False), encoding="utf-8")

    reverify_dir = tmp / "reverify"
    reverify_dir.mkdir()
    (reverify_dir / "batch_00.json").write_text(json.dumps({
        "rows": [{"run": "TK", "review_id": "AM0001_a_b#B1", "verdict": "KEEP",
                  "class_correct": True, "geometry_correct": True, "new_bbox": None,
                  "needs_temporal_context": False, "reason": "bekreftet ved reverifisering"}]
    }, ensure_ascii=False), encoding="utf-8")

    return {"composite_rows": composite_rows, "reverify_dir": reverify_dir,
            "tk_boxes_csv": tk_boxes_csv, "re_boxes_csv": re_boxes_csv}


def _run(fixture: dict, out_dir: Path, overwrite: bool = False) -> subprocess.CompletedProcess:
    cmd = [PYTHON, str(SCRIPT),
           "--composite-rows", str(fixture["composite_rows"]),
           "--reverify-dir", str(fixture["reverify_dir"]),
           "--tk-boxes-csv", str(fixture["tk_boxes_csv"]),
           "--re-boxes-csv", str(fixture["re_boxes_csv"]),
           "--out-dir", str(out_dir),
           "--seed-sweep", "0:5"]
    if overwrite:
        cmd.append("--overwrite")
    return subprocess.run(cmd, capture_output=True, text=True, cwd=str(TRAINING_DIR.parent))


def test_refuses_nonempty_outdir_without_overwrite():
    with tempfile.TemporaryDirectory() as tmp_str:
        tmp = Path(tmp_str)
        fixture = _write_fixture(tmp)
        out_dir = tmp / "candidate"
        out_dir.mkdir()
        (out_dir / "leftover.txt").write_text("noe fra en tidligere kjøring", encoding="utf-8")

        result = _run(fixture, out_dir, overwrite=False)
        assert result.returncode != 0, "skal feile på ikke-tom out-dir uten --overwrite"
        assert (out_dir / "leftover.txt").is_file(), "skal IKKE ha rørt den eksisterende mappen"


def test_atomic_build_and_stem_equality():
    with tempfile.TemporaryDirectory() as tmp_str:
        tmp = Path(tmp_str)
        fixture = _write_fixture(tmp)
        out_dir = tmp / "candidate"

        result = _run(fixture, out_dir, overwrite=False)
        assert result.returncode == 0, f"skal lykkes på tom/manglende out-dir: {result.stderr}"

        manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
        manifest_stems = {r["stem"] for r in manifest}
        label_stems = {p.stem for p in (out_dir / "labels").glob("*.txt")}
        assert manifest_stems == label_stems, "manifest- og label-stems skal være eksakt like"

        positive = next(r for r in manifest if r["stem"] == "AM0001_a_b")
        assert positive["status"] == "TRAINING_POSITIVE"
        negative = next(r for r in manifest if r["stem"] == "AM0002_c_d")
        assert negative["status"] == "CANDIDATE_NEGATIVE", "NO_FINDING uten helbildebekreftelse skal IKKE bli CONFIRMED_NEGATIVE"

        freeze_result = json.loads((out_dir / "freeze_gate_result.json").read_text(encoding="utf-8"))
        assert freeze_result["confirmed_negatives_in_gate"] == 0, \
            "CANDIDATE_NEGATIVE skal aldri telle i confirmedNegatives"
        assert freeze_result["manifest_label_stems_match"] is True


def test_stale_label_does_not_survive_overwrite():
    """A label file from a previous, different build must not leak into the
    new one - the rebuild must fully replace labels/, not merge into it."""
    with tempfile.TemporaryDirectory() as tmp_str:
        tmp = Path(tmp_str)
        fixture = _write_fixture(tmp)
        out_dir = tmp / "candidate"

        _run(fixture, out_dir, overwrite=False)
        stale_path = out_dir / "labels" / "STALE_STEM_NOT_IN_NEW_MANIFEST.txt"
        stale_path.write_text("0 0.5 0.5 0.1 0.1\n", encoding="utf-8")
        assert stale_path.is_file()

        result = _run(fixture, out_dir, overwrite=True)
        assert result.returncode == 0, result.stderr
        assert not stale_path.is_file(), "en stale labelfil fra forrige bygg skal ikke overleve --overwrite"

        manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
        manifest_stems = {r["stem"] for r in manifest}
        label_stems = {p.stem for p in (out_dir / "labels").glob("*.txt")}
        assert manifest_stems == label_stems


if __name__ == "__main__":
    tester = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tester:
        t()
        print(f"  OK  {t.__name__}")
    print(f"\n{len(tester)} integrasjonstester OK")
