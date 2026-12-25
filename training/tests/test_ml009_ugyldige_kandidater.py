"""Tester for training/ml009_ugyldige_kandidater.py og sperren i build_report_tk_candidates.py.

Kjør fra repo-roten:  python -m pytest training/tests/test_ml009_ugyldige_kandidater.py -q
Krever cv2 og numpy. Alle bilder, køer og funn er syntetiske.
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

import ml009_ugyldige_kandidater as uk  # noqa: E402
from build_report_tk_candidates import CandidateBuildError, build  # noqa: E402
from build_review_queue_manifest import sha256_file  # noqa: E402

FELTER = ["review_id", "inspection_group", "observation_bundle", "source_image", "source_path", "report_code",
          "report_position_m", "reference_photo", "final_decision"]


def _monster(seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return cv2.resize(rng.integers(0, 255, size=(30, 40, 3), dtype=np.uint8), (320, 240),
                      interpolation=cv2.INTER_NEAREST)


def _skriv(sti: Path, bilde: np.ndarray, kvalitet: int = 95) -> Path:
    sti.parent.mkdir(parents=True, exist_ok=True)
    ok, buf = cv2.imencode(".jpg", bilde, [int(cv2.IMWRITE_JPEG_QUALITY), kvalitet])
    assert ok
    sti.write_bytes(buf.tobytes())
    return sti


def _gammel_ko(mappe: Path, antall: int = 15, kode: str = "TK", seed0: int = 1000, med_ref: bool = True) -> Path:
    rader = []
    for i in range(antall):
        rid = f"RTK-{i + 1:04d}"
        navn = f"RPT-{i % 3 + 1:04d}__{rid}.jpg"
        _skriv(mappe / "images" / navn, _monster(seed0 + i))
        ref = ""
        if med_ref:
            ref = f"reference/RPT-{i % 3 + 1:04d}__{rid}_rapportfoto.jpg"
            _skriv(mappe / ref, _monster(seed0 + 500 + i))
        rader.append({"review_id": rid, "inspection_group": f"RPT-{i % 3 + 1:04d}",
                      "observation_bundle": f"RPT-{i % 3 + 1:04d}::{i}.00m", "source_image": navn,
                      "source_path": "", "report_code": kode, "report_position_m": f"{i}.00",
                      "reference_photo": ref, "final_decision": "TKx1"})
    with (mappe / uk.KO_CSV).open("w", encoding="utf-8-sig", newline="") as h:
        w = csv.DictWriter(h, fieldnames=FELTER)
        w.writeheader()
        w.writerows(rader)
    (mappe / "summary.json").write_text('{"queue_type": "report_tk_candidates"}\n', encoding="utf-8")
    return mappe


def _stat(mappe: Path) -> dict:
    return {p.relative_to(mappe).as_posix(): (p.stat().st_size, p.stat().st_mtime_ns)
            for p in mappe.rglob("*") if p.is_file()}


@pytest.fixture
def registrert(tmp_path):
    gammel = _gammel_ko(tmp_path / "gammel")
    for_ = _stat(gammel)
    res = uk.registrer(gammel, tmp_path / "arkiv")
    return {"gammel": gammel, "arkiv": tmp_path / "arkiv", "register": tmp_path / "arkiv" / uk.REGISTERFIL,
            "res": res, "for": for_, "tmp": tmp_path}


# --- registrer / kontroller ------------------------------------------------------------

def test_registrer_arkiverer_og_beholder_den_gamle_koen(registrert):
    r = registrert
    assert r["res"]["antall"] == 15 and r["res"]["kopi_kontrollert"] and r["res"]["gammel_ko_uendret"]
    assert _stat(r["gammel"]) == r["for"], "den gamle køen skal være uendret"
    # Hele kømappen er kopiert, også filer registeret ikke bruker.
    assert {p.relative_to(r["arkiv"] / "ko").as_posix() for p in (r["arkiv"] / "ko").rglob("*") if p.is_file()} \
        == set(r["for"])
    assert (r["arkiv"] / "UGYLDIG.md").is_file()
    data = json.loads(r["register"].read_text(encoding="utf-8"))
    assert data["schema"] == uk.SKJEMA and data["status"] == "ugyldig" and data["antall"] == 15
    assert data["reason"] == uk.ARSAK and data["perKlasse"] == {"TK": 15}
    item = data["items"][0]
    assert item["reviewId"] == "RTK-0001" and len(item["sourceImageSha256"]) == 64
    assert item["sourceImageSha256"] == item["sourceImageSha256"].upper() and item["phash"]
    assert len(item["referencePhotoSha256"]) == 64
    assert uk.main(["kontroller", "--register", str(r["register"])]) == 0


def test_registeret_kan_leses_av_codex_sitt_db_skript(registrert):
    """scripts/invalidate_ml009_candidates.mjs leser sourceCsvSha256 og items[].reviewId/sourceImageSha256.

    sourceCsvSha256 må være samme verdi som manifestbyggeren (og dermed appens review_queues.source_sha256)
    gir den gamle køfilen, og bildehashene de samme som review_queue_items.source_image_sha256.
    """
    data = json.loads(registrert["register"].read_text(encoding="utf-8"))
    gammel = registrert["gammel"]
    assert data["sourceCsvSha256"] == sha256_file(gammel / uk.KO_CSV)
    assert len(data["items"]) == 15 and len({i["reviewId"] for i in data["items"]}) == 15
    for item in data["items"]:
        assert item["sourceImageSha256"] == sha256_file(gammel / "images" / item["sourceImage"])


@pytest.mark.parametrize("endring", ["bilde", "csv", "slettet"])
def test_kontroller_oppdager_endret_arkiv(registrert, capsys, endring):
    ko = registrert["arkiv"] / "ko"
    if endring == "bilde":
        with next((ko / "images").iterdir()).open("ab") as h:
            h.write(b"x")
    elif endring == "csv":
        with (ko / uk.KO_CSV).open("ab") as h:
            h.write(b"\n")
    else:
        next((ko / "images").iterdir()).unlink()
    assert uk.main(["kontroller", "--register", str(registrert["register"])]) == 1
    with pytest.raises(uk.UgyldigeKandidaterFeil, match="Arkivet stemmer ikke"):
        uk.les_register(registrert["register"], kontroller_arkiv=True)
    capsys.readouterr()


def test_registrer_krever_noyaktig_forventet_antall(tmp_path):
    with pytest.raises(uk.UgyldigeKandidaterFeil, match="14 rader, forventet 15"):
        uk.registrer(_gammel_ko(tmp_path / "gammel", antall=14), tmp_path / "arkiv")
    assert not (tmp_path / "arkiv").exists()


def test_registrer_nekter_andre_klasser_enn_tk(tmp_path):
    with pytest.raises(uk.UgyldigeKandidaterFeil, match="ikke en TK-kandidat"):
        uk.registrer(_gammel_ko(tmp_path / "gammel", kode="RE"), tmp_path / "arkiv")


def test_registrer_nekter_ikke_tom_arkivmappe_og_arkiv_i_repoet(tmp_path):
    gammel = _gammel_ko(tmp_path / "gammel")
    (tmp_path / "arkiv").mkdir()
    (tmp_path / "arkiv" / "noe.txt").write_text("x", encoding="utf-8")
    with pytest.raises(uk.UgyldigeKandidaterFeil, match="ikke tom"):
        uk.registrer(gammel, tmp_path / "arkiv")
    i_repo = ROOT / "ml009_arkiv_test_skal_ikke_lages"
    with pytest.raises(uk.UgyldigeKandidaterFeil, match="git-arbeidstreet"):
        uk.registrer(gammel, i_repo)
    assert not i_repo.exists()
    with pytest.raises(uk.UgyldigeKandidaterFeil, match="i hverandre"):
        uk.registrer(gammel, gammel / "arkiv")


def test_registrer_nekter_manglende_bilde_og_dobbel_review_id(tmp_path):
    gammel = _gammel_ko(tmp_path / "gammel")
    next((gammel / "images").iterdir()).unlink()
    with pytest.raises(uk.UgyldigeKandidaterFeil, match="finnes ikke i images"):
        uk.registrer(gammel, tmp_path / "arkiv")
    gammel2 = _gammel_ko(tmp_path / "gammel2")
    tekst = (gammel2 / uk.KO_CSV).read_text(encoding="utf-8-sig").replace("RTK-0002", "RTK-0001")
    (gammel2 / uk.KO_CSV).write_text(tekst, encoding="utf-8-sig")
    with pytest.raises(uk.UgyldigeKandidaterFeil, match="unik review_id"):
        uk.registrer(gammel2, tmp_path / "arkiv2")


def test_les_register_avviser_ugyldig_innhold(registrert, tmp_path):
    data = json.loads(registrert["register"].read_text(encoding="utf-8"))
    for endre, melding in (
        (lambda d: d.update(schema="annet"), "skjemaet"),
        (lambda d: d.update(antall=14), "antall"),
        (lambda d: d["items"][1].update(sourceImageSha256=d["items"][0]["sourceImageSha256"]), "samme bilde"),
        (lambda d: d["items"][0].update(sourceImageSha256="abc"), "ugyldig sourceImageSha256"),
    ):
        kopi = json.loads(json.dumps(data))
        endre(kopi)
        sti = tmp_path / "register_endret.json"
        sti.write_text(json.dumps(kopi), encoding="utf-8")
        with pytest.raises(uk.UgyldigeKandidaterFeil, match=melding):
            uk.les_register(sti)


def test_finn_gjenbruk_teller_byte_like_bilder(registrert, tmp_path):
    register = uk.les_register(registrert["register"])
    mappe = tmp_path / "ny_ko"
    mappe.mkdir()
    kilde = next((registrert["gammel"] / "images").iterdir())
    (mappe / "ny_navn.jpg").write_bytes(kilde.read_bytes())
    _skriv(mappe / "annet.jpg", _monster(4242))
    res = uk.finn_gjenbruk(register, {"ko": mappe, "mangler": tmp_path / "finnes_ikke"})
    assert res["ko"]["bilder"] == 2 and res["ko"]["treff"] == 1
    assert res["ko"]["treff_detaljer"][0]["bilde"] == "ny_navn.jpg"
    assert res["mangler"] == {"mappe_finnes": False, "bilder": 0, "treff": 0, "treff_detaljer": []}


# --- sperren i build_report_tk_candidates.py -------------------------------------------

ADRESSE = "Prøvegata 7"
OCR: dict[str, float | None] = {}


def _parsed(tmp_path: Path, funnspes: list[tuple[float, list[tuple[str, np.ndarray, int]]]]) -> Path:
    """funnspes: (posisjon, [(rammenavn, bilde, jpeg-kvalitet), ...]) per TK-funn."""
    parsed = tmp_path / "parsed"
    funn = []
    for i, (pos, rammer) in enumerate(funnspes):
        foto = f"images/rapport/{i:04d}.jpg"
        _skriv(parsed / foto, _monster(9000 + i))
        kandidater = []
        for rang, (navn, bilde, kvalitet) in enumerate(rammer):
            _skriv(parsed / "video_frames" / navn, bilde, kvalitet)
            kandidater.append({"video_frame": f"video_frames/{navn}", "score": 0.9 - 0.1 * rang,
                               "time_s": 10.0 + rang, "video_id": "V-0000000000000001", "video_sha256": "ab" * 32})
        funn.append({"address": ADRESSE, "kode": "TK-PG", "posisjon_m": pos, "observasjon": "syntetisk",
                     "image": foto, "video_frame": kandidater[0]["video_frame"], "match_score": 0.9,
                     "video_frame_time_s": 10.0, "video_id": "V-0000000000000001", "video_sha256": "ab" * 32,
                     "video_kobling_status": "entydig", "video_kobling_merknader": [],
                     "video_frame_kandidater": kandidater, "strekk_overskrift": "Foto fra K1 til K2"})
    (parsed / "findings_with_video.json").write_text(json.dumps(funn, ensure_ascii=False), encoding="utf-8")
    return parsed


def _bygg(tmp_path: Path, parsed: Path, register: Path | None) -> dict:
    return build(parsed, tmp_path / "ko", tmp_path / "rapporter.local.json", [], None, 6, False,
                 ocr_reader=lambda p: OCR.get(Path(p).name), date_reader=None, invalid_register=register)


def _ugyldig_bilde(registrert, nr: int = 0) -> np.ndarray:
    data = json.loads(registrert["register"].read_text(encoding="utf-8"))
    return cv2.imread(str(registrert["arkiv"] / "ko" / "images" / data["items"][nr]["sourceImage"]))


def _byte_kopi(registrert, nr: int, mal: Path) -> None:
    data = json.loads(registrert["register"].read_text(encoding="utf-8"))
    mal.parent.mkdir(parents=True, exist_ok=True)
    mal.write_bytes((registrert["arkiv"] / "ko" / "images" / data["items"][nr]["sourceImage"]).read_bytes())


@pytest.fixture(autouse=True)
def _nullstill_ocr():
    OCR.clear()
    yield
    OCR.clear()


def test_ugyldig_kandidat_hoppes_over_og_neste_kandidat_velges(registrert, tmp_path):
    OCR.update({"f0_k1.jpg": 3.0, "f0_k2.jpg": 3.1, "f1_k1.jpg": 5.0})
    parsed = _parsed(tmp_path, [(3.0, [("f0_k1.jpg", _monster(1), 95), ("f0_k2.jpg", _monster(2), 95)]),
                                (5.0, [("f1_k1.jpg", _monster(3), 95)])])
    # Rang 1 for funn 0 og eneste kandidat for funn 1 er byte-like ugyldige kandidater.
    _byte_kopi(registrert, 0, parsed / "video_frames" / "f0_k1.jpg")
    _byte_kopi(registrert, 1, parsed / "video_frames" / "f1_k1.jpg")
    summary = _bygg(tmp_path, parsed, registrert["register"])
    with (tmp_path / "ko" / "report_tk_review_queue.csv").open(encoding="utf-8-sig", newline="") as h:
        rader = list(csv.DictReader(h))
    assert len(rader) == 1 and rader[0]["video_candidate_rank"] == "2"
    with (tmp_path / "ko" / "skipped_tk_findings.csv").open(encoding="utf-8-sig", newline="") as h:
        utelatt = list(csv.DictReader(h))
    assert [r["reason"] for r in utelatt] == ["hoppet_over_ugyldig_ml009_kandidat"]
    inv = summary["ml009_invalid_candidates"]
    assert inv["register_given"] and inv["items_in_register"] == 15
    assert (inv["candidate_frames_blocked"], inv["findings_skipped"]) == (2, 1)
    assert summary["reconciliation"]["ok"]
    register = uk.les_register(registrert["register"])
    assert uk.finn_gjenbruk(register, {"ko": tmp_path / "ko"})["ko"]["treff"] == 0


def test_uten_register_kommer_ugyldig_kandidat_med(registrert, tmp_path):
    """Kontroll av testen over: uten registeret går det samme bildet rett inn i køen."""
    OCR.update({"f0_k1.jpg": 3.0})
    parsed = _parsed(tmp_path, [(3.0, [("f0_k1.jpg", _monster(1), 95)])])
    _byte_kopi(registrert, 0, parsed / "video_frames" / "f0_k1.jpg")
    summary = _bygg(tmp_path, parsed, None)
    assert summary["counts"]["i_koen"] == 1 and summary["ml009_invalid_candidates"]["register_given"] is False
    register = uk.les_register(registrert["register"])
    assert uk.finn_gjenbruk(register, {"ko": tmp_path / "ko" / "images"})["ko"]["treff"] == 1


def test_manuell_ocr_kontroll_viser_ikke_ugyldige_kandidater(registrert, tmp_path):
    OCR.update({"f0_k1.jpg": None, "f0_k2.jpg": None})
    parsed = _parsed(tmp_path, [(3.0, [("f0_k1.jpg", _monster(1), 95), ("f0_k2.jpg", _monster(2), 95)])])
    _byte_kopi(registrert, 0, parsed / "video_frames" / "f0_k1.jpg")
    summary = _bygg(tmp_path, parsed, registrert["register"])
    assert summary["counts"]["til_manuell_ocr_kontroll"] == 1
    with (tmp_path / "ko" / "manual_ocr_check.csv").open(encoding="utf-8-sig", newline="") as h:
        rad = next(csv.DictReader(h))
    assert len(rad["candidate_images"].split(";")) == 1
    register = uk.les_register(registrert["register"])
    assert uk.finn_gjenbruk(register, {"m": tmp_path / "ko" / "manual_ocr_check"})["m"]["treff"] == 0


def test_naerduplikat_av_ugyldig_kandidat_flagges(registrert, tmp_path):
    OCR.update({"f0_k1.jpg": 3.0})
    # Samme bilde med annen JPEG-kvalitet: andre bytes, nesten lik pHash.
    parsed = _parsed(tmp_path, [(3.0, [("f0_k1.jpg", _ugyldig_bilde(registrert, 4), 70)])])
    summary = _bygg(tmp_path, parsed, registrert["register"])
    with (tmp_path / "ko" / "report_tk_review_queue.csv").open(encoding="utf-8-sig", newline="") as h:
        rad = next(csv.DictReader(h))
    assert rad["near_duplicate_of"] == f"{uk.NAER_PREFIKS}RTK-0005"
    assert summary["ml009_invalid_candidates"]["near_duplicates_flagged"] == 1
    assert rad["final_decision"] == "TKx1" and rad["final_boxes_yolo"] == ""


def test_endret_arkiv_stopper_kobyggingen(registrert, tmp_path):
    OCR.update({"f0_k1.jpg": 3.0})
    parsed = _parsed(tmp_path, [(3.0, [("f0_k1.jpg", _monster(1), 95)])])
    with next((registrert["arkiv"] / "ko" / "images").iterdir()).open("ab") as h:
        h.write(b"x")
    with pytest.raises(CandidateBuildError, match="Arkivet stemmer ikke"):
        _bygg(tmp_path, parsed, registrert["register"])
    assert not (tmp_path / "ko").exists()
