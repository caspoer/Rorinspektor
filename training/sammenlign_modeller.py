"""Sammenlign to detektorer parvis på samme frosne testsett (Fase 3, steg 4, 5 og 7).

To kommandoer:

  prediker    Kjører én YOLO-modell på val- og testsettet i et frosset datasett og
              lagrer alle prediksjoner over den diagnostiske terskelen, sammen med
              modellens SHA-256 og et fingeravtrykk av evalueringsdataene.
              Krever ultralytics og modellvekter (kjøres på PC-en med data).

  sammenlign  Leser prediksjonene for grunnlinje og kandidat, velger terskel for hver
              modell bare på valideringssettet (samme regel som
              server/candidate_evaluation.py), evaluerer testsettet, og regner et
              parvis bootstrap-intervall over inspeksjonsgrupper. Konklusjonen følger
              kriteriene i .codex_review/FASE3_MODELLTRENING_OG_EVALUERING_PLAN_20261217.md:

                erstatt            makro-F1 er høyere, nedre grense for forskjellen er
                                   over 0, og ingen klasse har mistet mer recall enn
                                   marginen
                ikke_erstatt       ett av kravene over er ikke oppfylt
                ikke_konkluderbar  testsettet har færre enn 25 positive, eller positive fra
                                   færre enn 10 inspeksjoner, i en klasse

              Verktøyet aktiverer ingen modell. Aktivering krever fortsatt de fire
              godkjenningene i appen.

Matching, terskelvalg og per-klasse-tall gjenbrukes fra server/candidate_evaluation.py,
så tallene er de samme som i kandidatevalueringen.

Testsettets tall herfra skal ikke brukes til å justere modeller eller terskler. Da
slutter testsettet å være uavhengig.

Eksempel (Windows):

  python training\\sammenlign_modeller.py prediker --datasett <frosset datasett> ^
      --vekter <aktiv modell>.pt --navn grunnlinje --ut <utmappe>\\pred_grunnlinje.json
  python training\\sammenlign_modeller.py prediker --datasett <frosset datasett> ^
      --vekter <kandidat>.pt --navn kandidat --ut <utmappe>\\pred_kandidat.json
  python training\\sammenlign_modeller.py sammenlign --datasett <frosset datasett> ^
      --grunnlinje <utmappe>\\pred_grunnlinje.json --kandidat <utmappe>\\pred_kandidat.json ^
      --ut <utmappe>\\sammenligning.json

Avslutningskode for sammenlign: 0 erstatt, 1 ikke_erstatt, 3 ikke_konkluderbar,
2 feil i inndata.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
import sys
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "server"))

import candidate_evaluation as ce  # noqa: E402  (server/candidate_evaluation.py)
from inference_contract import InferenceContractError, validate_model_names  # noqa: E402

SCHEMA_VERSION = 1
TAKSONOMIFIL = REPO_ROOT / "server" / "dataset_taxonomies.json"
STANDARD_TAKSONOMI = "fp-tk-re-v1"
EVALUERINGSSPLITTER = ("val", "test")

# Vedtatt av Casper 17.12.2026 (Fase 3-planen, avsnitt 6).
STANDARD_MIN_POSITIVE = 25
STANDARD_MIN_INSPEKSJONER = 10
STANDARD_MAKS_RECALLFALL = 0.05
STANDARD_BOOTSTRAP = 10_000
STANDARD_FRO = 20261217
STANDARD_KONFIDENS = 0.95

# Flyttall: 0,75 - 0,80 er -0,05000000000000004. Et fall på nøyaktig marginen er lov.
_TOLERANSE = 1e-9

ERSTATT = "erstatt"
IKKE_ERSTATT = "ikke_erstatt"
IKKE_KONKLUDERBAR = "ikke_konkluderbar"
AVSLUTNINGSKODE = {ERSTATT: 0, IKKE_ERSTATT: 1, IKKE_KONKLUDERBAR: 3}


class Inndatafeil(ValueError):
    """Inndata kan ikke sammenlignes. Ingen konklusjon er mulig."""


# ---------------------------------------------------------------------------
# Taksonomi og fingeravtrykk
# ---------------------------------------------------------------------------

def les_taksonomi(navn: str, fil: Path = TAKSONOMIFIL) -> dict[str, Any]:
    """Klassekart, evalueringsnøkler og FP-aggregat for én taksonomi."""
    data = json.loads(fil.read_text(encoding="utf-8"))
    taksonomier = data.get("taxonomies") or {}
    if navn not in taksonomier:
        raise Inndatafeil(f"ukjent taksonomi {navn!r}; kjente: {', '.join(sorted(taksonomier))}")
    t = taksonomier[navn]
    klassekart = {int(k): str(v) for k, v in (t.get("classMap") or {}).items()}
    if sorted(klassekart) != list(range(len(klassekart))) or not klassekart:
        raise Inndatafeil(f"taksonomien {navn} har ikke sammenhengende klasse-ID-er fra 0")
    nokler = {str(k): str(v) for k, v in (t.get("evaluationKeyByClass") or {}).items()}
    for klasse in klassekart.values():
        if not nokler.get(klasse):
            raise Inndatafeil(f"evalueringsnøkkel mangler for {klasse} i {navn}")
    fp = [str(k) for k in ((t.get("operationalAggregates") or {}).get("FP") or [])]
    return {"navn": navn, "klassekart": klassekart, "nokler": nokler, "fp": fp}


def _sha256_fil(sti: Path) -> str:
    h = hashlib.sha256()
    with sti.open("rb") as f:
        for blokk in iter(lambda: f.read(1 << 20), b""):
            h.update(blokk)
    return h.hexdigest()


def kontroller_gruppelekkasje(datasett: Path) -> None:
    """Avvis manifest der en inspeksjonsgruppe står i mer enn én split.

    Testsettet er bare uavhengig hvis ingen inspeksjon også finnes i train eller val.
    server/dataset_preparation.py sjekker dette når datasettet bygges, men verktøyet
    kan få et manifest fra andre steder, så kontrollen gjøres her også. Hele manifestet
    leses, også train. Gruppenavn skrives ikke ut, fordi de kan inneholde adresser.
    """
    try:
        with (datasett / "split_manifest.csv").open(newline="", encoding="utf-8") as f:
            rader = list(csv.DictReader(f))
    except (OSError, csv.Error, UnicodeDecodeError) as exc:
        raise Inndatafeil(f"split_manifest.csv kan ikke leses: {exc}") from exc
    splitter_per_gruppe: dict[str, set[str]] = {}
    uten_gruppe: dict[str, int] = {}
    for rad in rader:
        split = str(rad.get("split") or "").strip()
        gruppe = str(rad.get("group") or "").strip()
        if not gruppe:
            uten_gruppe[split or "(tom)"] = uten_gruppe.get(split or "(tom)", 0) + 1
            continue
        splitter_per_gruppe.setdefault(gruppe, set()).add(split)
    if uten_gruppe:
        antall = ", ".join(f"{n} i {s}" for s, n in sorted(uten_gruppe.items()))
        raise Inndatafeil(
            f"split_manifest.csv har bilder uten inspeksjonsgruppe ({antall}). Uten gruppe kan "
            "lekkasje mellom splittene ikke utelukkes.")
    delte = [splitter for splitter in splitter_per_gruppe.values() if len(splitter) > 1]
    if delte:
        par: dict[str, int] = {}
        for splitter in delte:
            navn = "+".join(sorted(splitter))
            par[navn] = par.get(navn, 0) + 1
        fordeling = ", ".join(f"{n} i {navn}" for navn, n in sorted(par.items()))
        raise Inndatafeil(
            f"gruppelekkasje: {len(delte)} av {len(splitter_per_gruppe)} inspeksjonsgrupper står i mer enn én "
            f"split ({fordeling}). "
            "Testresultatet er da ikke uavhengig. Bygg splitten på nytt per inspeksjon.")


def last_evalueringsdata(datasett: Path, klassekart: Mapping[int, str]) -> dict[str, list[dict[str, Any]]]:
    """Val- og testpostene, lest med samme funksjon som kandidatevalueringen.

    Avviser datasett der en inspeksjonsgruppe står i mer enn én split.
    """
    try:
        poster = {split: ce.load_split_records(datasett, split, klassekart) for split in EVALUERINGSSPLITTER}
    except ce.CandidateEvaluationError as exc:
        raise Inndatafeil(f"datasettet kan ikke leses: {exc}") from exc
    kontroller_gruppelekkasje(datasett)
    return poster


def evalueringsfingeravtrykk(datasett: Path, poster: Mapping[str, Sequence[Mapping[str, Any]]]) -> str:
    """SHA-256 over split_manifest.csv og hvert val/test-bilde med fasitlabel.

    Endres et bilde, en label eller splitten etter at prediksjonene er laget, stemmer
    ikke fingeravtrykket lenger, og sammenligningen stopper.
    """
    h = hashlib.sha256()
    h.update(b"split_manifest.csv\0")
    h.update(_sha256_fil(datasett / "split_manifest.csv").encode())
    for split in EVALUERINGSSPLITTER:
        for post in sorted(poster[split], key=lambda p: p["image_id"]):
            bilde = Path(post["image_path"])
            label = datasett / "labels" / split / f"{Path(post['image_id']).stem}.txt"
            for del_ in (split, post["image_id"], post["group"], _sha256_fil(bilde), _sha256_fil(label)):
                h.update(str(del_).encode("utf-8"))
                h.update(b"\0")
    return "sha256:" + h.hexdigest()


# ---------------------------------------------------------------------------
# prediker
# ---------------------------------------------------------------------------

def _last_yolo(vekter: Path) -> Any:
    try:
        from ultralytics import YOLO
    except ModuleNotFoundError as exc:
        raise Inndatafeil("ultralytics mangler. Kjør prediker i miljøet der YOLO er installert.") from exc
    return YOLO(str(vekter))


def _vis_klassekart(names: Any) -> str:
    """Klassekartet slik modellen oppgir det, for feilmeldinger."""
    if isinstance(names, Mapping):
        return repr(dict(names))
    if isinstance(names, (list, tuple)):
        return repr(dict(enumerate(names)))
    return repr(names)


def kontroller_modellens_klassekart(modell: Any, t: Mapping[str, Any]) -> dict[int, str]:
    """Krev at modellens innebygde klassekart er nøyaktig taksonomiens.

    Bruker samme strenge kontroll som serveren (server/inference_contract.py). Det finnes
    ingen godkjent aliasliste, så en modell med andre klassenavn eller en annen
    klasserekkefølge avvises. Ellers ville klasse-ID-ene blitt tolket med feil
    betydning, for eksempel FP_Fornyingspunkt som TK.
    """
    names = getattr(modell, "names", None)
    try:
        validate_model_names(names, dict(t["klassekart"]))
    except InferenceContractError as exc:
        raise Inndatafeil(
            f"modellens innebygde klassekart {_vis_klassekart(names)} stemmer ikke med "
            f"{t['navn']} {dict(t['klassekart'])!r} ({exc}). Modellen kan ikke sammenlignes "
            "på denne taksonomien uten at klassekartet er avklart.") from exc
    return dict(t["klassekart"])


def prediker(
    datasett: Path,
    vekter: Path,
    navn: str,
    ut: Path,
    taksonomi: str = STANDARD_TAKSONOMI,
    modellaster: Callable[[Path], Any] = _last_yolo,
) -> dict[str, Any]:
    """Lagre prediksjonene til én modell på val og test."""
    if not navn.strip():
        raise Inndatafeil("--navn kan ikke være tomt")
    if not vekter.is_file():
        raise Inndatafeil(f"fant ikke modellvektene: {vekter.name}")
    if ut.exists():
        raise Inndatafeil(f"{ut.name} finnes allerede; velg en ny fil, så eldre prediksjoner ikke overskrives")
    t = les_taksonomi(taksonomi)
    poster = last_evalueringsdata(datasett, t["klassekart"])
    fingeravtrykk = evalueringsfingeravtrykk(datasett, poster)
    modell = modellaster(vekter)
    modellens_klassekart = kontroller_modellens_klassekart(modell, t)
    prediksjoner = {}
    for split in EVALUERINGSSPLITTER:
        try:
            prediksjoner[split] = ce.predict_records(modell, poster[split], t["klassekart"], ce.DIAGNOSTIC_THRESHOLD)
        except ce.CandidateEvaluationError as exc:
            raise Inndatafeil(f"prediksjon på {split} feilet: {exc}") from exc
    resultat = {
        "schemaVersion": SCHEMA_VERSION,
        "verktoy": "training/sammenlign_modeller.py",
        "navn": navn.strip(),
        "modell": {
            "fil": vekter.name,
            "sha256": _sha256_fil(vekter),
            "klassekart": {str(k): v for k, v in sorted(modellens_klassekart.items())},
        },
        "taksonomi": taksonomi,
        "klassekart": {str(k): v for k, v in sorted(t["klassekart"].items())},
        "evalueringsfingeravtrykk": fingeravtrykk,
        "diagnostiskTerskel": ce.DIAGNOSTIC_THRESHOLD,
        "antallBilder": {split: len(poster[split]) for split in EVALUERINGSSPLITTER},
        "prediksjoner": prediksjoner,
    }
    ut.parent.mkdir(parents=True, exist_ok=True)
    ut.write_text(json.dumps(resultat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return resultat


# ---------------------------------------------------------------------------
# sammenlign
# ---------------------------------------------------------------------------

def _les_prediksjoner(fil: Path) -> dict[str, Any]:
    try:
        data = json.loads(fil.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise Inndatafeil(f"kan ikke lese {fil.name}: {exc}") from exc
    if data.get("schemaVersion") != SCHEMA_VERSION:
        raise Inndatafeil(f"{fil.name}: ukjent schemaVersion {data.get('schemaVersion')!r}")
    for felt in ("navn", "modell", "taksonomi", "klassekart", "evalueringsfingeravtrykk", "prediksjoner"):
        if felt not in data:
            raise Inndatafeil(f"{fil.name}: feltet {felt} mangler")
    return data


def _kontroller_prediksjoner(
    data: Mapping[str, Any],
    rolle: str,
    t: Mapping[str, Any],
    fingeravtrykk: str,
    poster: Mapping[str, Sequence[Mapping[str, Any]]],
) -> None:
    if data["taksonomi"] != t["navn"]:
        raise Inndatafeil(f"{rolle}: taksonomien er {data['taksonomi']}, ikke {t['navn']}")
    if {int(k): v for k, v in data["klassekart"].items()} != dict(t["klassekart"]):
        raise Inndatafeil(f"{rolle}: klassekartet stemmer ikke med {t['navn']}")
    modellkart = data["modell"].get("klassekart") if isinstance(data["modell"], Mapping) else None
    if not isinstance(modellkart, Mapping):
        raise Inndatafeil(
            f"{rolle}: prediksjonene mangler modellens innebygde klassekart, så det er ikke "
            "kontrollert. Kjør prediker på nytt.")
    if {int(k): v for k, v in modellkart.items()} != dict(t["klassekart"]):
        raise Inndatafeil(f"{rolle}: modellens innebygde klassekart stemmer ikke med {t['navn']}")
    if data["evalueringsfingeravtrykk"] != fingeravtrykk:
        raise Inndatafeil(
            f"{rolle}: prediksjonene er laget på andre evalueringsdata enn datasettet nå "
            "(bilde, label eller split er endret). Kjør prediker på nytt.")
    for split in EVALUERINGSSPLITTER:
        forventet = {p["image_id"] for p in poster[split]}
        faktisk = set((data["prediksjoner"].get(split) or {}).keys())
        if forventet != faktisk:
            raise Inndatafeil(
                f"{rolle}: prediksjonene for {split} dekker ikke de samme bildene "
                f"({len(faktisk - forventet)} ekstra, {len(forventet - faktisk)} mangler)")


def _telling_per_gruppe(evaluering: Mapping[str, Any], klasser: Sequence[int]) -> dict[str, dict[int, list[int]]]:
    """TP, FP og FN per inspeksjonsgruppe og klasse, fra evaluate_at_threshold."""
    per_gruppe: dict[str, dict[int, list[int]]] = {}
    for bilde in evaluering["images"]:
        g = per_gruppe.setdefault(bilde["group"], {k: [0, 0, 0] for k in klasser})
        for sann, _pred, _iou in bilde["matches"]:
            g[bilde["ground_truth"][sann]["class_id"]][0] += 1
        for pred in bilde["unmatched_predictions"]:
            g[bilde["predictions"][pred]["class_id"]][1] += 1
        for sann in bilde["unmatched_truth"]:
            g[bilde["ground_truth"][sann]["class_id"]][2] += 1
    return per_gruppe


def _mal(tp: int, fp: int, fn: int) -> dict[str, float]:
    """Samme formler som evaluate_at_threshold (0 når nevneren er 0)."""
    presisjon = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * presisjon * recall / (presisjon + recall) if presisjon + recall else 0.0
    return {"presisjon": presisjon, "recall": recall, "f1": f1}


def _summer(per_gruppe: Mapping[str, Mapping[int, Sequence[int]]], grupper: Sequence[str], klasser: Sequence[int]) -> dict[int, list[int]]:
    total = {k: [0, 0, 0] for k in klasser}
    for g in grupper:
        for k in klasser:
            tp, fp, fn = per_gruppe[g][k]
            total[k][0] += tp
            total[k][1] += fp
            total[k][2] += fn
    return total


def _makro_f1(total: Mapping[int, Sequence[int]]) -> float:
    return sum(_mal(*total[k])["f1"] for k in total) / len(total)


def _persentilintervall(verdier: list[float], konfidens: float) -> tuple[float, float]:
    verdier = sorted(verdier)
    n = len(verdier)
    alfa = 1.0 - konfidens
    nedre = verdier[max(0, math.floor(alfa / 2 * n))]
    ovre = verdier[min(n - 1, math.ceil((1 - alfa / 2) * n) - 1)]
    return nedre, ovre


def _fp_aggregat(
    poster: Sequence[Mapping[str, Any]],
    prediksjoner: Mapping[str, Sequence[Mapping[str, Any]]],
    terskel: float,
    t: Mapping[str, Any],
) -> dict[str, Any] | None:
    """FP = TK ∪ RE, klasseuavhengig matching. Til informasjon; inngår ikke i konklusjonen."""
    navn_til_id = {v: k for k, v in t["klassekart"].items()}
    fp_ider = {navn_til_id[n] for n in t["fp"] if n in navn_til_id}
    if not fp_ider:
        return None

    def til_fp(boks: Mapping[str, Any]) -> dict[str, Any] | None:
        return {**boks, "class_id": 0} if boks["class_id"] in fp_ider else None

    nye_poster = [
        {**p, "ground_truth": [b for b in map(til_fp, p["ground_truth"]) if b]} for p in poster
    ]
    nye_pred = {
        bilde: [b for b in map(til_fp, liste) if b] for bilde, liste in prediksjoner.items()
    }
    ev = ce.evaluate_at_threshold(nye_poster, nye_pred, terskel, {0: "FP"})
    c = ev["per_class"][0]
    return {"tp": c["tp"], "fp": c["fp"], "fn": c["fn"], **_mal(c["tp"], c["fp"], c["fn"])}


def _evaluer_modell(
    data: Mapping[str, Any],
    poster: Mapping[str, Sequence[Mapping[str, Any]]],
    t: Mapping[str, Any],
) -> dict[str, Any]:
    klassekart = t["klassekart"]
    try:
        valg = ce.select_validation_threshold(poster["val"], data["prediksjoner"]["val"], klassekart)
        test = ce.evaluate_at_threshold(poster["test"], data["prediksjoner"]["test"], valg.threshold, klassekart)
    except ce.CandidateEvaluationError as exc:
        raise Inndatafeil(f"{data['navn']}: {exc}") from exc
    return {
        "terskel": valg.threshold,
        "valideringMakroF1": valg.macro_f1,
        "test": test,
        "fp": _fp_aggregat(poster["test"], data["prediksjoner"]["test"], valg.threshold, t),
    }


def sammenlign(
    datasett: Path,
    grunnlinje_fil: Path,
    kandidat_fil: Path,
    taksonomi: str = STANDARD_TAKSONOMI,
    min_positive: int = STANDARD_MIN_POSITIVE,
    min_inspeksjoner: int = STANDARD_MIN_INSPEKSJONER,
    maks_recallfall: float = STANDARD_MAKS_RECALLFALL,
    bootstrap: int = STANDARD_BOOTSTRAP,
    fro: int = STANDARD_FRO,
    konfidens: float = STANDARD_KONFIDENS,
) -> dict[str, Any]:
    """Sammenlign to modeller og konkluder etter Fase 3-kriteriene."""
    if min_positive < 1 or min_inspeksjoner < 0:
        raise Inndatafeil("--min-positive må være minst 1 og --min-inspeksjoner minst 0")
    if not 0 <= maks_recallfall < 1:
        raise Inndatafeil("--maks-recallfall må være i [0, 1)")
    if bootstrap < 1000:
        raise Inndatafeil("--bootstrap må være minst 1000 trekk")
    if not 0.5 < konfidens < 1:
        raise Inndatafeil("--konfidens må være i (0,5, 1)")

    t = les_taksonomi(taksonomi)
    poster = last_evalueringsdata(datasett, t["klassekart"])
    fingeravtrykk = evalueringsfingeravtrykk(datasett, poster)
    grunnlinje = _les_prediksjoner(grunnlinje_fil)
    kandidat = _les_prediksjoner(kandidat_fil)
    _kontroller_prediksjoner(grunnlinje, "grunnlinje", t, fingeravtrykk, poster)
    _kontroller_prediksjoner(kandidat, "kandidat", t, fingeravtrykk, poster)

    klasser = sorted(t["klassekart"])
    nokkel = {k: t["nokler"][t["klassekart"][k]] for k in klasser}
    modeller = {"grunnlinje": _evaluer_modell(grunnlinje, poster, t), "kandidat": _evaluer_modell(kandidat, poster, t)}
    per_gruppe = {rolle: _telling_per_gruppe(m["test"], klasser) for rolle, m in modeller.items()}
    grupper = sorted(per_gruppe["grunnlinje"])
    if grupper != sorted(per_gruppe["kandidat"]):
        raise Inndatafeil("grunnlinje og kandidat er evaluert på ulike inspeksjonsgrupper")

    # Datagrunnlag: positive (fasitbokser) og inspeksjoner med positive, per klasse.
    positive = {k: 0 for k in klasser}
    inspeksjoner = {k: set() for k in klasser}
    for post in poster["test"]:
        for boks in post["ground_truth"]:
            positive[boks["class_id"]] += 1
            inspeksjoner[boks["class_id"]].add(post["group"])
    mangler = []
    for k in klasser:
        if positive[k] < min_positive:
            mangler.append(f"{nokkel[k]}: {positive[k]} positive i test, krav {min_positive}")
        if len(inspeksjoner[k]) < min_inspeksjoner:
            mangler.append(f"{nokkel[k]}: {len(inspeksjoner[k])} inspeksjoner med positive, krav {min_inspeksjoner}")
    if len(grupper) < 2:
        mangler.append(f"testsettet har {len(grupper)} inspeksjonsgruppe(r); bootstrap krever minst 2")

    # Punktestimater. Kontrollerer at summen per gruppe gir samme tall som evalueringen.
    total = {rolle: _summer(per_gruppe[rolle], grupper, klasser) for rolle in modeller}
    for rolle, m in modeller.items():
        if not math.isclose(_makro_f1(total[rolle]), m["test"]["macro_f1"], abs_tol=1e-12):
            raise AssertionError(f"intern feil: makro-F1 per gruppe avviker fra evalueringen for {rolle}")

    # Parvis bootstrap: samme trukne grupper for begge modellene i hvert trekk.
    rng = random.Random(fro)
    trekk_makro: list[float] = []
    trekk_recall: dict[int, list[float]] = {k: [] for k in klasser}
    if len(grupper) >= 2:
        for _ in range(bootstrap):
            utvalg = [grupper[rng.randrange(len(grupper))] for _ in grupper]
            a = _summer(per_gruppe["grunnlinje"], utvalg, klasser)
            b = _summer(per_gruppe["kandidat"], utvalg, klasser)
            trekk_makro.append(_makro_f1(b) - _makro_f1(a))
            for k in klasser:
                trekk_recall[k].append(_mal(*b[k])["recall"] - _mal(*a[k])["recall"])

    def intervall(punkt: float, trekk: list[float]) -> dict[str, float | None]:
        if not trekk:
            return {"punkt": punkt, "nedre": None, "ovre": None}
        nedre, ovre = _persentilintervall(trekk, konfidens)
        return {"punkt": punkt, "nedre": nedre, "ovre": ovre}

    makro_diff = _makro_f1(total["kandidat"]) - _makro_f1(total["grunnlinje"])
    forskjell = {"makroF1": intervall(makro_diff, trekk_makro), "recall": {}}
    for k in klasser:
        d = _mal(*total["kandidat"][k])["recall"] - _mal(*total["grunnlinje"][k])["recall"]
        forskjell["recall"][nokkel[k]] = intervall(d, trekk_recall[k])

    # Konklusjon.
    begrunnelse = []
    if mangler:
        konklusjon = IKKE_KONKLUDERBAR
        begrunnelse.append("For lite datagrunnlag i testsettet: " + "; ".join(mangler) + ".")
    else:
        ok = True
        if makro_diff <= 0:
            ok = False
            begrunnelse.append(f"Makro-F1 er ikke høyere ({makro_diff:+.4f}).")
        nedre = forskjell["makroF1"]["nedre"]
        if nedre is None or nedre <= 0:
            ok = False
            begrunnelse.append(
                f"Nedre grense i {konfidens:.0%}-intervallet for makro-F1-forskjellen er "
                f"{_tall(nedre)}, ikke over 0. Forbedringen er ikke dokumentert.")
        for k in klasser:
            fall = -forskjell["recall"][nokkel[k]]["punkt"]
            if fall > maks_recallfall + _TOLERANSE:
                ok = False
                begrunnelse.append(f"Recall for {nokkel[k]} faller med {fall:.4f}, mer enn marginen {maks_recallfall}.")
        konklusjon = ERSTATT if ok else IKKE_ERSTATT
        if ok:
            begrunnelse.append("Alle kriterier oppfylt. Aktivering krever fortsatt de fire godkjenningene i appen.")

    def modellrapport(rolle: str, data: Mapping[str, Any]) -> dict[str, Any]:
        m = modeller[rolle]
        per_klasse = {}
        for k in klasser:
            tp, fp, fn = total[rolle][k]
            per_klasse[nokkel[k]] = {"tp": tp, "fp": fp, "fn": fn, **_mal(tp, fp, fn)}
        return {
            "navn": data["navn"],
            "modellfil": data["modell"].get("fil"),
            "modellSha256": data["modell"].get("sha256"),
            "valideringsterskel": m["terskel"],
            "valideringMakroF1": m["valideringMakroF1"],
            "test": {"perKlasse": per_klasse, "makroF1": _makro_f1(total[rolle]), "fpAggregat": m["fp"]},
        }

    merknader = ["Verktøyet aktiverer ingen modell."]
    if grunnlinje["modell"].get("sha256") == kandidat["modell"].get("sha256"):
        merknader.append("Grunnlinje og kandidat har samme modellfil (samme SHA-256).")
    merknader.append(
        "Intervallene er persentilintervaller fra parvis bootstrap over inspeksjonsgrupper. "
        "Med få grupper er de usikre selv om de ser smale ut.")

    return {
        "schemaVersion": SCHEMA_VERSION,
        "verktoy": "training/sammenlign_modeller.py",
        "taksonomi": t["navn"],
        "evalueringsfingeravtrykk": fingeravtrykk,
        "kriterier": {
            "minPositivePerKlasse": min_positive,
            "minInspeksjonerPerKlasse": min_inspeksjoner,
            "maksRecallfall": maks_recallfall,
            "bootstrapTrekk": bootstrap,
            "fro": fro,
            "konfidens": konfidens,
            "terskelvalg": "per modell, bare på valideringssettet (server/candidate_evaluation.py)",
        },
        "datagrunnlag": {
            "testbilder": len(poster["test"]),
            "inspeksjonsgrupperITest": len(grupper),
            "positivePerKlasse": {nokkel[k]: positive[k] for k in klasser},
            "inspeksjonerMedPositivePerKlasse": {nokkel[k]: len(inspeksjoner[k]) for k in klasser},
            "tilstrekkelig": not mangler,
            "mangler": mangler,
        },
        "grunnlinje": modellrapport("grunnlinje", grunnlinje),
        "kandidat": modellrapport("kandidat", kandidat),
        "forskjell": forskjell,
        "konklusjon": konklusjon,
        "begrunnelse": begrunnelse,
        "merknader": merknader,
    }


def _tall(v: float | None) -> str:
    return "–" if v is None else f"{v:+.4f}"


def sammendrag(rapport: Mapping[str, Any]) -> str:
    """Kort tekst til konsollen. Inneholder ingen stier eller gruppenavn."""
    d = rapport["datagrunnlag"]
    linjer = [
        f"Konklusjon: {rapport['konklusjon']}",
        *[f"  - {b}" for b in rapport["begrunnelse"]],
        f"Testsett: {d['testbilder']} bilder, {d['inspeksjonsgrupperITest']} inspeksjonsgrupper, "
        + ", ".join(f"{k} {v} positive" for k, v in d["positivePerKlasse"].items()),
        f"{'':6}{'grunnlinje':>28}{'kandidat':>28}",
    ]
    for nokkel in d["positivePerKlasse"]:
        a = rapport["grunnlinje"]["test"]["perKlasse"][nokkel]
        b = rapport["kandidat"]["test"]["perKlasse"][nokkel]
        linjer.append(
            f"{nokkel:6}{'P %.3f  R %.3f  F1 %.3f' % (a['presisjon'], a['recall'], a['f1']):>28}"
            f"{'P %.3f  R %.3f  F1 %.3f' % (b['presisjon'], b['recall'], b['f1']):>28}")
    f = rapport["forskjell"]["makroF1"]
    linjer.append(
        f"Makro-F1: {rapport['grunnlinje']['test']['makroF1']:.4f} -> {rapport['kandidat']['test']['makroF1']:.4f}, "
        f"forskjell {_tall(f['punkt'])} [{_tall(f['nedre'])}, {_tall(f['ovre'])}]")
    return "\n".join(linjer)


# ---------------------------------------------------------------------------
# Kommandolinje
# ---------------------------------------------------------------------------

def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="kommando", required=True)

    p = sub.add_parser("prediker", help="lagre prediksjonene til én modell på val og test")
    p.add_argument("--datasett", type=Path, required=True, help="frosset YOLO-datasett med split_manifest.csv")
    p.add_argument("--vekter", type=Path, required=True, help="modellvekter (.pt)")
    p.add_argument("--navn", required=True, help="kort navn, f.eks. grunnlinje eller kandidat")
    p.add_argument("--ut", type=Path, required=True, help="ny JSON-fil for prediksjonene")
    p.add_argument("--taksonomi", default=STANDARD_TAKSONOMI)

    s = sub.add_parser("sammenlign", help="sammenlign grunnlinje og kandidat på testsettet")
    s.add_argument("--datasett", type=Path, required=True)
    s.add_argument("--grunnlinje", type=Path, required=True, help="prediksjoner for dagens aktive modell")
    s.add_argument("--kandidat", type=Path, required=True, help="prediksjoner for ny modell")
    s.add_argument("--ut", type=Path, help="skriv hele rapporten som JSON hit")
    s.add_argument("--taksonomi", default=STANDARD_TAKSONOMI)
    s.add_argument("--min-positive", type=int, default=STANDARD_MIN_POSITIVE,
                   help=f"minste antall positive per klasse i test (standard {STANDARD_MIN_POSITIVE})")
    s.add_argument("--min-inspeksjoner", type=int, default=STANDARD_MIN_INSPEKSJONER,
                   help="minste antall inspeksjoner med positive per klasse i test "
                        f"(standard {STANDARD_MIN_INSPEKSJONER})")
    s.add_argument("--maks-recallfall", type=float, default=STANDARD_MAKS_RECALLFALL,
                   help=f"største tillatte fall i recall per klasse (standard {STANDARD_MAKS_RECALLFALL})")
    s.add_argument("--bootstrap", type=int, default=STANDARD_BOOTSTRAP)
    s.add_argument("--fro", type=int, default=STANDARD_FRO, help="frø for bootstrap")
    s.add_argument("--konfidens", type=float, default=STANDARD_KONFIDENS)
    return ap


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.kommando == "prediker":
            r = prediker(args.datasett, args.vekter, args.navn, args.ut, args.taksonomi)
            print(f"Lagret prediksjoner for {r['navn']}: {r['antallBilder']['val']} val-bilder, "
                  f"{r['antallBilder']['test']} testbilder, modell-SHA-256 {r['modell']['sha256'][:12]}…")
            return 0
        if args.ut and args.ut.exists():
            raise Inndatafeil(f"{args.ut.name} finnes allerede; velg en ny fil")
        rapport = sammenlign(
            args.datasett, args.grunnlinje, args.kandidat, args.taksonomi,
            args.min_positive, args.min_inspeksjoner, args.maks_recallfall,
            args.bootstrap, args.fro, args.konfidens,
        )
    except Inndatafeil as exc:
        print(f"FEIL: {exc}", file=sys.stderr)
        return 2
    if args.ut:
        args.ut.parent.mkdir(parents=True, exist_ok=True)
        args.ut.write_text(json.dumps(rapport, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(sammendrag(rapport))
    return AVSLUTNINGSKODE[rapport["konklusjon"]]


if __name__ == "__main__":
    sys.exit(main())
