"""Tester for training/ml009_stikkprove.py. Alle data er syntetiske."""
import csv
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training"))

from ml009_stikkprove import StikkproveError, evaluer, lag, main, trekk_utvalg  # noqa: E402


def _write(path, seed):
    path.parent.mkdir(parents=True, exist_ok=True)
    img = np.random.default_rng(seed).integers(0, 255, size=(120, 160, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    path.write_bytes(buf.tobytes())


def _findings(n_adresser=6, per=6):
    out = []
    metoder = ["lineaert_en_if", "flere_if_hele_videoen", "ingen_if_hele_videoen"]
    for a in range(n_adresser):
        for k in range(per):
            out.append({"address": f"Demoøyveien {a}", "kode": "TK-PG", "posisjon_m": 1.0 + k,
                        "video_frame": f"video_frames/a{a}_{k}.jpg", "image": f"images/a{a}/{k:04d}.jpg",
                        "match_score": 0.8, "video_frame_time_s": 10.0 * k,
                        "tidsestimat_metode": metoder[a % 3], "if_markorer": a % 3,
                        "video_valg": "eneste_video", "strekk_overskrift": f"Kum {k % 2}"})
    out.append({"address": "Uten video", "kode": "TK", "posisjon_m": 2.0, "video_frame": None})
    return out


@pytest.fixture
def parsed(tmp_path):
    parsed = tmp_path / "parsed"
    findings = _findings()
    for i, f in enumerate(findings):
        if f.get("video_frame"):
            _write(parsed / f["video_frame"], i)
            _write(parsed / f["image"], 1000 + i)
    (parsed / "findings_with_video.json").write_text(json.dumps(findings, ensure_ascii=False), encoding="utf-8")
    return parsed


def test_utvalg_er_deterministisk_og_spredt():
    findings = _findings()
    a = trekk_utvalg(findings, 24, 1)
    assert a == trekk_utvalg(findings, 24, 1)
    assert len(set(a)) == 24
    assert all(findings[i]["video_frame"] for i in a)
    metoder = {findings[i]["tidsestimat_metode"] for i in a}
    assert len(metoder) == 3
    per_adresse = {findings[i]["address"] for i in a}
    assert len(per_adresse) == 6


def test_for_faa_funn():
    with pytest.raises(StikkproveError, match="minst 30"):
        trekk_utvalg(_findings(2, 3), 30, 1)


def test_lag_og_evaluer(parsed, tmp_path):
    out = tmp_path / "ut"
    res = lag(parsed, out, tmp_path / "p.local.json", 24, 7)
    assert res["utvalg"] == 24
    with (out / "stikkprove.csv").open(encoding="utf-8-sig", newline="") as h:
        rader = list(csv.DictReader(h))
    assert len(rader) == 24
    for r in rader:
        assert (out / r["video_frame"]).is_file() and (out / r["reference_photo"]).is_file()
        assert r["riktig_sted"] == "" and r["report_segment"] in {"S1", "S2"}
    for path in out.rglob("*"):
        assert "De" not in path.name
        if path.suffix in {".csv", ".json"}:
            assert "Demoøyveien" not in path.read_text(encoding="utf-8-sig")
    assert len(list((out / "kontaktark").glob("*.jpg"))) == 4

    for k, r in enumerate(rader):
        r["riktig_sted"] = "ja" if k < 18 else ("nei" if k < 21 else "uklart")
    with (out / "stikkprove.csv").open("w", encoding="utf-8-sig", newline="") as h:
        w = csv.DictWriter(h, fieldnames=list(rader[0]))
        w.writeheader()
        w.writerows(rader)
    ev = evaluer(out / "stikkprove.csv")
    assert ev["vurdert"] == 24 and ev["riktig_sted"] == 18 and ev["feil_sted"] == 3 and ev["uklart"] == 3
    assert ev["krav_minst_20_vurdert"] is True
    assert main(["evaluer", "--csv", str(out / "stikkprove.csv")]) == 0


def test_under_20_vurdert_oppfyller_ikke_kravet(parsed, tmp_path):
    out = tmp_path / "ut"
    lag(parsed, out, tmp_path / "p.local.json", 20, 7)
    with (out / "stikkprove.csv").open(encoding="utf-8-sig", newline="") as h:
        rader = list(csv.DictReader(h))
    rader[0]["riktig_sted"] = "kanskje"
    for r in rader[1:]:
        r["riktig_sted"] = "ja"
    with (out / "stikkprove.csv").open("w", encoding="utf-8-sig", newline="") as h:
        w = csv.DictWriter(h, fieldnames=list(rader[0]))
        w.writeheader()
        w.writerows(rader)
    ev = evaluer(out / "stikkprove.csv")
    assert ev["vurdert"] == 19 and ev["ugyldige_svar"] == ["ML009-001"]
    assert ev["krav_minst_20_vurdert"] is False
    assert main(["evaluer", "--csv", str(out / "stikkprove.csv")]) == 1


def test_sperrer(parsed, tmp_path):
    with pytest.raises(StikkproveError, match="minst 20"):
        lag(parsed, tmp_path / "a", tmp_path / "p.local.json", 10, 1)
    with pytest.raises(StikkproveError, match=".local.json"):
        lag(parsed, tmp_path / "b", tmp_path / "p.json", 24, 1)
    (tmp_path / "c").mkdir()
    (tmp_path / "c" / "x").write_text("x")
    with pytest.raises(StikkproveError, match="ikke-tom"):
        lag(parsed, tmp_path / "c", tmp_path / "p.local.json", 24, 1)


def test_evaluer_leser_excel_semikolon(tmp_path):
    """Norsk Excel lagrer CSV med semikolon; vurderingen må fortsatt telles."""
    csv_path = tmp_path / "stikkprove.csv"
    linjer = ["sample_id;tidsestimat_metode;riktig_sted;meterstand_i_bildet;kommentar"]
    for i in range(20):
        svar = "nei" if i == 0 else "ja"
        linjer.append(f"ML009-{i + 1:03d};lineaert_en_if;{svar};4,30;ok")
    csv_path.write_text("\n".join(linjer) + "\n", encoding="utf-8-sig")
    res = evaluer(csv_path)
    assert res["vurdert"] == 20
    assert res["feil_sted"] == 1
    assert res["krav_minst_20_vurdert"] is True


def test_evaluer_avviser_fil_uten_vurderingskolonne(tmp_path):
    csv_path = tmp_path / "stikkprove.csv"
    csv_path.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(StikkproveError):
        evaluer(csv_path)
