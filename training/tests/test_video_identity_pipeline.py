"""Ende-til-ende-tester for videoidentitet i ML-009-pipelinen (ML-009.2).

match_videos.py --video-mapping -> build_report_tk_candidates.py -> splitt,
og ml009_stikkprove.py med --ekskluder. Alle videoer, bilder, adresser og
inspeksjonskoder er syntetiske.

Kjør fra repo-roten:  python -m pytest training/tests/test_video_identity_pipeline.py -q
"""
import csv
import hashlib
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training"))
sys.path.insert(0, str(ROOT / "scripts"))

import match_videos  # noqa: E402
from build_report_tk_candidates import CandidateBuildError, build  # noqa: E402
from build_review_queue_manifest import build_manifest  # noqa: E402
from frame_align import imwrite_unicode  # noqa: E402
from ml009_stikkprove import evaluer, lag  # noqa: E402
from video_identity import MAPPING_KOLONNER, finn_splittlekkasje  # noqa: E402

FPS = 25
ADRESSER = ("Testveien 1, Prøveby", "Eksempelgata 2", "Mangelveien 3", "Ingensteds 4",
            "Fellesgata 6", "Torgveien 7")


def vid(i):
    return f"V-{i:016X}"


def _frame(i, salt=0):
    rng = np.random.default_rng(1000 + salt + i // 5)
    img = cv2.resize(rng.integers(0, 255, size=(30, 40, 3), dtype=np.uint8), (320, 240),
                     interpolation=cv2.INTER_NEAREST)
    cv2.putText(img, str(i), (10, 220), cv2.FONT_HERSHEY_SIMPLEX, 2, (0, 0, 255), 4)
    return img


def _video(path, frames, salt=0):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (320, 240))
    assert writer.isOpened()
    for i in range(frames):
        writer.write(_frame(i, salt))
    writer.release()
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def _skriv_mapping(path, rader):
    lines = [",".join(f'"{h}"' for h in MAPPING_KOLONNER)]
    lines += [",".join(f'"{r[h]}"' for h in MAPPING_KOLONNER) for r in rader]
    path.write_bytes(("\ufeff" + "\r\n".join(lines) + "\r\n").encode("utf-8"))
    return path


def _rad(i, sha, navn, pseudo, undermappe=""):
    return {"VideoID": vid(i), "SHA256": sha, "OriginalName": navn,
            "OriginalPath": f"C:\\Users\\test\\OneDrive\\Zapit_Videoer\\{undermappe}{navn}",
            "PseudonymizedPath": str(pseudo), "Bytes": Path(pseudo).stat().st_size if Path(pseudo).exists() else 1}


def _les(path):
    with path.open(encoding="utf-8-sig", newline="") as h:
        return list(csv.DictReader(h))


@pytest.fixture
def oppsett(tmp_path):
    """Seks rapporter som dekker alle koblingstilfellene."""
    d = tmp_path / "zapit_videoer"
    d.mkdir()
    rader = []
    # 1: én video, men to originalkopier (rot og undermappe) -> skal telle som én.
    sha1 = _video(d / f"{vid(1)}.mp4", 250)
    navn1 = "#AM0001_Testveien 1, Prøveby_Strekk A.mp4"
    rader += [_rad(1, sha1, navn1, d / f"{vid(1)}.mp4"),
              _rad(1, sha1, navn1, d / f"{vid(1)}.mp4", undermappe="AM0001_mappe\\")]
    # 2 og 3: to ulike videoer for samme rapport, fra ulike inspeksjoner -> tvetydig.
    sha2 = _video(d / f"{vid(2)}.mp4", 10, salt=7)
    sha3 = _video(d / f"{vid(3)}.mp4", 12, salt=9)
    rader += [_rad(2, sha2, "#AM0002_Eksempelgata 2_Strekk.mp4", d / f"{vid(2)}.mp4"),
              _rad(3, sha3, "#AM0003_Eksempelgata 2_Strekk (2).mp4", d / f"{vid(3)}.mp4")]
    # 5: koblet, men den pseudonymiserte filen finnes ikke.
    rader.append({"VideoID": vid(5), "SHA256": "A" * 64, "OriginalName": "#AM0005_Mangelveien 3.mp4",
                  "OriginalPath": "C:\\Users\\test\\OneDrive\\Zapit_Videoer\\#AM0005_Mangelveien 3.mp4",
                  "PseudonymizedPath": str(d / f"{vid(5)}.mp4"), "Bytes": 1})
    # 6: samme innhold arkivert under to rapporter og to inspeksjoner.
    sha6 = _video(d / f"{vid(6)}.mp4", 10, salt=11)
    rader += [_rad(6, sha6, "#AM0006_Fellesgata 6_A.mp4", d / f"{vid(6)}.mp4"),
              _rad(6, sha6, "#AM0007_Torgveien 7_A.mp4", d / f"{vid(6)}.mp4")]
    mapping = _skriv_mapping(tmp_path / "video_mapping.local.csv", rader)

    parsed = tmp_path / "parsed"
    (parsed / "images/r").mkdir(parents=True)
    thumb = cv2.resize(_frame(120), (160, 120), interpolation=cv2.INTER_AREA)
    assert imwrite_unicode(parsed / "images/r/0001.jpg", thumb)
    findings = [{"address": ADRESSER[0], "page": 3, "posisjon_m": 6.3, "kode": "TK-PG", "observasjon": "Tilkopling",
                 "image": "images/r/0001.jpg", "strekk_overskrift": "Kum 1 - Kum 2"}]
    # Uten rapportfoto og uten IF-markør søkes ingenting; statusen settes likevel.
    for adresse in ADRESSER[1:]:
        findings.append({"address": adresse, "page": 3, "posisjon_m": 2.0, "kode": "TK", "observasjon": "Tilkopling",
                         "image": None, "strekk_overskrift": None})
    (parsed / "findings.json").write_text(json.dumps(findings, ensure_ascii=False), encoding="utf-8")
    (parsed / "markers.json").write_text("[]", encoding="utf-8")
    return {"mapping": mapping, "parsed": parsed, "videoer": d, "sha1": sha1.lower(), "sha6": sha6.lower()}


def _kjor(monkeypatch, *ekstra):
    monkeypatch.setattr(sys, "argv", ["match_videos.py", *ekstra, "--stride", "1", "--min-score", "0.5"])
    match_videos.main()


def test_koblingstabell_gir_pseudonymisert_identitet_og_registre(oppsett, monkeypatch):
    parsed, out = oppsett["parsed"], oppsett["parsed"].parent / "ut"
    _kjor(monkeypatch, "--video-mapping", str(oppsett["mapping"]), "--parsed-dir", str(parsed), "--out", str(out))
    funn = json.loads((out / "findings_with_video.json").read_text(encoding="utf-8"))
    status = {f["address"]: (f["video_kobling_status"], f["video_kobling_merknader"]) for f in funn}

    # 1: to originalkopier med samme SHA-256 er én video, så valget er entydig.
    f1 = funn[0]
    assert f1["video_valg"] == "eneste_video" and status[ADRESSER[0]] == ("entydig", [])
    assert f1["video_identitet"] == "koblingstabell"
    assert (f1["video_id"], f1["video_sha256"], f1["video_fil"]) == (vid(1), oppsett["sha1"], f"{vid(1)}.mp4")
    assert f1["video_inspeksjoner"] == ["AM0001"]
    assert abs(f1["video_frame_time_s"] - 120 / FPS) < 0.3
    for k in f1["video_frame_kandidater"]:
        assert k["video_id"] == vid(1) and k["video_sha256"] == oppsett["sha1"]
        assert Path(k["video_frame"]).name.startswith(vid(1)) and "Testveien" not in k["video_frame"]
        assert (out / k["video_frame"]).is_file()

    # 2: to ulike videoer fra to inspeksjoner, ingen strekknavn: tvetydig, begge søkes.
    assert status[ADRESSER[1]] == ("tvetydig", ["flere_videoer_uklart_valg", "videoer_fra_flere_inspeksjoner"])
    assert funn[1]["videoer_sokt"] == [f"{vid(2)}.mp4", f"{vid(3)}.mp4"] and funn[1]["video_id"] is None
    # 3 og 4: manglende fil og ingen video.
    assert status[ADRESSER[2]] == ("mangler", ["videofil_mangler_paa_disk"])
    assert status[ADRESSER[3]] == ("mangler", ["ingen_video_for_rapport"])
    # 6 og 7: samme video i to rapporter og to inspeksjoner.
    for adresse in ADRESSER[4:]:
        assert status[adresse] == ("tvetydig", ["samme_video_flere_rapporter", "samme_video_flere_inspeksjoner"])

    mangler = _les(out / "video_mangler.local.csv")
    assert {(r["rapport"], r["arsak"], r["video_id"], r["antall_funn"]) for r in mangler} == {
        (ADRESSER[2], "videofil_mangler_paa_disk", vid(5), "1"), (ADRESSER[3], "ingen_video_for_rapport", "", "1")}
    tvetydig = _les(out / "video_tvetydig.local.csv")
    assert {r["rapport"] for r in tvetydig} == {ADRESSER[1], ADRESSER[4], ADRESSER[5]}

    sammendrag = json.loads((out / "match_videos_oppsummering.json").read_text(encoding="utf-8"))
    assert sammendrag["unike_videoer_i_koblingstabell"] == 5 and sammendrag["unike_videoer_koblet_til_rapport"] == 5
    assert sammendrag["videokobling"] == {"entydig": 1, "tvetydig": 3, "mangler": 2}
    assert sammendrag["videoer_utilgjengelige"] == {"videofil_mangler_paa_disk": 1}
    assert sammendrag["behandlingstid_s"] >= 0
    tekst = json.dumps(sammendrag, ensure_ascii=False)
    assert not any(a.split(",")[0] in tekst for a in ADRESSER), "oppsummeringen skal ikke ha adresser"


def test_uten_koblingstabell_teller_kopier_som_to_videoer(oppsett, monkeypatch, tmp_path):
    """Kontroll av at testoppsettet faktisk viser forskjellen: med originale
    filnavn i én mappe blir to like kopier to kandidater og valget tvetydig."""
    mappe = tmp_path / "originaler"
    mappe.mkdir()
    kilde = oppsett["videoer"] / f"{vid(1)}.mp4"
    (mappe / "#AM0001_Testveien 1, Prøveby_Strekk A.mp4").write_bytes(kilde.read_bytes())
    (mappe / "#AM0001_Testveien 1, Prøveby_Strekk A (2).mp4").write_bytes(kilde.read_bytes())
    out = tmp_path / "ut_filnavn"
    _kjor(monkeypatch, "--videos-dir", str(mappe), "--parsed-dir", str(oppsett["parsed"]), "--out", str(out))
    f1 = json.loads((out / "findings_with_video.json").read_text(encoding="utf-8"))[0]
    assert f1["video_identitet"] == "filnavn" and f1["video_valg"] == "alle_videoer_sokt"
    assert f1["video_id"] is None and f1["video_sha256"] is None
    assert f1["video_kobling_status"] == "tvetydig"


@pytest.mark.parametrize("argv", [
    [],                                                              # verken mappe eller tabell
    ["--videos-dir", "x", "--video-mapping", "y.local.csv"],         # begge
])
def test_maa_velge_en_videokilde(oppsett, monkeypatch, argv):
    with pytest.raises(SystemExit):
        _kjor(monkeypatch, *argv, "--parsed-dir", str(oppsett["parsed"]), "--out", str(oppsett["parsed"]))


def test_ugyldig_koblingstabell_stopper_for_noe_skrives(oppsett, monkeypatch, tmp_path):
    feil = tmp_path / "video_mapping.csv"   # mangler .local
    feil.write_bytes(oppsett["mapping"].read_bytes())
    out = tmp_path / "ut_feil"
    with pytest.raises(SystemExit):
        _kjor(monkeypatch, "--video-mapping", str(feil), "--parsed-dir", str(oppsett["parsed"]), "--out", str(out))
    assert not out.exists()


# --- build_report_tk_candidates.py ------------------------------------------------

FAKE_OCR: dict[str, float] = {}


def _ocr(path):
    return FAKE_OCR.get(Path(path).name)


def _bilde(path, seed):
    path.parent.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    img = cv2.resize(rng.integers(0, 255, size=(30, 40, 3), dtype=np.uint8), (320, 240),
                     interpolation=cv2.INTER_NEAREST)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    path.write_bytes(buf.tobytes())


def _ko_funn(parsed, nr, adresse, pos, video_id, video_sha, status, merknader=()):
    frame = f"video_frames/{nr}.jpg"
    foto = f"images/r/{nr:04d}.jpg"
    _bilde(parsed / frame, 100 + nr)
    _bilde(parsed / foto, 100 + nr)
    FAKE_OCR[f"{nr}.jpg"] = pos
    FAKE_OCR[f"{nr:04d}.jpg"] = pos
    kandidat = {"video_frame": frame, "score": 0.8, "time_s": 4.0, "video_fil": f"{video_id}.mp4",
                "video_id": video_id, "video_sha256": video_sha}
    return {"address": adresse, "posisjon_m": pos, "kode": "TK-PG", "observasjon": "Tilkopling", "image": foto,
            "video_frame": frame, "match_score": 0.8, "video_frame_time_s": 4.0, "video_fil": f"{video_id}.mp4",
            "video_id": video_id, "video_sha256": video_sha, "video_frame_kandidater": [kandidat],
            "video_kobling_status": status, "video_kobling_merknader": list(merknader)}


@pytest.fixture
def ko_parsed(tmp_path):
    FAKE_OCR.clear()
    parsed = tmp_path / "parsed_ko"
    delt = "b" * 64
    funn = [
        {"address": "Annen rapport 9", "kode": "DF", "posisjon_m": 1.0},   # ikke TK: indeks 0
        _ko_funn(parsed, 1, "Testveien 1", 6.3, vid(1), "a" * 64, "entydig"),
        _ko_funn(parsed, 2, "Torgveien 7", 2.0, vid(6), delt, "tvetydig",
                 ["samme_video_flere_rapporter", "samme_video_flere_inspeksjoner"]),
        _ko_funn(parsed, 3, "Fellesgata 6", 3.0, vid(6), delt, "tvetydig",
                 ["samme_video_flere_rapporter", "samme_video_flere_inspeksjoner"]),
    ]
    (parsed / "findings_with_video.json").write_text(json.dumps(funn, ensure_ascii=False), encoding="utf-8")
    yield parsed
    FAKE_OCR.clear()


def test_koen_har_videoidentitet_og_splittsikre_grupper(ko_parsed, tmp_path):
    out = tmp_path / "ko"
    s = build(ko_parsed, out, tmp_path / "p.local.json", [], None, 6, ocr_reader=_ocr,
              require_video_identity=True)
    rader = {r["report_finding_index"]: r for r in _les(out / "report_tk_review_queue.csv")}
    assert set(rader) == {"1", "2", "3"}
    # Sortert på adresse: Fellesgata 6 = RPT-0001, Testveien 1 = RPT-0002, Torgveien 7 = RPT-0003.
    assert (rader["3"]["report_group"], rader["1"]["report_group"], rader["2"]["report_group"]) == (
        "RPT-0001", "RPT-0002", "RPT-0003")
    # Fellesgata og Torgveien deler video: samme inspection_group (minste RPT).
    assert rader["2"]["inspection_group"] == rader["3"]["inspection_group"] == "RPT-0001"
    assert rader["1"]["inspection_group"] == "RPT-0002"
    assert (rader["1"]["video_id"], rader["1"]["video_sha256"], rader["1"]["video_link_status"]) == (
        vid(1), "a" * 64, "entydig")
    assert rader["2"]["video_link_status"] == "tvetydig"
    assert rader["2"]["video_link_notes"] == "samme_video_flere_rapporter;samme_video_flere_inspeksjoner"
    assert s["split_safety"]["report_groups_merged_due_to_shared_video"] == 1
    assert s["split_safety"]["videos_shared_across_report_groups"] == 1
    assert s["video_identity"]["rows_without_video_id"] == 0
    assert s["video_identity"]["video_link_status_in_queue"] == {"entydig": 1, "tvetydig": 2}
    assert s["counts"]["i_koen_med_tvetydig_videokobling"] == 2

    # Splitt etter inspection_group: samme video kan ikke havne i to splitter.
    split_for = {"RPT-0001": "train", "RPT-0002": "val"}
    trygg = [{"split": split_for[r["inspection_group"]], "video_sha256": r["video_sha256"]} for r in rader.values()]
    assert finn_splittlekkasje(trygg)["ok"]
    # Kontroll: splitt etter rapportens egen gruppe ville lekket den delte videoen.
    naiv = {"RPT-0001": "train", "RPT-0002": "val", "RPT-0003": "val"}
    lekk = [{"split": naiv[r["report_group"]], "video_sha256": r["video_sha256"]} for r in rader.values()]
    assert finn_splittlekkasje(lekk)["lekkasjer"] == [{"video": "b" * 64, "splitter": ["train", "val"]}]


def test_sammenslaatte_rapporter_er_fortsatt_ulike_observasjoner(ko_parsed, tmp_path):
    """To rapporter som deler video får samme inspection_group, men samme
    strekknavn og meter i hver sin rapport er to observasjoner, ikke én."""
    funn = json.loads((ko_parsed / "findings_with_video.json").read_text(encoding="utf-8"))
    for f in funn[2:]:
        f["strekk_overskrift"] = "Kum 1 - Kum 2"
        f["posisjon_m"] = 3.0
    FAKE_OCR.update({"2.jpg": 3.0, "0002.jpg": 3.0})
    (ko_parsed / "findings_with_video.json").write_text(json.dumps(funn, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "ko"
    build(ko_parsed, out, tmp_path / "p.local.json", [], None, 6, ocr_reader=_ocr)
    rader = {r["report_finding_index"]: r for r in _les(out / "report_tk_review_queue.csv")}
    assert rader["2"]["inspection_group"] == rader["3"]["inspection_group"]
    assert rader["2"]["observation_bundle"] != rader["3"]["observation_bundle"]
    assert rader["2"]["observation_bundle"] == "RPT-0003::S1::3.00m"
    assert rader["3"]["observation_bundle"] == "RPT-0001::S1::3.00m"


def test_tvetydige_rader_godkjennes_ikke_automatisk(ko_parsed, tmp_path):
    out = tmp_path / "ko"
    build(ko_parsed, out, tmp_path / "p.local.json", [], None, 6, ocr_reader=_ocr)
    manifest = build_manifest(out / "report_tk_review_queue.csv", out / "images", "test-ml009-2")
    assert {item["decision"] for item in manifest["items"]} == {"PENDING"}
    assert all(not item["annotations"] for item in manifest["items"])


def test_krev_videoidentitet_nekter_funn_uten_video_id(ko_parsed, tmp_path):
    funn = json.loads((ko_parsed / "findings_with_video.json").read_text(encoding="utf-8"))
    funn[2]["video_frame_kandidater"][0]["video_id"] = None
    funn[2]["video_id"] = None
    (ko_parsed / "findings_with_video.json").write_text(json.dumps(funn), encoding="utf-8")
    with pytest.raises(CandidateBuildError, match="video_id"):
        build(ko_parsed, tmp_path / "ko", tmp_path / "p.local.json", [], None, 6, ocr_reader=_ocr,
              require_video_identity=True)
    assert not (tmp_path / "ko").exists()
    # Uten kravet bygges køen som før; raden står uten video_id og telles.
    s = build(ko_parsed, tmp_path / "ko2", tmp_path / "p.local.json", [], None, 6, ocr_reader=_ocr)
    assert s["video_identity"]["required"] is False and s["counts"]["i_koen"] == 3
    assert s["video_identity"]["rows_without_video_id"] == 1
    assert [r["video_id"] for r in _les(tmp_path / "ko2/report_tk_review_queue.csv")].count("") == 1


# --- ml009_stikkprove.py ------------------------------------------------------------

def test_ny_stikkprove_er_uavhengig_av_den_forrige(tmp_path):
    parsed = tmp_path / "parsed_s"
    funn = []
    for a in range(8):
        for k in range(6):
            nr = a * 6 + k
            _bilde(parsed / f"video_frames/{nr}.jpg", nr)
            funn.append({"address": f"Testveien {a}", "kode": "TK-PG", "posisjon_m": 1.0 + k,
                         "video_frame": f"video_frames/{nr}.jpg", "image": None, "match_score": 0.8,
                         "video_frame_time_s": 1.0, "tidsestimat_metode": "ingen_if_hele_videoen",
                         "if_markorer": 0, "video_valg": "eneste_video", "video_id": vid(a + 1),
                         "video_kobling_status": "tvetydig" if a == 0 else "entydig"})
    (parsed / "findings_with_video.json").write_text(json.dumps(funn), encoding="utf-8")
    kart = tmp_path / "p.local.json"
    forste = lag(parsed, tmp_path / "s1", kart, 24, 1)
    andre = lag(parsed, tmp_path / "s2", kart, 24, 2, [tmp_path / "s1/stikkprove.csv"])
    assert forste["utelatt_fra_tidligere_stikkprover"] == 0 and andre["utelatt_fra_tidligere_stikkprover"] == 24

    def nokler(sti):
        return {(r["inspection_group"], r["report_code"], r["report_position_m"]) for r in _les(sti)}

    r1, r2 = _les(tmp_path / "s1/stikkprove.csv"), _les(tmp_path / "s2/stikkprove.csv")
    assert len(r1) == len(r2) == 24
    assert not nokler(tmp_path / "s1/stikkprove.csv") & nokler(tmp_path / "s2/stikkprove.csv")
    assert all(r["video_id"].startswith("V-") for r in r1 + r2)

    # Fyll ut den andre og tell per koblingsstatus.
    for r in r2:
        r["riktig_sted"] = "nei" if r["video_kobling_status"] == "tvetydig" else "ja"
    with (tmp_path / "s2/stikkprove.csv").open("w", encoding="utf-8-sig", newline="") as h:
        w = csv.DictWriter(h, fieldnames=list(r2[0]))
        w.writeheader()
        w.writerows(r2)
    ev = evaluer(tmp_path / "s2/stikkprove.csv")
    assert ev["vurdert"] == 24 and ev["krav_ml009_final_minst_24_vurdert"]
    assert sum(sum(v.values()) for v in ev["per_videokobling"].values()) == 24
    assert set(ev["per_videokobling"].get("tvetydig", {})) <= {"nei"}
