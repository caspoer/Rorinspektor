"""Enhetstester for training/build_reviewed_candidate_v2.py.

Kjør:  python tests/test_build_reviewed_candidate_v2.py     (kun stdlib)

Bakgrunn — feilene disse testene låser fast (v1 hadde alle disse):
  1. REFUTE fra kontraverifisering ble stille til NO_FINDING i stedet for
     USER_REVIEW/VERIFY_DISAGREEMENT - en infrastruktur-/uenighetsfeil ble
     kodet om til "bekreftet ingen funn".
  2. Et bilde der alle kandidatbokser ble NO_FINDING ble telt som
     confirmedNegative uten at noen faktisk sjekket HELE bildet for både
     TK og RE.
  3. review_id ble brukt som eneste identitet - samme review_id finnes i
     BÅDE TK- og RE-kjøringen (to ulike bokser på ulike bilder) og må ikke
     kollapses til én rad.
  4. Et grensetilfelle-bilde (boks nøyaktig på kanten) falt på geometri-
     porten kun fordi mellomlagrings-CSV-en rundet til 6 desimaler.
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from build_reviewed_candidate_v2 import (  # noqa: E402
    build_entries, classify_stems, iou, stem_of,
)


def _orig_row(review_id, group="AM0001", origin="Ny mappe", cx=0.5, cy=0.5, w=0.2, h=0.2):
    return {"review_id": review_id, "inspection_group": group, "origin": origin,
            "source_path": f"D:/fake/{stem_of(review_id)}.jpg", "cx": cx, "cy": cy, "w": w, "h": h}


def _composite_row(run, review_id, decision, final_decision, verify_verdict=None,
                    reason="", new_class=None, new_bbox=None):
    return {"_run": run, "review_id": review_id, "decision": decision,
            "final_decision": final_decision, "verify_verdict": verify_verdict,
            "reason": reason, "new_class": new_class, "new_bbox": new_bbox}


def test_stem_of_handles_both_suffix_styles():
    assert stem_of("AM0113_abc_def#B1") == "AM0113_abc_def"
    assert stem_of("ZAP-0019#M1") == "ZAP-0019"


def test_composite_identity_same_review_id_both_runs_not_collapsed():
    """Same review_id string in TK and RE must produce two distinct entries."""
    rows = [
        _composite_row("TK", "SHARED-001", "KEEP", "KEEP", "CONFIRM"),
        _composite_row("RE", "SHARED-001", "KEEP", "KEEP", "CONFIRM"),
    ]
    boxes = {
        "TK": {"SHARED-001": _orig_row("SHARED-001", origin="Ny mappe")},
        "RE": {"SHARED-001": _orig_row("SHARED-001", origin="Ny mappe")},
    }
    entries = build_entries(rows, reverify_map={}, boxes_by_run=boxes)
    assert len(entries) == 2, "samme review_id i TK og RE skal gi to rader, ikke dedupliseres til én"
    runs = {e["run"] for e in entries}
    assert runs == {"TK", "RE"}


def test_refute_becomes_user_review_not_no_finding():
    """A verify REFUTE on a positive claim must become USER_REVIEW /
    VERIFY_DISAGREEMENT, never silently NO_FINDING (the v1 bug)."""
    rows = [_composite_row("RE", "AM9999_aaa_bbb#B1", "KEEP", "NO_FINDING",
                            verify_verdict="REFUTE", reason="tvilsom")]
    boxes = {"RE": {"AM9999_aaa_bbb#B1": _orig_row("AM9999_aaa_bbb#B1", origin="Ny mappe")}}
    entries = build_entries(rows, reverify_map={}, boxes_by_run=boxes)
    assert entries[0]["post_check_decision"] == "USER_REVIEW"
    assert "VERIFY_DISAGREEMENT" in entries[0]["post_check_reason"]
    assert entries[0]["bbox"] is None, "en USER_REVIEW-rad skal ikke bære en boks inn i kandidaten"


def test_confirm_without_reverify_keeps_decision():
    """A CONFIRM outside the reverify target set (RE batch 13-18 real
    verification) is trusted as-is - this is the ONE case allowed to stay
    KEEP without going through the fresh reverification pass."""
    rows = [_composite_row("RE", "AM8888_ccc_ddd#B1", "KEEP", "KEEP", verify_verdict="CONFIRM")]
    boxes = {"RE": {"AM8888_ccc_ddd#B1": _orig_row("AM8888_ccc_ddd#B1", origin="Ny mappe")}}
    entries = build_entries(rows, reverify_map={}, boxes_by_run=boxes)
    assert entries[0]["post_check_decision"] == "KEEP"
    assert entries[0]["bbox"] is not None


def test_reverify_result_overrides_original_run():
    """A genuine reverification result takes precedence over the original
    run's own (unreliable, 100%-CONFIRM) verify step."""
    rows = [_composite_row("TK", "AM0001_x_y#B1", "KEEP", "KEEP", verify_verdict="CONFIRM")]
    boxes = {"TK": {"AM0001_x_y#B1": _orig_row("AM0001_x_y#B1", origin="Ny mappe")}}
    reverify_map = {("TK", "AM0001_x_y#B1"): {
        "verdict": "ADJUST", "reason": "boksen var for stor",
        "new_bbox": {"cx": 0.4, "cy": 0.4, "w": 0.1, "h": 0.1},
    }}
    entries = build_entries(rows, reverify_map=reverify_map, boxes_by_run=boxes)
    e = entries[0]
    assert e["reverified"] is True
    assert e["post_check_decision"] == "ADJUST"
    assert e["bbox"] == {"cx": 0.4, "cy": 0.4, "w": 0.1, "h": 0.1}


def test_reverify_user_review_never_carries_a_box():
    rows = [_composite_row("TK", "AM0002_x_y#B1", "KEEP", "KEEP", verify_verdict="CONFIRM")]
    boxes = {"TK": {"AM0002_x_y#B1": _orig_row("AM0002_x_y#B1", origin="Ny mappe")}}
    reverify_map = {("TK", "AM0002_x_y#B1"): {
        "verdict": "USER_REVIEW", "reason": "kan ikke avgjøre",
        "needs_temporal_context": True,
    }}
    entries = build_entries(rows, reverify_map=reverify_map, boxes_by_run=boxes)
    e = entries[0]
    assert e["post_check_decision"] == "USER_REVIEW"
    assert e["bbox"] is None
    assert "TEMPORAL_CONTEXT_NEEDED" in e["post_check_reason"]


def test_zap_0099_missing_source_is_user_review_not_negative():
    rows = [_composite_row("RE", "ZAP-0099#M1", "USER_REVIEW", "USER_REVIEW",
                            reason="MISSING_SOURCE: kildebildet finnes ikke")]
    boxes = {"RE": {"ZAP-0099#M1": _orig_row("ZAP-0099#M1", group="AM1804",
                                              origin="zapit_tk_re_import_manifest_20260821.json")}}
    entries = build_entries(rows, reverify_map={}, boxes_by_run=boxes)
    e = entries[0]
    assert e["post_check_decision"] == "USER_REVIEW"
    assert "MISSING_SOURCE" in e["post_check_reason"]
    classified = classify_stems(entries)
    assert "ZAP-0099" in classified["user_review_stems"]
    assert "ZAP-0099" not in classified["candidate_negative_stems"]


def test_no_finding_only_stem_becomes_candidate_negative_not_confirmed():
    """A stem where every box ended NO_FINDING is a CANDIDATE_NEGATIVE,
    never CONFIRMED_NEGATIVE - no whole-image check exists to justify more."""
    rows = [_composite_row("TK", "AM0003_x_y#B1", "NO_FINDING", "NO_FINDING")]
    boxes = {"TK": {"AM0003_x_y#B1": _orig_row("AM0003_x_y#B1", origin="Ny mappe")}}
    entries = build_entries(rows, reverify_map={}, boxes_by_run=boxes)
    classified = classify_stems(entries)
    assert "AM0003_x_y" in classified["candidate_negative_stems"]
    assert classified["positives_by_stem"] == {}


def test_mixed_no_finding_and_user_review_stem_is_not_candidate_negative():
    """A stem with a mix of NO_FINDING and USER_REVIEW boxes must not be
    quietly treated as a clean negative."""
    rows = [
        _composite_row("TK", "AM0004_x_y#B1", "NO_FINDING", "NO_FINDING"),
        _composite_row("TK", "AM0004_x_y#B2", "USER_REVIEW", "USER_REVIEW"),
    ]
    boxes = {"TK": {
        "AM0004_x_y#B1": _orig_row("AM0004_x_y#B1", origin="Ny mappe"),
        "AM0004_x_y#B2": _orig_row("AM0004_x_y#B2", origin="Ny mappe"),
    }}
    entries = build_entries(rows, reverify_map={}, boxes_by_run=boxes)
    classified = classify_stems(entries)
    assert "AM0004_x_y" not in classified["candidate_negative_stems"]
    assert "AM0004_x_y" in classified["user_review_stems"]


def test_iou_overlapping_and_disjoint_boxes():
    a = {"cx": 0.5, "cy": 0.5, "w": 0.4, "h": 0.4}
    b = {"cx": 0.5, "cy": 0.5, "w": 0.4, "h": 0.4}
    assert abs(iou(a, b) - 1.0) < 1e-9
    c = {"cx": 0.9, "cy": 0.9, "w": 0.1, "h": 0.1}
    assert iou(a, c) == 0.0


def test_full_precision_geometry_boundary_case():
    """A box sitting exactly on the image edge in full source precision must
    not be rejected just because a 6-decimal intermediate CSV rounded it a
    hair past the boundary. Full-precision retrieval falls back to the
    intermediate value only when the source can't be resolved; here it must
    successfully read the source label file at 8-decimal precision."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "_sim", Path(__file__).resolve().parent.parent / "simulate_freeze_gate.py")
    sim = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sim)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "labels").mkdir()
        (root / "images").mkdir()
        # cx - w/2 == 0 exactly at full precision; a naive 6-decimal round
        # trip of a value like 0.0000005 would push this negative.
        (root / "labels" / "EDGE_aaa_bbb.txt").write_text(
            "3 0.10000000 0.50000000 0.20000000 0.30000000\n", encoding="utf-8")
        (root / "images" / "EDGE_aaa_bbb.jpg").write_bytes(b"fake")

        import full_precision_bbox
        original_roots = dict(full_precision_bbox.YOLO_SOURCE_ROOTS)
        full_precision_bbox.YOLO_SOURCE_ROOTS["TESTROOT"] = root
        try:
            bbox = full_precision_bbox.get_full_precision_bbox(
                "EDGE_aaa_bbb#B1", "TESTROOT", "TK", Path("."))
        finally:
            full_precision_bbox.YOLO_SOURCE_ROOTS.clear()
            full_precision_bbox.YOLO_SOURCE_ROOTS.update(original_roots)

        assert bbox == {"cx": 0.1, "cy": 0.5, "w": 0.2, "h": 0.3}
        assert sim.box_passes_gate(**bbox), "grensetilfellet skal bestå på fullpresisjon"


if __name__ == "__main__":
    tester = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tester:
        t()
        print(f"  OK  {t.__name__}")
    print(f"\n{len(tester)} build_reviewed_candidate_v2-tester OK")
