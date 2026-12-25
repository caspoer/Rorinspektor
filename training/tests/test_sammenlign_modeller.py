"""Tester for training/sammenlign_modeller.py med syntetiske data og en falsk modell.

Hver inspeksjonsgruppe har ett bilde med én fasitboks. En modell «treffer» et bilde
når den predikerer samme klasse og boks med høy konfidens, ellers predikerer den
ingenting (eller noe annet, der testen sier det).
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Callable

import pytest

from training import sammenlign_modeller as sm

BOKS = (0.5, 0.5, 0.2, 0.2)
TK, RE = 0, 1


# ---------------------------------------------------------------------------
# Syntetisk frosset datasett
# ---------------------------------------------------------------------------

def les_manifest(rot: Path) -> list[dict[str, str]]:
    with (rot / "split_manifest.csv").open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def skriv_manifest(rot: Path, rader: list[dict[str, str]]) -> None:
    with (rot / "split_manifest.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["image", "split", "group"])
        w.writeheader()
        w.writerows(rader)


def lag_datasett(rot: Path, test: dict[int, int], val: dict[int, int] | None = None,
                 bilder_per_gruppe: int = 1) -> Path:
    """Lag split_manifest.csv, bilder og labels. test/val: klasse -> antall bilder.

    Bildene fordeles på inspeksjonsgrupper med bilder_per_gruppe bilder i hver.
    """
    val = val or {TK: 10, RE: 10}
    rader = []
    for split, antall in (("val", val), ("test", test)):
        (rot / "images" / split).mkdir(parents=True, exist_ok=True)
        (rot / "labels" / split).mkdir(parents=True, exist_ok=True)
        for klasse, n in antall.items():
            for i in range(n):
                stamme = f"{split}_{klasse}_{i:03d}"
                bilde = f"images/{split}/{stamme}.jpg"
                (rot / bilde).write_bytes(f"bilde {stamme}".encode())
                (rot / "labels" / split / f"{stamme}.txt").write_text(
                    f"{klasse} {' '.join(str(v) for v in BOKS)}\n", encoding="utf-8")
                rader.append({"image": bilde, "split": split, "group": f"G-{split}-{klasse}-{i // bilder_per_gruppe:03d}"})
    with (rot / "split_manifest.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["image", "split", "group"])
        w.writeheader()
        w.writerows(rader)
    return rot


def bildeinfo(sti: str) -> tuple[str, int, int]:
    """split, klasse og indeks fra filnavnet."""
    split, klasse, indeks = Path(sti).stem.split("_")
    return split, int(klasse), int(indeks)


# ---------------------------------------------------------------------------
# Falsk YOLO-modell (samme grensesnitt som ultralytics-resultatene bruker)
# ---------------------------------------------------------------------------

class _Tensor(list):
    def detach(self):
        return self

    def cpu(self):
        return self

    def tolist(self):
        return list(self)


class _Bokser:
    def __init__(self, prediksjoner):
        self.xywhn = _Tensor([list(p[2]) for p in prediksjoner])
        self.cls = _Tensor([float(p[0]) for p in prediksjoner])
        self.conf = _Tensor([float(p[1]) for p in prediksjoner])

    def __len__(self):
        return len(self.cls)


class _Resultat:
    def __init__(self, prediksjoner):
        self.boxes = _Bokser(prediksjoner)


RIKTIG_KLASSEKART = {0: "stikkledning", 1: "retningsendring"}  # fp-tk-re-v1


class FalskModell:
    """svar(split, klasse, indeks) -> liste med (klasse, konfidens, boks).

    names etterligner ultralytics: modellens innebygde klassekart.
    """

    def __init__(self, svar: Callable[[str, int, int], list], names=None):
        self.svar = svar
        self.names = RIKTIG_KLASSEKART if names is None else names
        self.kall = 0

    def predict(self, source, conf, verbose, save, stream):
        self.kall += 1
        for sti in source:
            yield _Resultat([p for p in self.svar(*bildeinfo(sti)) if p[1] >= conf])


def treffer(regel: Callable[[str, int, int], bool], konfidens: float = 0.9):
    """Modell som treffer bildene der regel(split, klasse, indeks) er sann."""
    def svar(split, klasse, indeks):
        return [(klasse, konfidens, BOKS)] if regel(split, klasse, indeks) else []
    return svar


def prediker(datasett: Path, ut: Path, navn: str, svar) -> Path:
    vekter = ut.with_suffix(".pt")
    vekter.write_bytes(f"vekter {navn}".encode())
    sm.prediker(datasett, vekter, navn, ut, modellaster=lambda _sti: FalskModell(svar))
    return ut


def andel(n_treff: int, n_totalt: int) -> Callable[[int], bool]:
    """Treff på de første n_treff av n_totalt indeksene."""
    return lambda indeks: indeks < n_treff


# ---------------------------------------------------------------------------
# Tester
# ---------------------------------------------------------------------------

def test_klar_forbedring_gir_erstatt(tmp_path: Path) -> None:
    ds = lag_datasett(tmp_path / "ds", {TK: 30, RE: 30})
    a = prediker(ds, tmp_path / "a.json", "grunnlinje", treffer(lambda s, k, i: i % 5 < 3))   # 60 %
    b = prediker(ds, tmp_path / "b.json", "kandidat", treffer(lambda s, k, i: i % 20 != 0))   # 95 %

    r = sm.sammenlign(ds, a, b, bootstrap=2000)

    assert r["konklusjon"] == sm.ERSTATT
    assert r["datagrunnlag"]["positivePerKlasse"] == {"TK": 30, "RE": 30}
    assert r["grunnlinje"]["test"]["perKlasse"]["TK"]["recall"] == pytest.approx(18 / 30)
    assert r["kandidat"]["test"]["perKlasse"]["RE"]["recall"] == pytest.approx(28 / 30)
    assert r["forskjell"]["makroF1"]["nedre"] > 0
    assert r["forskjell"]["makroF1"]["nedre"] <= r["forskjell"]["makroF1"]["punkt"] <= r["forskjell"]["makroF1"]["ovre"]


def test_lik_modell_gir_null_forskjell_og_ikke_erstatt(tmp_path: Path) -> None:
    ds = lag_datasett(tmp_path / "ds", {TK: 30, RE: 30})
    regel = treffer(lambda s, k, i: i % 3 != 0)
    a = prediker(ds, tmp_path / "a.json", "grunnlinje", regel)
    b = prediker(ds, tmp_path / "b.json", "kandidat", regel)

    r = sm.sammenlign(ds, a, b, bootstrap=2000)

    # Parvis bootstrap: samme grupper for begge modellene i hvert trekk, så hver forskjell er 0.
    assert r["forskjell"]["makroF1"] == {"punkt": 0.0, "nedre": 0.0, "ovre": 0.0}
    assert r["konklusjon"] == sm.IKKE_ERSTATT
    assert not any("samme modellfil" in m for m in r["merknader"])


def test_samme_modellfil_gir_merknad(tmp_path: Path) -> None:
    ds = lag_datasett(tmp_path / "ds", {TK: 30, RE: 30})
    regel = treffer(lambda s, k, i: True)
    a = prediker(ds, tmp_path / "a.json", "x", regel)
    b = prediker(ds, tmp_path / "b.json", "x", regel)  # samme innhold i vektfilen
    r = sm.sammenlign(ds, a, b, bootstrap=1000)
    assert any("samme modellfil" in m for m in r["merknader"])


def test_recallfall_over_marginen_gir_ikke_erstatt(tmp_path: Path) -> None:
    ds = lag_datasett(tmp_path / "ds", {TK: 30, RE: 30})
    # Grunnlinje: TK 15/30, RE 24/30. Kandidat: TK 30/30, RE 21/30 (fall 0,10).
    a = prediker(ds, tmp_path / "a.json", "grunnlinje",
                 treffer(lambda s, k, i: i < (15 if k == TK else 24) or s == "val"))
    b = prediker(ds, tmp_path / "b.json", "kandidat",
                 treffer(lambda s, k, i: i < (30 if k == TK else 21) or s == "val"))

    r = sm.sammenlign(ds, a, b, bootstrap=2000)

    assert r["forskjell"]["makroF1"]["punkt"] > 0
    assert r["forskjell"]["recall"]["RE"]["punkt"] == pytest.approx(-0.10)
    assert r["konklusjon"] == sm.IKKE_ERSTATT
    assert any("Recall for RE" in b for b in r["begrunnelse"])


def test_recallfall_paa_noyaktig_marginen_er_lov(tmp_path: Path) -> None:
    ds = lag_datasett(tmp_path / "ds", {TK: 40, RE: 40})
    # RE: 32/40 = 0,80 -> 30/40 = 0,75. Flyttall gir -0,05000000000000004.
    a = prediker(ds, tmp_path / "a.json", "grunnlinje",
                 treffer(lambda s, k, i: i < (20 if k == TK else 32) or s == "val"))
    b = prediker(ds, tmp_path / "b.json", "kandidat",
                 treffer(lambda s, k, i: i < (40 if k == TK else 30) or s == "val"))

    r = sm.sammenlign(ds, a, b, bootstrap=2000)

    assert 30 / 40 - 32 / 40 < -0.05  # flyttall: fallet ser større ut enn marginen
    assert not any("Recall for RE" in b for b in r["begrunnelse"])
    assert r["konklusjon"] == sm.ERSTATT


def test_for_faa_positive_gir_ikke_konkluderbar(tmp_path: Path) -> None:
    ds = lag_datasett(tmp_path / "ds", {TK: 24, RE: 30})
    a = prediker(ds, tmp_path / "a.json", "grunnlinje", treffer(lambda s, k, i: i % 2 == 0))
    b = prediker(ds, tmp_path / "b.json", "kandidat", treffer(lambda s, k, i: True))

    r = sm.sammenlign(ds, a, b, bootstrap=1000)

    assert r["konklusjon"] == sm.IKKE_KONKLUDERBAR
    assert r["datagrunnlag"]["tilstrekkelig"] is False
    assert r["datagrunnlag"]["mangler"] == ["TK: 24 positive i test, krav 25"]


def test_nok_positive_fra_for_faa_inspeksjoner_gir_ikke_konkluderbar(tmp_path: Path) -> None:
    # 30 positive per klasse, men fra 6 inspeksjoner (5 bilder i hver). Standardkravet er 10.
    ds = lag_datasett(tmp_path / "ds", {TK: 30, RE: 30}, bilder_per_gruppe=5)
    a = prediker(ds, tmp_path / "a.json", "grunnlinje", treffer(lambda s, k, i: i % 2 == 0))
    b = prediker(ds, tmp_path / "b.json", "kandidat", treffer(lambda s, k, i: True))

    r = sm.sammenlign(ds, a, b, bootstrap=1000)

    assert r["datagrunnlag"]["positivePerKlasse"] == {"TK": 30, "RE": 30}
    assert r["datagrunnlag"]["inspeksjonerMedPositivePerKlasse"] == {"TK": 6, "RE": 6}
    assert r["konklusjon"] == sm.IKKE_KONKLUDERBAR
    assert r["datagrunnlag"]["mangler"] == [
        "TK: 6 inspeksjoner med positive, krav 10",
        "RE: 6 inspeksjoner med positive, krav 10",
    ]


def test_ti_inspeksjoner_er_nok(tmp_path: Path) -> None:
    ds = lag_datasett(tmp_path / "ds", {TK: 30, RE: 30}, bilder_per_gruppe=3)
    a = prediker(ds, tmp_path / "a.json", "grunnlinje", treffer(lambda s, k, i: i % 2 == 0))
    b = prediker(ds, tmp_path / "b.json", "kandidat", treffer(lambda s, k, i: True))

    r = sm.sammenlign(ds, a, b, bootstrap=1000)

    assert r["datagrunnlag"]["inspeksjonerMedPositivePerKlasse"] == {"TK": 10, "RE": 10}
    assert r["datagrunnlag"]["tilstrekkelig"] is True


def test_min_inspeksjoner_kan_kreves(tmp_path: Path) -> None:
    ds = lag_datasett(tmp_path / "ds", {TK: 30, RE: 30})
    a = prediker(ds, tmp_path / "a.json", "grunnlinje", treffer(lambda s, k, i: i % 2 == 0))
    b = prediker(ds, tmp_path / "b.json", "kandidat", treffer(lambda s, k, i: True))

    r = sm.sammenlign(ds, a, b, min_inspeksjoner=31, bootstrap=1000)

    assert r["konklusjon"] == sm.IKKE_KONKLUDERBAR
    assert "TK: 30 inspeksjoner med positive, krav 31" in r["datagrunnlag"]["mangler"]


def test_endret_label_etter_prediksjon_stopper_sammenligningen(tmp_path: Path) -> None:
    ds = lag_datasett(tmp_path / "ds", {TK: 30, RE: 30})
    a = prediker(ds, tmp_path / "a.json", "grunnlinje", treffer(lambda s, k, i: True))
    b = prediker(ds, tmp_path / "b.json", "kandidat", treffer(lambda s, k, i: True))
    (ds / "labels" / "test" / "test_0_000.txt").write_text("0 0.4 0.5 0.2 0.2\n", encoding="utf-8")

    with pytest.raises(sm.Inndatafeil, match="andre evalueringsdata"):
        sm.sammenlign(ds, a, b, bootstrap=1000)
    assert sm.main(["sammenlign", "--datasett", str(ds), "--grunnlinje", str(a),
                    "--kandidat", str(b), "--bootstrap", "1000"]) == 2


def test_terskel_velges_bare_paa_validering(tmp_path: Path) -> None:
    ds = lag_datasett(tmp_path / "ds", {TK: 30, RE: 30})
    a = prediker(ds, tmp_path / "a.json", "grunnlinje", treffer(lambda s, k, i: True, konfidens=0.7))
    b = prediker(ds, tmp_path / "b.json", "kandidat", treffer(lambda s, k, i: True, konfidens=0.7))
    for_endring = sm.sammenlign(ds, a, b, bootstrap=1000)["kandidat"]["valideringsterskel"]

    # Senk konfidensen bare i testsettet. Terskelen skal ikke flytte seg, og treffene
    # under terskelen skal telles som bom.
    data = json.loads(b.read_text(encoding="utf-8"))
    for liste in data["prediksjoner"]["test"].values():
        for p in liste:
            p["confidence"] = 0.3
    b.write_text(json.dumps(data), encoding="utf-8")
    r = sm.sammenlign(ds, a, b, bootstrap=1000)

    assert for_endring == pytest.approx(0.7)
    assert r["kandidat"]["valideringsterskel"] == pytest.approx(0.7)
    assert r["kandidat"]["test"]["perKlasse"]["TK"]["recall"] == 0.0


def test_tallene_er_de_samme_som_i_kandidatevalueringen(tmp_path: Path) -> None:
    ds = lag_datasett(tmp_path / "ds", {TK: 30, RE: 30})
    a = prediker(ds, tmp_path / "a.json", "grunnlinje", treffer(lambda s, k, i: i % 4 != 0))
    b = prediker(ds, tmp_path / "b.json", "kandidat", treffer(lambda s, k, i: i % 7 != 0))

    r = sm.sammenlign(ds, a, b, bootstrap=1000)

    t = sm.les_taksonomi(sm.STANDARD_TAKSONOMI)
    poster = sm.last_evalueringsdata(ds, t["klassekart"])
    data = json.loads(b.read_text(encoding="utf-8"))
    terskel = sm.ce.select_validation_threshold(poster["val"], data["prediksjoner"]["val"], t["klassekart"]).threshold
    fasit = sm.ce.evaluate_at_threshold(poster["test"], data["prediksjoner"]["test"], terskel, t["klassekart"])
    assert r["kandidat"]["test"]["makroF1"] == pytest.approx(fasit["macro_f1"])
    assert r["kandidat"]["test"]["perKlasse"]["TK"]["tp"] == fasit["per_class"][TK]["tp"]
    assert r["kandidat"]["test"]["perKlasse"]["RE"]["fn"] == fasit["per_class"][RE]["fn"]


def test_fp_aggregat_teller_forveksling_tk_re_som_treff(tmp_path: Path) -> None:
    ds = lag_datasett(tmp_path / "ds", {TK: 30, RE: 30})

    def forveksler(split, klasse, indeks):
        # Kandidaten kaller hvert TK i test for RE, på riktig sted.
        if split == "test" and klasse == TK:
            return [(RE, 0.9, BOKS)]
        return [(klasse, 0.9, BOKS)]

    a = prediker(ds, tmp_path / "a.json", "grunnlinje", treffer(lambda s, k, i: True))
    b = prediker(ds, tmp_path / "b.json", "kandidat", forveksler)

    r = sm.sammenlign(ds, a, b, bootstrap=1000)

    tk = r["kandidat"]["test"]["perKlasse"]["TK"]
    re_ = r["kandidat"]["test"]["perKlasse"]["RE"]
    assert (tk["tp"], tk["fn"]) == (0, 30)
    assert (re_["tp"], re_["fp"]) == (30, 30)
    assert r["kandidat"]["test"]["fpAggregat"]["tp"] == 60
    assert r["kandidat"]["test"]["fpAggregat"]["fp"] == 0
    assert r["konklusjon"] == sm.IKKE_ERSTATT


def test_bootstrap_er_deterministisk_med_samme_fro(tmp_path: Path) -> None:
    ds = lag_datasett(tmp_path / "ds", {TK: 30, RE: 30})
    a = prediker(ds, tmp_path / "a.json", "grunnlinje", treffer(lambda s, k, i: i % 3 != 0))
    b = prediker(ds, tmp_path / "b.json", "kandidat", treffer(lambda s, k, i: i % 5 != 0))

    r1 = sm.sammenlign(ds, a, b, bootstrap=2000, fro=7)
    r2 = sm.sammenlign(ds, a, b, bootstrap=2000, fro=7)
    r3 = sm.sammenlign(ds, a, b, bootstrap=2000, fro=8)

    assert r1["forskjell"] == r2["forskjell"]
    assert r1["forskjell"]["makroF1"]["punkt"] == r3["forskjell"]["makroF1"]["punkt"]


def test_main_skriver_rapport_og_gir_riktig_avslutningskode(tmp_path: Path, capsys) -> None:
    ds = lag_datasett(tmp_path / "ds", {TK: 30, RE: 30})
    a = prediker(ds, tmp_path / "a.json", "grunnlinje", treffer(lambda s, k, i: i % 5 < 3))
    b = prediker(ds, tmp_path / "b.json", "kandidat", treffer(lambda s, k, i: True))
    ut = tmp_path / "rapport" / "sammenligning.json"
    argv = ["sammenlign", "--datasett", str(ds), "--grunnlinje", str(a), "--kandidat", str(b),
            "--ut", str(ut), "--bootstrap", "1000"]

    assert sm.main(argv) == 0
    rapport = json.loads(ut.read_text(encoding="utf-8"))
    assert rapport["konklusjon"] == sm.ERSTATT
    assert rapport["kriterier"]["minPositivePerKlasse"] == 25
    assert rapport["kriterier"]["minInspeksjonerPerKlasse"] == 10
    assert rapport["kriterier"]["maksRecallfall"] == 0.05
    utskrift = capsys.readouterr().out
    assert "Konklusjon: erstatt" in utskrift
    assert str(tmp_path) not in utskrift  # ingen stier i sammendraget

    assert sm.main(argv) == 2  # rapportfilen finnes allerede og overskrives ikke


def test_prediker_overskriver_ikke_og_lagrer_modellens_sha256(tmp_path: Path) -> None:
    ds = lag_datasett(tmp_path / "ds", {TK: 2, RE: 2}, val={TK: 2, RE: 2})
    ut = prediker(ds, tmp_path / "a.json", "grunnlinje", treffer(lambda s, k, i: True))
    data = json.loads(ut.read_text(encoding="utf-8"))

    assert data["modell"]["fil"] == "a.pt"
    assert len(data["modell"]["sha256"]) == 64
    assert data["evalueringsfingeravtrykk"].startswith("sha256:")
    assert data["antallBilder"] == {"val": 4, "test": 4}
    with pytest.raises(sm.Inndatafeil, match="finnes allerede"):
        sm.prediker(ds, tmp_path / "a.pt", "grunnlinje", ut, modellaster=lambda _s: FalskModell(lambda *x: []))


@pytest.mark.parametrize("names, grunn", [
    ({0: "FP_Fornyingspunkt"}, "énklassemodell fra build_fp_dataset_v1.py"),
    ({0: "retningsendring", 1: "stikkledning"}, "byttet rekkefølge"),
    ({0: "stikkledning", 1: "retningsendring", 2: "rorbrudd"}, "ekstra klasse"),
    (None, "mangler names"),
])
def test_prediker_avviser_modell_med_annet_klassekart(tmp_path: Path, names, grunn) -> None:
    ds = lag_datasett(tmp_path / "ds", {TK: 2, RE: 2}, val={TK: 2, RE: 2})
    vekter = tmp_path / "a.pt"
    vekter.write_bytes(b"vekter")
    ut = tmp_path / "a.json"
    modell = FalskModell(treffer(lambda s, k, i: True))
    if names is None:
        del modell.names
    else:
        modell.names = names

    with pytest.raises(sm.Inndatafeil, match="innebygde klassekart"):
        sm.prediker(ds, vekter, "grunnlinje", ut, modellaster=lambda _s: modell)

    assert modell.kall == 0, grunn  # avvist før prediksjon
    assert not ut.exists(), grunn


def test_prediker_godtar_klassekart_som_liste_og_lagrer_det(tmp_path: Path) -> None:
    ds = lag_datasett(tmp_path / "ds", {TK: 2, RE: 2}, val={TK: 2, RE: 2})
    vekter = tmp_path / "a.pt"
    vekter.write_bytes(b"vekter")
    ut = tmp_path / "a.json"
    modell = FalskModell(treffer(lambda s, k, i: True), names=["stikkledning", "retningsendring"])

    sm.prediker(ds, vekter, "grunnlinje", ut, modellaster=lambda _s: modell)

    data = json.loads(ut.read_text(encoding="utf-8"))
    assert data["modell"]["klassekart"] == {"0": "stikkledning", "1": "retningsendring"}


@pytest.mark.parametrize("modellkart, melding", [
    (None, "mangler modellens innebygde klassekart"),
    ({"0": "FP_Fornyingspunkt"}, "modellens innebygde klassekart stemmer ikke"),
])
def test_sammenlign_avviser_prediksjoner_uten_kontrollert_modellkart(tmp_path: Path, modellkart, melding) -> None:
    ds = lag_datasett(tmp_path / "ds", {TK: 30, RE: 30})
    a = prediker(ds, tmp_path / "a.json", "grunnlinje", treffer(lambda s, k, i: True))
    b = prediker(ds, tmp_path / "b.json", "kandidat", treffer(lambda s, k, i: True))
    data = json.loads(b.read_text(encoding="utf-8"))
    if modellkart is None:
        del data["modell"]["klassekart"]
    else:
        data["modell"]["klassekart"] = modellkart
    b.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(sm.Inndatafeil, match=melding):
        sm.sammenlign(ds, a, b, bootstrap=1000)


def _lekk_val_til_test(rader: list[dict[str, str]]) -> None:
    """Første testbilde får samme gruppe som første valbilde."""
    val = next(r for r in rader if r["split"] == "val")
    next(r for r in rader if r["split"] == "test")["group"] = val["group"]


def _lekk_train_til_test(rader: list[dict[str, str]]) -> None:
    """Et treningsbilde fra samme inspeksjon som første testbilde."""
    test = next(r for r in rader if r["split"] == "test")
    rader.append({"image": "images/train/x.jpg", "split": "train", "group": test["group"]})


def _fjern_gruppe(rader: list[dict[str, str]]) -> None:
    next(r for r in rader if r["split"] == "test")["group"] = " "


@pytest.mark.parametrize("endring, melding", [
    (_lekk_val_til_test, "gruppelekkasje: 1 av \\d+ inspeksjonsgrupper .*1 i test\\+val"),
    (_lekk_train_til_test, "gruppelekkasje: 1 av \\d+ inspeksjonsgrupper .*1 i test\\+train"),
    (_fjern_gruppe, "uten inspeksjonsgruppe \\(1 i test\\)"),
])
def test_prediker_avviser_manifest_med_gruppelekkasje(tmp_path: Path, endring, melding) -> None:
    ds = lag_datasett(tmp_path / "ds", {TK: 2, RE: 2}, val={TK: 2, RE: 2})
    rader = les_manifest(ds)
    endring(rader)
    skriv_manifest(ds, rader)
    vekter = tmp_path / "a.pt"
    vekter.write_bytes(b"vekter")
    modell = FalskModell(treffer(lambda s, k, i: True))

    with pytest.raises(sm.Inndatafeil, match=melding) as feil:
        sm.prediker(ds, vekter, "grunnlinje", tmp_path / "a.json", modellaster=lambda _s: modell)

    assert "G-" not in str(feil.value)  # gruppenavn skrives ikke ut
    assert modell.kall == 0
    assert not (tmp_path / "a.json").exists()


def test_sammenlign_avviser_gruppelekkasje_etter_prediksjon(tmp_path: Path) -> None:
    ds = lag_datasett(tmp_path / "ds", {TK: 30, RE: 30})
    a = prediker(ds, tmp_path / "a.json", "grunnlinje", treffer(lambda s, k, i: True))
    b = prediker(ds, tmp_path / "b.json", "kandidat", treffer(lambda s, k, i: True))
    rader = les_manifest(ds)
    _lekk_val_til_test(rader)
    skriv_manifest(ds, rader)

    with pytest.raises(sm.Inndatafeil, match="gruppelekkasje"):
        sm.sammenlign(ds, a, b, bootstrap=1000)


def test_samme_gruppe_innen_en_split_er_lov(tmp_path: Path) -> None:
    ds = lag_datasett(tmp_path / "ds", {TK: 4, RE: 4}, val={TK: 4, RE: 4}, bilder_per_gruppe=4)
    rader = les_manifest(ds)
    rader.append({"image": "images/train/x.jpg", "split": "train", "group": "G-train-annen"})
    skriv_manifest(ds, rader)

    poster = sm.last_evalueringsdata(ds, {0: "stikkledning", 1: "retningsendring"})

    assert len({p["group"] for p in poster["test"]}) == 2


def test_prediksjoner_som_mangler_bilder_avvises(tmp_path: Path) -> None:
    ds = lag_datasett(tmp_path / "ds", {TK: 30, RE: 30})
    a = prediker(ds, tmp_path / "a.json", "grunnlinje", treffer(lambda s, k, i: True))
    b = prediker(ds, tmp_path / "b.json", "kandidat", treffer(lambda s, k, i: True))
    data = json.loads(b.read_text(encoding="utf-8"))
    data["prediksjoner"]["test"].pop(sorted(data["prediksjoner"]["test"])[0])
    b.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(sm.Inndatafeil, match="1 mangler"):
        sm.sammenlign(ds, a, b, bootstrap=1000)


def test_ugyldige_kriterier_avvises(tmp_path: Path) -> None:
    ds = lag_datasett(tmp_path / "ds", {TK: 2, RE: 2}, val={TK: 2, RE: 2})
    a = prediker(ds, tmp_path / "a.json", "grunnlinje", treffer(lambda s, k, i: True))
    with pytest.raises(sm.Inndatafeil, match="bootstrap"):
        sm.sammenlign(ds, a, a, bootstrap=10)
    with pytest.raises(sm.Inndatafeil, match="maks-recallfall"):
        sm.sammenlign(ds, a, a, maks_recallfall=1.5, bootstrap=1000)
