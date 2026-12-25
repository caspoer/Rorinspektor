"""Tester for build_report_tk_candidates.py.

Kjør fra repo-roten:  python -m pytest training/tests/test_build_report_tk_candidates.py -q
Krever cv2 og numpy. Alle bilder og funn er syntetiske.
"""
import csv
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training"))
sys.path.insert(0, str(ROOT / "scripts"))

from build_report_tk_candidates import (  # noqa: E402
    CandidateBuildError, is_tk_code, main, report_class,
)
from build_report_tk_candidates import build as _build  # noqa: E402

# Falsk OCR: filnavn -> meterstand i overlegget. Fylles av fixturene slik at
# hvert bilde «viser» posisjonen til funnet det hører til, med mindre en test
# overstyrer det. Den ekte leseren (overlegg.les_overlegg) krever tesseract.
FAKE_OCR: dict[str, float | None] = {}


def fake_ocr(path):
    return FAKE_OCR.get(Path(path).name)


def build(*args, **kwargs):
    kwargs.setdefault("ocr_reader", fake_ocr)
    return _build(*args, **kwargs)


@pytest.fixture(autouse=True)
def _reset_fake_ocr():
    FAKE_OCR.clear()
    yield
    FAKE_OCR.clear()
from build_review_queue_manifest import build_manifest  # noqa: E402

ADDRESS_A = "Demoøyveien 12, Prøveby"
ADDRESS_B = "Eksempels gate 3"


def _pattern(seed, w=320, h=240):
    rng = np.random.default_rng(seed)
    base = rng.integers(0, 255, size=(h // 8, w // 8, 3), dtype=np.uint8)
    return cv2.resize(base, (w, h), interpolation=cv2.INTER_NEAREST)


def _write(path, image):
    path.parent.mkdir(parents=True, exist_ok=True)
    ok, buf = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    assert ok
    path.write_bytes(buf.tobytes())


def _finding(address, kode, pos, frame=None, score=None, photo=True, idx=0):
    return {
        "address": address, "page": 3, "posisjon_m": pos, "kode": kode,
        "observasjon": "Tilkopling, Type: Prefabrikert grenrør, Kl 2-3" if kode.startswith("TK") else "Deformasjon",
        "gradering": None, "klokke_fra": 2, "klokke_til": 3,
        "image": f"images/rapport/{idx:04d}.jpg" if photo else None,
        "video_frame": frame, "match_score": score,
        "video_frame_time_s": 12.5 if frame else None, "video_frame_est_time_s": 11.0 if frame else None,
    }


@pytest.fixture
def parsed(tmp_path):
    parsed = tmp_path / "parsed"
    findings = []
    specs = [
        # (adresse, kode, posisjon, seed, score)
        (ADDRESS_A, "TK-PG", 6.3, 1, 0.81),
        (ADDRESS_A, "TK", 9.1, 2, 0.74),
        (ADDRESS_A + " (2)", "TK2-AB", 14.0, 3, 0.66),   # samme adresse, duplikatnedlasting
        (ADDRESS_B, "TK-PG", 2.0, 4, 0.92),
        (ADDRESS_B, "DF", 4.0, 5, 0.90),                  # ikke TK
        (ADDRESS_B, "TKA", 5.0, 6, 0.90),                 # ikke en TK-kode
        (ADDRESS_B, "TK-PG", 7.0, 7, 0.20),               # lav score (filtreres bare med --min-score)
    ]
    for idx, (addr, kode, pos, seed, score) in enumerate(specs):
        frame_rel = f"video_frames/f{idx}.jpg"
        _write(parsed / frame_rel, _pattern(seed))
        _write(parsed / f"images/rapport/{idx:04d}.jpg", cv2.resize(_pattern(seed), (160, 120)))
        findings.append(_finding(addr, kode, pos, frame_rel, score, idx=idx))
        FAKE_OCR[f"f{idx}.jpg"] = pos
        FAKE_OCR[f"{idx:04d}.jpg"] = pos
    findings.append(_finding(ADDRESS_B, "TK-PG", 8.0, frame=None, idx=99))           # ingen videoframe
    _write(parsed / "video_frames/lin.jpg", _pattern(42))
    findings.append(_finding(ADDRESS_B, "TK-PG", 9.0, "video_frames/lin.jpg", None, photo=False, idx=98))
    FAKE_OCR["lin.jpg"] = 9.0
    (parsed / "findings_with_video.json").write_text(json.dumps(findings, ensure_ascii=False), encoding="utf-8")
    return parsed


def _rows(out):
    with (out / "report_tk_review_queue.csv").open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def test_tk_kodefilter():
    assert is_tk_code("TK") and is_tk_code("TK-PG") and is_tk_code("tk2-ab")
    assert not is_tk_code("TKA") and not is_tk_code("DF") and not is_tk_code("ME-PLA-BET") and not is_tk_code("")


def test_bare_forankrede_tk_funn_kommer_med(parsed, tmp_path):
    out = tmp_path / "out"
    summary = build(parsed, out, tmp_path / "map.local.json", [], None, 6)
    rows = _rows(out)
    assert [r["report_code"] for r in rows] == ["TK-PG", "TK", "TK2-AB", "TK-PG", "TK-PG"]
    c = summary["counts"]
    assert c["tk_funn"] == 7
    assert c["hoppet_over_ingen_videoframe"] == 1
    assert c["hoppet_over_uten_fotoforankring"] == 1
    assert c["i_koen"] == 5
    for r in rows:
        assert r["final_decision"] == "TKx1" and r["final_boxes_yolo"] == "" and r["box_action"] == ""
        assert "NEGATIVE" not in r["allowed_final_decisions"]
        assert (out / "images" / r["source_image"]).is_file()
        assert (out / r["reference_photo"]).is_file()
    assert summary["contact_sheets"] == 1 and (out / "contact_sheets/sheet_001.jpg").is_file()


def test_min_score_filtrerer(parsed, tmp_path):
    summary = build(parsed, tmp_path / "out", tmp_path / "map.local.json", [], 0.5, 6)
    assert summary["counts"]["hoppet_over_under_min_score"] == 1
    assert summary["counts"]["i_koen"] == 4


def test_ingen_adresse_lekker_og_grupper_er_stabile(parsed, tmp_path):
    mapping = tmp_path / "map.local.json"
    out1 = tmp_path / "out1"
    build(parsed, out1, mapping, [], None, 6)
    rows = _rows(out1)
    groups = [r["inspection_group"] for r in rows]
    assert groups == ["RPT-0001"] * 3 + ["RPT-0002"] * 2  # A og "A (2)" er samme rør
    assert len(set(groups)) == 2
    for path in out1.rglob("*"):
        assert "De" not in path.name and "Eksempels" not in path.name
        if path.suffix in {".csv", ".json", ".md"}:
            text = path.read_text(encoding="utf-8-sig")
            assert "Demoøyveien" not in text and "Eksempels" not in text and "demoyveien" not in text
    out2 = tmp_path / "out2"
    build(parsed, out2, mapping, [], None, 6)
    assert [r["inspection_group"] for r in _rows(out2)] == groups
    assert "warning" in json.loads(mapping.read_text(encoding="utf-8"))


def test_duplikater_mot_kjente_bilder(parsed, tmp_path):
    known = tmp_path / "known"
    known.mkdir()
    (known / "eksakt.jpg").write_bytes((parsed / "video_frames/f0.jpg").read_bytes())
    near = _pattern(2).copy()
    near[:4, :4] = 0  # nesten identisk med f1
    _write(known / "naer.jpg", near)
    summary = build(parsed, tmp_path / "out", tmp_path / "map.local.json", [known], None, 6)
    assert summary["counts"]["hoppet_over_eksakt_duplikat_kjent"] == 1
    rows = _rows(tmp_path / "out")
    flagged = [r for r in rows if r["near_duplicate_of"]]
    assert [r["report_position_m"] for r in flagged] == ["9.10"]
    assert flagged[0]["near_duplicate_of"] == "known/naer.jpg"


def test_eksakt_duplikat_i_koen_hoppes_over(parsed, tmp_path):
    findings = json.loads((parsed / "findings_with_video.json").read_text(encoding="utf-8"))
    findings.append(dict(findings[0], posisjon_m=6.4))
    (parsed / "findings_with_video.json").write_text(json.dumps(findings), encoding="utf-8")
    summary = build(parsed, tmp_path / "out", tmp_path / "map.local.json", [], None, 6)
    assert summary["counts"]["hoppet_over_eksakt_duplikat_i_koen"] == 1


def test_sikkerhetssperrer(parsed, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "noe.txt").write_text("x")
    with pytest.raises(CandidateBuildError, match="ikke-tom"):
        build(parsed, out, tmp_path / "map.local.json", [], None, 6)
    with pytest.raises(CandidateBuildError, match=".local.json"):
        build(parsed, tmp_path / "ny", tmp_path / "map.json", [], None, 6)
    with pytest.raises(CandidateBuildError, match="målmappen"):
        build(parsed, tmp_path / "ny2", tmp_path / "ny2" / "map.local.json", [], None, 6)
    with pytest.raises(CandidateBuildError, match="match_videos"):
        build(tmp_path / "finnes_ikke", tmp_path / "ny3", tmp_path / "map.local.json", [], None, 6)
    assert main(["--parsed-dir", str(parsed), "--out", str(out), "--pseudonym-map", str(tmp_path / "m.local.json")]) == 2


def test_koen_godtas_av_manifestbyggeren(parsed, tmp_path):
    out = tmp_path / "out"
    build(parsed, out, tmp_path / "map.local.json", [], None, 6)
    manifest = build_manifest(out / "report_tk_review_queue.csv", out / "images", "report_tk_test")
    assert len(manifest["items"]) == 5
    for item in manifest["items"]:
        assert item["decision"] == "PENDING"
        assert item["suggestedDecision"] == "TKx1"
        assert item["annotations"] == []
        assert item["allowedDecisions"] == ["TKx1", "TKx2", "REx1", "EXCLUDE"]


def _skipped(out):
    with (out / "skipped_tk_findings.csv").open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def test_avstemming_alle_tk_funn_er_gjort_rede_for(parsed, tmp_path):
    findings = json.loads((parsed / "findings_with_video.json").read_text(encoding="utf-8"))
    # Forkastet av match_videos.py: ingen videoframe, men match_score er satt.
    findings.append(_finding(ADDRESS_A, "TK-PG", 20.0, frame=None, score=0.31, idx=0))
    (parsed / "findings_with_video.json").write_text(json.dumps(findings), encoding="utf-8")
    out = tmp_path / "out"
    summary = build(parsed, out, tmp_path / "map.local.json", [], 0.5, 6)
    rec = summary["reconciliation"]
    assert rec["candidate_findings"] == 8 and rec["in_queue"] == 4 and rec["skipped"] == 4 and rec["ok"]
    assert rec["per_class"]["TK"] == {"findings": 8, "in_queue": 4, "skipped": 4, "manual_ocr_check": 0}
    assert rec["per_class"]["RE"] == {"findings": 0, "in_queue": 0, "skipped": 0, "manual_ocr_check": 0}
    reasons = sorted(r["reason"] for r in _skipped(out))
    assert reasons == [
        "hoppet_over_ingen_videoframe",
        "hoppet_over_lav_score_i_match_videos",
        "hoppet_over_under_min_score",
        "hoppet_over_uten_fotoforankring",
    ]
    for row in _skipped(out):
        assert row["inspection_group"].startswith("RPT-")
    text = (out / "skipped_tk_findings.csv").read_text(encoding="utf-8-sig")
    assert "Demoøyveien" not in text and "Eksempels" not in text
    codes = summary["report_code_counts"]
    assert codes["TK-PG"] == 6 and codes["DF"] == 1 and codes["TKA"] == 1
    assert sum(codes.values()) == len(findings)


def _add_re(parsed):
    findings = json.loads((parsed / "findings_with_video.json").read_text(encoding="utf-8"))
    _write(parsed / "video_frames/re1.jpg", _pattern(77))
    _write(parsed / "images/rapport/0077.jpg", cv2.resize(_pattern(77), (160, 120)))
    re_finding = _finding(ADDRESS_B, "RE", 11.0, "video_frames/re1.jpg", 0.88, idx=77)
    re_finding["observasjon"] = "Retningsendring, Kl 2"
    FAKE_OCR["re1.jpg"] = 11.0
    FAKE_OCR["0077.jpg"] = 11.0
    findings.append(re_finding)
    findings.append(_finding(ADDRESS_A, "RE", 3.0, frame=None, idx=0))
    findings.append(_finding(ADDRESS_A, "RØ", 4.0, "video_frames/re1.jpg", 0.9, idx=0))  # ikke RE
    (parsed / "findings_with_video.json").write_text(json.dumps(findings), encoding="utf-8")


def test_re_klassekode():
    assert report_class("RE") == "RE" and report_class("RE-90") == "RE"
    assert report_class("RØ") is None and report_class("REX") is None and report_class("TK-PG") == "TK"


def test_re_kandidater_faar_rex1_forslag(parsed, tmp_path):
    _add_re(parsed)
    out = tmp_path / "out"
    summary = build(parsed, out, tmp_path / "map.local.json", [], None, 6)
    rows = _rows(out)
    re_rows = [r for r in rows if r["report_class"] == "RE"]
    assert [r["review_id"] for r in re_rows] == ["RRE-0001"]
    assert re_rows[0]["final_decision"] == "REx1" and re_rows[0]["review_task"] == "REVIEW_REPORT_RE"
    assert "NEGATIVE" not in re_rows[0]["allowed_final_decisions"]
    assert all(r["review_id"].startswith("RTK-") for r in rows if r["report_class"] == "TK")
    assert summary["reconciliation"]["per_class"]["RE"] == {
        "findings": 2, "in_queue": 1, "skipped": 1, "manual_ocr_check": 0}
    assert summary["reconciliation"]["ok"]
    manifest = build_manifest(out / "report_tk_review_queue.csv", out / "images", "report_tk_re_test")
    by_id = {item["reviewId"]: item for item in manifest["items"]}
    assert by_id["RRE-0001"]["decision"] == "PENDING"
    assert by_id["RRE-0001"]["suggestedDecision"] == "REx1"


def test_bare_tk_naar_klasser_er_tk(parsed, tmp_path):
    _add_re(parsed)
    summary = build(parsed, tmp_path / "out", tmp_path / "map.local.json", [], None, 6, classes=("TK",))
    assert all(r["report_class"] == "TK" for r in _rows(tmp_path / "out"))
    assert "re_funn" not in summary["counts"]
    with pytest.raises(CandidateBuildError, match="Ukjente"):
        build(parsed, tmp_path / "out2", tmp_path / "map.local.json", [], None, 6, classes=("FS",))


# --- OCR-kontroll av meterstanden (lagt til 17.12.2026) ---------------------

def _ocr_case(tmp_path, *, candidates, photo_ocr, pos=6.3):
    """Ett TK-funn med valgfrie kandidatframes og OCR-verdier.

    candidates: liste av (filnavn, score, ocr-verdi | None).
    """
    parsed = tmp_path / "parsed"
    kandidater = []
    for i, (name, score, ocr) in enumerate(candidates):
        _write(parsed / "video_frames" / name, _pattern(200 + i))
        FAKE_OCR[name] = ocr
        kandidater.append({"video_frame": f"video_frames/{name}", "score": score, "time_s": 10.0 + 20 * i})
    _write(parsed / "images/rapport/0050.jpg", cv2.resize(_pattern(200), (160, 120)))
    FAKE_OCR["0050.jpg"] = photo_ocr
    finding = _finding(ADDRESS_A, "TK-PG", pos, kandidater[0]["video_frame"], kandidater[0]["score"], idx=50)
    finding["video_frame_kandidater"] = kandidater
    (parsed / "findings_with_video.json").write_text(json.dumps([finding]), encoding="utf-8")
    return parsed


def test_ocr_er_paakrevd(parsed, tmp_path):
    with pytest.raises(CandidateBuildError, match="OCR"):
        _build(parsed, tmp_path / "out", tmp_path / "map.local.json", [], None, 6)
    with pytest.raises(CandidateBuildError, match="ocr_tolerance_m"):
        build(parsed, tmp_path / "out", tmp_path / "map.local.json", [], None, 6, ocr_tolerance_m=0)


def test_ocr_avvik_gir_ingen_rad(tmp_path):
    parsed = _ocr_case(tmp_path, candidates=[("k1.jpg", 0.9, 14.2)], photo_ocr=6.3)
    summary = build(parsed, tmp_path / "out", tmp_path / "map.local.json", [], None, 6)
    assert _rows(tmp_path / "out") == []
    assert summary["counts"]["hoppet_over_ocr_meterstand_avviker"] == 1
    row = _skipped(tmp_path / "out")[0]
    assert row["ocr_video_positions_m"] == "14.20" and row["ocr_report_photo_position_m"] == "6.30"
    assert summary["reconciliation"]["ok"]


def _manual(out):
    with (out / "manual_ocr_check.csv").open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def test_uleselig_overlegg_gaar_til_manuell_kontroll(tmp_path):
    parsed = _ocr_case(tmp_path, candidates=[("k1.jpg", 0.9, None), ("k2.jpg", 0.7, None)], photo_ocr=None)
    out = tmp_path / "out"
    summary = build(parsed, out, tmp_path / "map.local.json", [], None, 6)
    assert _rows(out) == [] and _skipped(out) == []
    assert summary["counts"]["til_manuell_ocr_kontroll"] == 1
    rec = summary["reconciliation"]
    assert rec["manual_ocr_check"] == 1 and rec["ok"]
    row = _manual(out)[0]
    assert row["review_id"] == "MOCR-0001" and row["ocr_video_positions_m"] == "uleselig;uleselig"
    assert row["manual_position_m"] == "" and row["chosen_candidate"] == ""
    images = row["candidate_images"].split(";")
    assert len(images) == 2 and all((out / "manual_ocr_check" / name).is_file() for name in images)
    assert (out / "manual_ocr_check" / row["reference_photo"]).is_file()
    text = (out / "manual_ocr_check.csv").read_text(encoding="utf-8-sig")
    assert "Demoøyveien" not in text


def test_en_uleselig_og_en_avvikende_kandidat_gaar_til_manuell(tmp_path):
    parsed = _ocr_case(tmp_path, candidates=[("k1.jpg", 0.9, 2.1), ("k2.jpg", 0.7, None)], photo_ocr=6.3)
    summary = build(parsed, tmp_path / "out", tmp_path / "map.local.json", [], None, 6)
    assert summary["counts"]["til_manuell_ocr_kontroll"] == 1
    assert _manual(tmp_path / "out")[0]["ocr_video_positions_m"] == "2.10;uleselig"


def test_ocr_velger_kandidat_med_riktig_meterstand(tmp_path):
    # Beste score ligger i feil rørstrekk (meterstand 2,1), nest beste viser 6,3.
    parsed = _ocr_case(tmp_path, candidates=[("k1.jpg", 0.91, 2.1), ("k2.jpg", 0.74, 6.4)], photo_ocr=6.3)
    summary = build(parsed, tmp_path / "out", tmp_path / "map.local.json", [], None, 6)
    rows = _rows(tmp_path / "out")
    assert len(rows) == 1
    row = rows[0]
    assert row["video_candidate_rank"] == "2" and row["match_score"] == "0.7400"
    assert row["ocr_video_position_m"] == "6.40" and row["video_time_s"] == "30.0"
    image = imread(tmp_path / "out" / "images" / row["source_image"])
    expected = imread(parsed / "video_frames" / "k2.jpg")
    assert image is not None and np.array_equal(image, expected)
    assert summary["counts"]["ocr_valgte_annen_kandidat_enn_beste_score"] == 1


def test_min_score_gjelder_valgt_kandidat(tmp_path):
    parsed = _ocr_case(tmp_path, candidates=[("k1.jpg", 0.91, 2.1), ("k2.jpg", 0.40, 6.3)], photo_ocr=6.3)
    summary = build(parsed, tmp_path / "out", tmp_path / "map.local.json", [], 0.5, 6)
    assert _rows(tmp_path / "out") == []
    assert summary["counts"]["hoppet_over_under_min_score"] == 1


def test_feilparet_rapportfoto_gir_ingen_rad(tmp_path):
    # Videoframen viser riktig meter, men rapportfotoet viser et annet funn.
    parsed = _ocr_case(tmp_path, candidates=[("k1.jpg", 0.9, 6.3)], photo_ocr=5.7)
    summary = build(parsed, tmp_path / "out", tmp_path / "map.local.json", [], None, 6)
    assert _rows(tmp_path / "out") == []
    assert summary["counts"]["hoppet_over_rapportfoto_viser_annen_meterstand"] == 1


def test_uleselig_rapportfoto_stopper_ikke_riktig_videoframe(tmp_path):
    parsed = _ocr_case(tmp_path, candidates=[("k1.jpg", 0.9, 6.2)], photo_ocr=None)
    summary = build(parsed, tmp_path / "out", tmp_path / "map.local.json", [], None, 6)
    rows = _rows(tmp_path / "out")
    assert len(rows) == 1 and rows[0]["ocr_report_photo_position_m"] == ""
    assert summary["ocr_gate"] == {**summary["ocr_gate"], "required": True, "tolerance_m": 0.5}


def test_toleransegrensen_er_en_halv_meter(tmp_path):
    parsed = _ocr_case(tmp_path, candidates=[("k1.jpg", 0.9, 6.8)], photo_ocr=None)       # 0,50 m: innenfor
    build(parsed, tmp_path / "out", tmp_path / "map.local.json", [], None, 6)
    assert len(_rows(tmp_path / "out")) == 1
    FAKE_OCR["k1.jpg"] = 6.85                                                              # 0,55 m: utenfor
    build(parsed, tmp_path / "out2", tmp_path / "map.local.json", [], None, 6)
    assert _rows(tmp_path / "out2") == []


def test_posisjon_utenfor_eget_strekk_tas_ikke_med(tmp_path):
    parsed = _ocr_case(tmp_path, candidates=[("k1.jpg", 0.9, 6.3)], photo_ocr=6.3)
    findings = json.loads((parsed / "findings_with_video.json").read_text(encoding="utf-8"))
    findings[0]["posisjon_utenfor_strekk"] = True
    (parsed / "findings_with_video.json").write_text(json.dumps(findings), encoding="utf-8")
    summary = build(parsed, tmp_path / "out", tmp_path / "map.local.json", [], None, 6)
    assert summary["counts"]["hoppet_over_posisjon_utenfor_eget_strekk"] == 1


def test_samme_meter_i_ulike_strekk_er_ulike_observasjoner(tmp_path):
    parsed = _ocr_case(tmp_path, candidates=[("k1.jpg", 0.9, 6.3)], photo_ocr=6.3)
    findings = json.loads((parsed / "findings_with_video.json").read_text(encoding="utf-8"))
    _write(parsed / "video_frames/k9.jpg", _pattern(999))
    FAKE_OCR["k9.jpg"] = 6.3
    other = dict(findings[0], video_frame="video_frames/k9.jpg",
                 video_frame_kandidater=[{"video_frame": "video_frames/k9.jpg", "score": 0.8, "time_s": 90.0}])
    findings[0]["strekk_overskrift"] = "Kum 1 - Kum 2 (Demoøyveien)"
    other["strekk_overskrift"] = "Kum 2 - Kum 3 (Demoøyveien)"
    (parsed / "findings_with_video.json").write_text(json.dumps(findings + [other]), encoding="utf-8")
    out = tmp_path / "out"
    build(parsed, out, tmp_path / "map.local.json", [], None, 6)
    rows = _rows(out)
    assert sorted(r["report_segment"] for r in rows) == ["S1", "S2"]
    assert len({r["observation_bundle"] for r in rows}) == 2
    assert "Demoøyveien" not in (out / "report_tk_review_queue.csv").read_text(encoding="utf-8-sig")


def imread(path):
    data = np.fromfile(str(path), dtype=np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def test_normaliser_dato_formater_fra_ekte_overlegg():
    from build_report_tk_candidates import normaliser_dato
    assert normaliser_dato("10-06-2026") == "2026-06-10"
    assert normaliser_dato("2026-07-08") == "2026-07-08"
    assert normaliser_dato("08.06.26 13:17") == "2026-06-08"     # antatt dag.måned.år
    assert normaliser_dato("") is None and normaliser_dato(None) is None
    assert normaliser_dato("99-99-2026") is None
    assert normaliser_dato("6,40 M") is None


def test_annen_inspeksjonsdato_avviser_kandidat_selv_med_riktig_meter(tmp_path):
    # Rad 009 i stikkprøven: rapportfoto 24-03-2025, video 18-03-2026.
    parsed = _ocr_case(tmp_path, candidates=[("k1.jpg", 0.9, 6.3)], photo_ocr=6.3)
    dates = {"k1.jpg": "18-03-2026"}
    photo = json.loads((parsed / "findings_with_video.json").read_text(encoding="utf-8"))[0]["image"]
    dates[Path(photo).name] = "24-03-2025"
    summary = build(parsed, tmp_path / "out", tmp_path / "map.local.json", [], None, 6,
                    date_reader=lambda p: dates.get(Path(p).name))
    assert _rows(tmp_path / "out") == []
    assert summary["counts"]["hoppet_over_annen_inspeksjonsdato"] == 1
    assert summary["reconciliation"]["ok"]
    assert summary["ocr_gate"]["date_check"] is True


def test_datokontroll_velger_kandidat_med_samme_dato(tmp_path):
    parsed = _ocr_case(tmp_path, candidates=[("k1.jpg", 0.9, 6.3), ("k2.jpg", 0.7, 6.4)], photo_ocr=6.3)
    photo = json.loads((parsed / "findings_with_video.json").read_text(encoding="utf-8"))[0]["image"]
    dates = {"k1.jpg": "2025-03-24", "k2.jpg": "10-06-2026", Path(photo).name: "10.06.26"}
    build(parsed, tmp_path / "out", tmp_path / "map.local.json", [], None, 6,
          date_reader=lambda p: dates.get(Path(p).name))
    rows = _rows(tmp_path / "out")
    assert len(rows) == 1 and rows[0]["video_candidate_rank"] == "2"


def test_manuell_kontroll_utelater_kandidat_fra_annen_inspeksjonsdato(tmp_path):
    # k1 er avvist på dato. Ble den eksportert, pekte bildene og OCR-listen på ulike kandidater.
    parsed = _ocr_case(tmp_path, candidates=[("k1.jpg", 0.9, 6.3), ("k2.jpg", 0.7, None)], photo_ocr=6.3)
    photo = json.loads((parsed / "findings_with_video.json").read_text(encoding="utf-8"))[0]["image"]
    dates = {"k1.jpg": "18-03-2026", "k2.jpg": "24-03-2025", Path(photo).name: "24-03-2025"}
    out = tmp_path / "out"
    build(parsed, out, tmp_path / "map.local.json", [], None, 6,
          date_reader=lambda p: dates.get(Path(p).name))
    row = _manual(out)[0]
    images = row["candidate_images"].split(";")
    assert row["ocr_video_positions_m"] == "uleselig" and len(images) == 1
    assert row["candidate_scores"] == "0.7000"
    assert (out / "manual_ocr_check" / images[0]).read_bytes() == (parsed / "video_frames" / "k2.jpg").read_bytes()


def test_uleselig_dato_avgjor_ingenting(tmp_path):
    parsed = _ocr_case(tmp_path, candidates=[("k1.jpg", 0.9, 6.3)], photo_ocr=6.3)
    build(parsed, tmp_path / "out", tmp_path / "map.local.json", [], None, 6,
          date_reader=lambda p: None if Path(p).name == "k1.jpg" else "10-06-2026")
    assert len(_rows(tmp_path / "out")) == 1


@pytest.mark.parametrize(("datoer", "forventet"), [
    ({"k1.jpg": "10-06-2026", "foto": "10.06.26"}, "sammenlignet"),
    ({"k1.jpg": None, "foto": "10-06-2026"}, "mangler_videoframe"),
    ({"k1.jpg": "10-06-2026", "foto": None}, "mangler_rapportfoto"),
    (None, "av"),
])
def test_koen_viser_om_datoen_faktisk_ble_sammenlignet(tmp_path, datoer, forventet):
    # En godkjent rad uten lesbar dato har ikke bestått datokontrollen; den ble
    # aldri utført. Køen og oppsummeringen skal si det.
    from build_report_tk_candidates import DATE_CHECK_STATUSES
    parsed = _ocr_case(tmp_path, candidates=[("k1.jpg", 0.9, 6.3)], photo_ocr=6.3)
    photo = Path(json.loads((parsed / "findings_with_video.json").read_text(encoding="utf-8"))[0]["image"]).name
    leser = None
    if datoer is not None:
        oppslag = {"k1.jpg": "k1.jpg", photo: "foto"}  # filnavn -> nøkkel i datoer
        leser = lambda p: datoer.get(oppslag.get(Path(p).name, ""))  # noqa: E731
    summary = build(parsed, tmp_path / "out", tmp_path / "map.local.json", [], None, 6, date_reader=leser)
    rows = _rows(tmp_path / "out")
    assert len(rows) == 1 and rows[0]["ocr_date_check"] == forventet
    tellinger = summary["ocr_gate"]["date_compared_in_queue"]
    assert set(tellinger) == set(DATE_CHECK_STATUSES)
    assert tellinger[forventet] == 1 and sum(tellinger.values()) == 1
    assert summary["counts"][f"i_koen_dato_{forventet}"] == 1


@pytest.mark.parametrize(("nabo_pos", "eget", "annet", "forventet"), [
    (6.4, "A", "A", "1"),     # samme strekk, 0,10 m unna: OCR kan ikke skille dem
    (6.4, "A", "B", ""),      # annet strekk har egen meterstand
    (6.4, "A", None, "1"),    # ukjent strekk utelukker ikke nabo
    (9.0, "A", "A", ""),      # utenfor toleransen
])
def test_nabofunn_innenfor_toleransen_merkes(tmp_path, nabo_pos, eget, annet, forventet):
    parsed = _ocr_case(tmp_path, candidates=[("k1.jpg", 0.9, 6.3)], photo_ocr=6.3)
    path = parsed / "findings_with_video.json"
    funn = json.loads(path.read_text(encoding="utf-8"))
    funn[0]["strekk_overskrift"] = eget
    nabo = _finding(ADDRESS_A, "TK-PG", nabo_pos, photo=False, idx=51)
    nabo["strekk_overskrift"] = annet
    path.write_text(json.dumps(funn + [nabo]), encoding="utf-8")
    summary = build(parsed, tmp_path / "out", tmp_path / "map.local.json", [], None, 6)
    rows = _rows(tmp_path / "out")
    assert len(rows) == 1 and rows[0]["position_neighbours"] == forventet
    assert summary["ocr_gate"]["rows_with_position_neighbours"] == (1 if forventet else 0)


def test_nabofunn_av_annen_klasse_merkes_i_ko_med_bare_tk(tmp_path):
    parsed = _ocr_case(tmp_path, candidates=[("k1.jpg", 0.9, 6.3)], photo_ocr=6.3)
    path = parsed / "findings_with_video.json"
    funn = json.loads(path.read_text(encoding="utf-8"))
    funn += [_finding(ADDRESS_A, "RE", 6.4, photo=False, idx=51),
             _finding(ADDRESS_A, "DF", 6.4, photo=False, idx=52),    # ikke TK/RE
             _finding(ADDRESS_B, "TK-PG", 6.4, photo=False, idx=53)]  # annen rapport
    path.write_text(json.dumps(funn), encoding="utf-8")
    build(parsed, tmp_path / "out", tmp_path / "map.local.json", [], None, 6, classes=("TK",))
    assert [r["position_neighbours"] for r in _rows(tmp_path / "out")] == ["1"]
