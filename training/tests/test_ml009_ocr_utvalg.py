"""Tester for OCR-utfall og utvalg etter OCR i training/ml009_stikkprove.py (ML-009.2).

Alle data er syntetiske. Kjør fra repo-roten:
    python -m pytest training/tests/test_ml009_ocr_utvalg.py -q

Oppsett: 6 rapporter med 6 funn hver. Funn 0–4 er TK-PG, funn 5 er DF (ikke
TK/RE). Den falske OCR-en gir per rapport: funn 0 uleselig (manuell kontroll),
funn 1 feil meterstand (avvist), funn 2–4 riktig meterstand (godkjent).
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

from build_report_tk_candidates import build  # noqa: E402
from ml009_stikkprove import (  # noqa: E402
    StikkproveError, evaluer, lag, lag_godkjent, main, min_rader_statistisk_dokumentert, tillatte_feil,
    wilson_nedre,
)

RAPPORTER, PER = 6, 6
OCR: dict[str, float | None] = {}


def _bilde(path: Path, seed: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    img = cv2.resize(rng.integers(0, 255, size=(30, 40, 3), dtype=np.uint8), (320, 240),
                     interpolation=cv2.INTER_NEAREST)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    path.write_bytes(buf.tobytes())


def _ocr(path):
    return OCR.get(Path(path).name)


def _forventet(k: int) -> str:
    return {0: "manuell_ocr", 1: "avvist:hoppet_over_ocr_meterstand_avviker", 5: "ikke_tk_re"}.get(k, "godkjent")


@pytest.fixture
def kjoring(tmp_path):
    OCR.clear()
    parsed = tmp_path / "parsed"
    funn = []
    for a in range(RAPPORTER):
        for k in range(PER):
            nr = a * PER + k
            pos = 1.0 + k
            frame = f"video_frames/{a}_{k}.jpg"
            foto = f"images/{a}/p{a}_{k}.jpg"
            _bilde(parsed / frame, nr)
            _bilde(parsed / foto, 500 + nr)
            OCR[f"{a}_{k}.jpg"] = None if k == 0 else (pos + 3 if k == 1 else pos)
            vid = f"V-{a + 1:016X}"
            funn.append({
                "address": f"Prøvegata {a}", "kode": "DF" if k == 5 else "TK-PG", "posisjon_m": pos,
                "observasjon": "syntetisk", "image": foto, "video_frame": frame, "match_score": 0.8,
                "video_frame_time_s": 2.0 * k, "tidsestimat_metode": "lineaert_en_if", "if_markorer": 1,
                "video_valg": "eneste_video", "video_id": vid, "video_sha256": f"{a + 1:064x}",
                "video_kobling_status": "entydig", "video_kobling_merknader": [],
                "video_frame_kandidater": [{"video_frame": frame, "score": 0.8, "time_s": 2.0 * k,
                                            "video_id": vid, "video_sha256": f"{a + 1:064x}"}],
            })
    (parsed / "findings_with_video.json").write_text(json.dumps(funn, ensure_ascii=False), encoding="utf-8")
    kart = tmp_path / "rapporter.local.json"
    ko = tmp_path / "ko"
    s = build(parsed, ko, kart, [], None, 6, ocr_reader=_ocr, require_video_identity=True)
    assert s["reconciliation"]["ok"]
    assert (s["counts"]["i_koen"], s["counts"]["til_manuell_ocr_kontroll"],
            s["counts"]["hoppet_over_ocr_meterstand_avviker"]) == (18, 6, 6)
    yield parsed, ko, kart, funn
    OCR.clear()


def _les(sti: Path) -> list[dict]:
    with sti.open(encoding="utf-8-sig", newline="") as h:
        return list(csv.DictReader(h))


def _skriv(sti: Path, rader: list[dict]) -> None:
    with sti.open("w", encoding="utf-8-sig", newline="") as h:
        w = csv.DictWriter(h, fieldnames=list(rader[0]))
        w.writeheader()
        w.writerows(rader)


def test_lag_med_ocr_ko_gir_utfall_per_rad(kjoring, tmp_path):
    parsed, ko, kart, funn = kjoring
    res = lag(parsed, tmp_path / "s", kart, 24, 3, ocr_ko=ko)
    rader = _les(tmp_path / "s/stikkprove.csv")
    assert len(rader) == 24
    for r in rader:
        k = int(r["report_finding_index"]) % PER
        assert r["ocr_utfall"] == _forventet(k)
        assert r["ocr_kandidat_rang"] == ("1" if _forventet(k) == "godkjent" else "")
        assert r["report_code"] == funn[int(r["report_finding_index"])]["kode"]
    assert sum(res["per_ocr_utfall"].values()) == 24


def test_uten_ocr_ko_er_utfallet_tomt(kjoring, tmp_path):
    parsed, _, kart, _ = kjoring
    lag(parsed, tmp_path / "s", kart, 20, 3)
    assert {r["ocr_utfall"] for r in _les(tmp_path / "s/stikkprove.csv")} == {""}
    assert "ocr_filter" not in evaluer(tmp_path / "s/stikkprove.csv")


def test_evaluer_gir_treff_for_og_etter_ocr(kjoring, tmp_path):
    parsed, ko, kart, _ = kjoring
    lag(parsed, tmp_path / "s", kart, 30, 3, ocr_ko=ko)
    rader = _les(tmp_path / "s/stikkprove.csv")
    svar = {"godkjent": "ja", "avvist": "nei", "manuell_ocr": "uklart", "ikke_tk_re": "ja"}
    for r in rader:
        r["riktig_sted"] = svar[r["ocr_utfall"].split(":")[0]]
    _skriv(tmp_path / "s/stikkprove.csv", rader)
    ev = evaluer(tmp_path / "s/stikkprove.csv")
    assert ev["utvalgstype"] == "for_ocr"
    assert ev["krav_ml009_minst_95_prosent_riktig_blant_godkjente"] is None
    filt = ev["ocr_filter"]
    antall = {k: sum(1 for r in rader if r["ocr_utfall"].split(":")[0] == k) for k in svar}
    tk_re = antall["godkjent"] + antall["avvist"] + antall["manuell_ocr"]
    assert filt["for_ocr_tk_re"] == {"riktig": antall["godkjent"], "vurdert": tk_re,
                                     "andel": round(antall["godkjent"] / tk_re, 3)}
    assert filt["etter_ocr_samme_videoframe"]["andel"] == 1.0
    assert filt["feil_fjernet_av_ocr"] == antall["avvist"] and filt["riktige_fjernet_av_ocr"] == 0
    assert filt["avvist_per_aarsak"] == {"hoppet_over_ocr_meterstand_avviker": {"nei": antall["avvist"]}}
    assert filt["per_utfall"]["ikke_tk_re"] == {"ja": antall["ikke_tk_re"]}


def test_godkjent_med_annen_kandidat_telles_for_seg(tmp_path):
    sti = tmp_path / "s.csv"
    rader = [{"sample_id": f"ML009-{i:03d}", "ocr_utfall": "godkjent", "ocr_kandidat_rang": rang,
              "riktig_sted": "ja"} for i, rang in enumerate(["1", "1", "2"], 1)]
    rader.append({"sample_id": "ML009-004", "ocr_utfall": "avvist:x", "ocr_kandidat_rang": "", "riktig_sted": "nei"})
    _skriv(sti, rader)
    filt = evaluer(sti)["ocr_filter"]
    assert filt["etter_ocr_samme_videoframe"]["vurdert"] == 2
    assert filt["per_utfall"]["godkjent_annen_kandidat"] == {"ja": 1}


def test_lag_godkjent_bruker_koens_videoframe_og_avslorer_ingen_adresse(kjoring, tmp_path):
    _, ko, _, _ = kjoring
    out = tmp_path / "g"
    res = lag_godkjent(ko, out, 24, 5)
    assert (res["utvalg"], res["rader_i_koen"], res["under_onsket_antall"]) == (18, 18, True)
    assert res["rapporter"] == RAPPORTER
    rader = _les(out / "stikkprove.csv")
    ko_rader = {r["review_id"]: r for r in _les(ko / "report_tk_review_queue.csv")}
    for r in rader:
        assert r["ocr_utfall"] == "godkjent" and r["sample_id"].startswith("ML009G-")
        kilde = ko / "images" / ko_rader[r["review_id"]]["source_image"]
        assert (out / r["video_frame"]).read_bytes() == kilde.read_bytes()
        assert (out / r["reference_photo"]).is_file()
        assert r["report_group"] == ko_rader[r["review_id"]]["report_group"]
    for path in out.rglob("*"):
        assert "Pr" not in path.name
        if path.suffix in {".csv", ".json"}:
            assert "Prøvegata" not in path.read_text(encoding="utf-8-sig")
    assert len(list((out / "kontaktark").glob("*.jpg"))) == 3
    # Deterministisk for samme frø.
    lag_godkjent(ko, tmp_path / "g2", 24, 5)
    assert [r["review_id"] for r in _les(tmp_path / "g2/stikkprove.csv")] == [r["review_id"] for r in rader]


def test_utvalgene_overlapper_ikke_naar_det_forste_utelates(kjoring, tmp_path):
    parsed, ko, kart, _ = kjoring
    lag(parsed, tmp_path / "for", kart, 24, 3, ocr_ko=ko)
    res = lag_godkjent(ko, tmp_path / "etter", 24, 5, [tmp_path / "for/stikkprove.csv"])
    for_rader = _les(tmp_path / "for/stikkprove.csv")
    godkjent_for = sum(1 for r in for_rader if r["ocr_utfall"] == "godkjent")
    assert res["utelatt_fra_tidligere_stikkprover"] == godkjent_for
    a = {(r["inspection_group"], r["report_code"], r["report_position_m"]) for r in for_rader}
    b = {(r["report_group"], r["report_code"], r["report_position_m"]) for r in _les(tmp_path / "etter/stikkprove.csv")}
    assert not a & b


@pytest.mark.parametrize("ja,nei,forventet", [(23, 1, True), (22, 2, False), (19, 0, False)])
def test_krav_95_prosent_gjelder_bare_utvalg_etter_ocr(tmp_path, ja, nei, forventet):
    sti = tmp_path / "g.csv"
    rader = [{"sample_id": f"ML009G-{i:03d}", "review_id": f"RTK-{i:04d}", "ocr_utfall": "godkjent",
              "riktig_sted": "ja" if i <= ja else "nei"} for i in range(1, ja + nei + 1)]
    _skriv(sti, rader)
    ev = evaluer(sti)
    assert ev["utvalgstype"] == "etter_ocr"
    assert ev["krav_ml009_minst_95_prosent_riktig_blant_godkjente"] is forventet
    assert "ocr_filter" not in ev


def test_ocr_ko_fra_annen_kjoring_nektes(kjoring, tmp_path):
    parsed, ko, kart, funn = kjoring
    funn[2]["posisjon_m"] = 99.0
    (parsed / "findings_with_video.json").write_text(json.dumps(funn, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(StikkproveError, match="annen kjøring"):
        lag(parsed, tmp_path / "s", kart, 24, 3, ocr_ko=ko)


def test_ko_uten_ml009_2_kolonner_nektes(kjoring, tmp_path):
    _, ko, _, _ = kjoring
    rader = _les(ko / "report_tk_review_queue.csv")
    for r in rader:
        r["report_finding_index"] = ""
    _skriv(ko / "report_tk_review_queue.csv", rader)
    with pytest.raises(StikkproveError, match="ML-009.2"):
        lag_godkjent(ko, tmp_path / "g", 24, 1)


def test_wilson_nedre():
    assert wilson_nedre(0, 0) is None
    assert wilson_nedre(24, 24) == pytest.approx(0.862, abs=0.001)
    assert wilson_nedre(12, 24) == pytest.approx(0.314, abs=0.001)


def test_cli_lag_godkjent_og_evaluer(kjoring, tmp_path, capsys):
    _, ko, _, _ = kjoring
    assert main(["lag-godkjent", "--ko-dir", str(ko), "--out", str(tmp_path / "g"), "--antall", "20",
                 "--fro", "9"]) == 0
    assert main(["lag-godkjent", "--ko-dir", str(ko), "--out", str(tmp_path / "g"), "--fro", "9"]) == 2
    capsys.readouterr()


# --- Full gjennomgang av alle OCR-godkjente rader (beslutning 17.12.2026) -----------------

def test_alle_tar_med_hele_koen_og_markerer_tidligere_stikkprove(kjoring, tmp_path):
    parsed, ko, kart, _ = kjoring
    lag(parsed, tmp_path / "for", kart, 24, 3, ocr_ko=ko)
    for_rader = _les(tmp_path / "for/stikkprove.csv")
    godkjent_for = {(r["inspection_group"], r["report_code"], r["report_position_m"])
                    for r in for_rader if r["ocr_utfall"] == "godkjent"}
    assert godkjent_for, "oppsettet skal gi overlapp mellom utvalgene"
    res = lag_godkjent(ko, tmp_path / "alle", 1, 5, [tmp_path / "for/stikkprove.csv"], alle=True)
    rader = _les(tmp_path / "alle/stikkprove.csv")
    ko_ider = {r["review_id"] for r in _les(ko / "report_tk_review_queue.csv")}
    assert {r["review_id"] for r in rader} == ko_ider and len(rader) == len(ko_ider) == 18
    assert res["utvalgstype"] == "alle_ocr_godkjente" and res["utvalg"] == res["rader_i_koen"] == 18
    assert all(r["sample_id"].startswith("ML009A-") and r["utvalg"] == "alle_godkjente"
               and r["rader_i_koen"] == "18" for r in rader)
    merket = {(r["report_group"], r["report_code"], r["report_position_m"])
              for r in rader if r["var_i_tidligere_stikkprove"] == "ja"}
    assert merket == godkjent_for and res["var_i_tidligere_stikkprove"] == len(godkjent_for)
    assert res["tillatte_feil"] == 0


def test_alle_uten_tidligere_stikkprove_lar_markeringen_staa_tom(kjoring, tmp_path):
    _, ko, _, _ = kjoring
    res = lag_godkjent(ko, tmp_path / "alle", 1, 5, alle=True)
    assert res["tidligere_stikkprover_gitt"] == 0
    assert {r["var_i_tidligere_stikkprove"] for r in _les(tmp_path / "alle/stikkprove.csv")} == {""}


@pytest.mark.parametrize(("endring", "forventet"), [
    (None, True),
    (("svar", 0, "nei"), False),
    (("svar", 0, "uklart"), False),
    (("svar", 0, ""), False),
    (("slett", 0, None), False),
])
def test_alle_krever_hver_rad_vurdert_og_hoyst_tillatte_feil(kjoring, tmp_path, endring, forventet):
    _, ko, _, _ = kjoring
    lag_godkjent(ko, tmp_path / "alle", 1, 5, alle=True)
    sti = tmp_path / "alle/stikkprove.csv"
    rader = _les(sti)
    for r in rader:
        r["riktig_sted"] = "ja"
    if endring and endring[0] == "svar":
        rader[endring[1]]["riktig_sted"] = endring[2]
    if endring and endring[0] == "slett":
        del rader[endring[1]]
    _skriv(sti, rader)
    ev = evaluer(sti)
    assert ev["utvalgstype"] == "alle_ocr_godkjente"
    assert ev["krav_ml009_minst_95_prosent_riktig_blant_godkjente"] is forventet
    assert ev["dekker_hele_koen"] is (endring is None or endring[0] != "slett")
    # 18 av 18 riktige er ikke statistisk dokumentasjon av 95 %.
    assert ev["statistisk_dokumentert_95_prosent"] is False
    assert ev["min_rader_for_statistisk_dokumentasjon"] == 73


def test_tillatte_feil_og_grense_for_statistisk_dokumentasjon():
    assert [tillatte_feil(n) for n in (1, 12, 19, 20, 24, 39, 40)] == [0, 0, 0, 1, 1, 1, 2]
    n = min_rader_statistisk_dokumentert()
    assert n == 73 and wilson_nedre(n, n) >= 0.95 > wilson_nedre(n - 1, n - 1)


def test_cli_lag_godkjent_alle(kjoring, tmp_path, capsys):
    _, ko, _, _ = kjoring
    assert main(["lag-godkjent", "--alle", "--ko-dir", str(ko), "--out", str(tmp_path / "a"), "--fro", "9"]) == 0
    assert json.loads(capsys.readouterr().out)["utvalg"] == 18
