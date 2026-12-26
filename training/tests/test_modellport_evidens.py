"""Tester for training/modellport_evidens.py med syntetiske kjøringer."""
import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import modellport_evidens as mp  # noqa: E402

GRUPPE = "G-HEMMELIG"
ORIGINAL_SHA = "ab" * 32
STAMME = ORIGINAL_SHA[:24]


def _skriv(path: Path, data) -> None:
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture
def runs(tmp_path):
    run = tmp_path / "runs" / "20260101T000000Z_test"
    for mappe in ("images/test", "labels/test", "run/weights"):
        (run / mappe).mkdir(parents=True)
    (run / "run/weights/best.pt").write_bytes(b"vekter")
    Image.new("RGB", (64, 48)).save(run / f"images/test/{STAMME}.jpg")
    (run / f"labels/test/{STAMME}.txt").write_text("0 0.3 0.3 0.2 0.2\n0 0.7 0.7 0.2 0.2\n1 0.5 0.5 0.4 0.4\n")
    with (run / "split_manifest.csv").open("w", newline="", encoding="utf-8") as handle:
        ut = csv.writer(handle)
        ut.writerow(["image", "sha256", "group", "split"])
        ut.writerow([f"images/test/{STAMME}.jpg", ORIGINAL_SHA, GRUPPE, "test"])
    _skriv(run / "training_metadata.json", {
        "best_weights_sha256": mp.sha256(run / "run/weights/best.pt").upper(),
        "dataset_version_id": "d1", "dataset_fingerprint": "SHA256:AB", "activation_status": "candidate_only"})
    _skriv(run / "threshold_selection.json", {"validationThreshold": 0.2, "split": "validation", "macroF1": 0.1})
    _skriv(run / "subtype_report.json", {"officialThreshold": 0.2, "classes": {
        "TK": {"matches": 1, "groundTruth": 2}, "RE": {"matches": 1, "groundTruth": 1}}})
    _skriv(run / "visual_miss_report.json", {"cases": [{
        "caseId": "TK-MISS-001", "evaluationKey": "TK", "inspectionGroup": GRUPPE, "imageId": f"images/test/{STAMME}.jpg",
        "groundTruthBox": [0.3, 0.3, 0.2, 0.2], "classification": "low_confidence",
        "nearestPrediction": {"confidence": 0.01, "iou": 0.6}}]})
    return tmp_path / "runs"


def _run(runs: Path) -> Path:
    return next(runs.iterdir())


def test_teller_treff_per_klasse_og_lar_ukjent_presisjon_vaere_ukjent(runs):
    data = mp.les_kjoring(_run(runs))
    tk = data["test"]["TK"]
    assert (tk["tp"], tk["fn"], tk["nevner"], tk["grupper"], tk["grupper_med_treff"]) == (1, 1, 2, 1, 1)
    assert tk["flest_bokser_i_ett_bilde"] == 2
    assert tk["fp"] is None and tk["presisjon"] is None and tk["f1"] is None


def test_endrede_vekter_avvises(runs):
    (_run(runs) / "run/weights/best.pt").write_bytes(b"andre")
    with pytest.raises(mp.EvidensFeil, match="SHA-256"):
        mp.les_kjoring(_run(runs))


def test_endret_testbilde_gir_nytt_fingeravtrykk(runs):
    for_ = mp.les_kjoring(_run(runs))["testsett_sha256"]
    Image.new("RGB", (64, 48), "red").save(_run(runs) / f"images/test/{STAMME}.jpg")
    assert mp.les_kjoring(_run(runs))["testsett_sha256"] != for_


def test_bilde_som_ikke_hoerer_til_originalen_avvises(runs):
    path = _run(runs) / "split_manifest.csv"
    path.write_text(path.read_text(encoding="utf-8").replace(ORIGINAL_SHA, "cd" * 32), encoding="utf-8")
    with pytest.raises(mp.EvidensFeil, match="originalen"):
        mp.les_kjoring(_run(runs))


@pytest.mark.parametrize("fil,endring,melding", [
    ("threshold_selection.json", {"validationThreshold": 0.3}, "terskel"),
    ("visual_miss_report.json", {"cases": []}, "rapporten sier noe annet"),
])
def test_motstridende_rapporter_avvises(runs, fil, endring, melding):
    path = _run(runs) / fil
    _skriv(path, {**json.loads(path.read_text()), **endring})
    with pytest.raises(mp.EvidensFeil, match=melding):
        mp.les_kjoring(_run(runs))


def test_modellporten_er_blokkert_selv_med_ett_treff_i_hver_klasse(runs):
    svar = mp.vurder(mp.les_kjoring(_run(runs)), True, True, True)
    assert svar["krav"]["treff_i_hver_klasse"] == "bestatt"
    assert svar["krav"]["tk_testgrunnlag"] == "blokkert"
    assert svar["samlet"] == "blokkert"


def test_samlet_blir_ukjent_uten_presisjon_og_bestatt_naar_alt_er_kjent(runs):
    data = mp.les_kjoring(_run(runs))
    data["test"]["TK"].update(nevner=30, grupper=10)
    assert mp.vurder(data, True, True, True)["samlet"] == "ukjent"
    data["test"]["TK"]["presisjon"] = data["test"]["RE"]["presisjon"] = 0.9
    assert mp.vurder(data, True, True, True)["samlet"] == "bestatt"
    assert mp.vurder(data, False, True, True)["samlet"] == "blokkert"


def test_json_er_pseudonymisert_og_html_har_misser(runs, tmp_path):
    ut, side = tmp_path / "ut.json", tmp_path / "lokal" / "miss.html"
    assert mp.main(["--runs", str(runs), "--json", str(ut), "--html", str(side)]) == 0
    tekst = ut.read_text(encoding="utf-8")
    assert GRUPPE not in tekst and STAMME not in tekst and str(tmp_path) not in tekst
    assert "TK-MISS-001" in side.read_text(encoding="utf-8")


def test_html_med_kundebilder_nektes_paa_sporbar_sti(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("lokal/\n")
    with pytest.raises(mp.EvidensFeil, match="ignorerer"):
        mp.trygg_lokal_sti(tmp_path / "miss.html", tmp_path)
    assert mp.trygg_lokal_sti(tmp_path / "lokal" / "miss.html", tmp_path)


def test_wilson():
    lav, hoy = mp.wilson(0, 11)
    assert lav == 0 and hoy == pytest.approx(0.2588, abs=1e-3)
    assert mp.wilson(0, 0) is None


def _legg_til_rader(run: Path, *rader) -> None:
    with (run / "split_manifest.csv").open("a", newline="", encoding="utf-8") as handle:
        csv.writer(handle).writerows(rader)


def _som_appserver(run: Path) -> None:
    """Samme felter som server/main.py::_run_training skriver (schema_version 2)."""
    _skriv(run / "training_metadata.json", {
        "schema_version": 2, "status": "candidate_ready", "activation_status": "candidate_only",
        "dataset": {"version_id": "d1", "fingerprint": "SHA256:AB"},
        "candidate_weights_sha256": mp.sha256(run / "run/weights/best.pt").upper()})


def test_metadata_fra_appserveren_gir_samme_evidens(runs):
    run = _run(runs)
    flat = mp.les_kjoring(run)
    _som_appserver(run)
    assert mp.les_kjoring(run) == flat
    assert flat["datasett_id"] == "d1" and flat["datasett_fingeravtrykk"] == "ab"


def test_endrede_vekter_avvises_ogsaa_for_appserveren(runs):
    _som_appserver(_run(runs))
    (_run(runs) / "run/weights/best.pt").write_bytes(b"andre")
    with pytest.raises(mp.EvidensFeil, match="annen SHA-256"):
        mp.les_kjoring(_run(runs))


@pytest.mark.parametrize("endring,melding", [
    ({"candidate_weights_sha256": "cd" * 32}, "motstridende"),
    ({"dataset": {"version_id": "d2"}}, "motstridende"),
    ({"best_weights_sha256": None}, "mangler SHA-256"),
])
def test_motstridende_eller_manglende_metadata_avvises(runs, endring, melding):
    path = _run(runs) / "training_metadata.json"
    _skriv(path, {**json.loads(path.read_text()), **endring})
    with pytest.raises(mp.EvidensFeil, match=melding):
        mp.les_kjoring(_run(runs))


def test_samme_bilde_under_ulike_grupper_i_train_og_test_er_lekkasje(runs):
    # Ulik skrivemåte av samme SHA-256 skal også gjenkjennes.
    _legg_til_rader(_run(runs), ["images/train/a.jpg", ORIGINAL_SHA.upper(), "G-ANNEN", "train"])
    data = mp.les_kjoring(_run(runs))
    assert data["splittkontroll"] == {
        "rader": 2, "grupper_per_split": {"train": 1, "val": 0, "test": 1}, "dupliserte_bilder": 1,
        "overflodige_rader": 1, "bilder_i_flere_grupper": 1, "grupper_i_flere_splitter": 0,
        "bilder_i_flere_splitter": 1}
    assert mp.vurder(data, True, True, True)["krav"]["ingen_lekkasje_mellom_splitter"] == "blokkert"


def test_gruppe_i_flere_splitter_er_lekkasje(runs):
    _legg_til_rader(_run(runs), ["images/val/b.jpg", "cd" * 32, GRUPPE, "val"])
    data = mp.les_kjoring(_run(runs))
    assert data["splittkontroll"]["grupper_i_flere_splitter"] == 1
    assert data["splittkontroll"]["bilder_i_flere_splitter"] == 0
    assert mp.vurder(data, True, True, True)["krav"]["ingen_lekkasje_mellom_splitter"] == "blokkert"


def test_duplikat_i_samme_splitt_telles_uten_aa_vaere_lekkasje(runs):
    rad = ["cd" * 32, "G-ANNEN", "train"]
    _legg_til_rader(_run(runs), ["images/train/a.jpg", *rad], ["images/train/b.jpg", *rad])
    data = mp.les_kjoring(_run(runs))
    assert data["splittkontroll"]["dupliserte_bilder"] == 1
    assert mp.vurder(data, True, True, True)["krav"]["ingen_lekkasje_mellom_splitter"] == "bestatt"


def test_rad_uten_sha_avvises(runs):
    _legg_til_rader(_run(runs), ["images/train/a.jpg", "", "G-ANNEN", "train"])
    with pytest.raises(mp.EvidensFeil, match="uten SHA-256"):
        mp.les_kjoring(_run(runs))
