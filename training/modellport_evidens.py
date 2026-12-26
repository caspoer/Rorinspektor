"""Samle lagret evalueringsevidens for modellkandidater og vurder modellporten.

Skriptet leser bare. Det trener ikke, kjører ikke inferens, velger ikke terskel og
aktiverer ingenting. Det kontrollerer at vektene har den registrerte SHA-256-verdien,
lager et fingeravtrykk av testsettet og teller treff per klasse og inspeksjonsgruppe.

To resultater:
  --json   pseudonymisert sammendrag uten bilder, stier, bilde-ID-er og gruppenavn
  --html   lokal missrapport MED inspeksjonsbilder. Bildene kan vise kundeadresser,
           så filen skrives bare til en sti git ignorerer eller en sti utenfor repoet.
"""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import html
import io
import json
import math
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KLASSER = {0: "TK", 1: "RE"}
# Krav til testgrunnlaget for den første TK-modellen (PLAN_RESTEN, PR #25).
MIN_TK_I_TEST = 30
MIN_TK_GRUPPER = 10
SPLITTER = ("train", "val", "test")


class EvidensFeil(ValueError):
    """Lagret evidens mangler eller motsier seg selv."""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _norm(value: str) -> str:
    return str(value or "").lower().removeprefix("sha256:")


def _json(path: Path) -> dict:
    if not path.is_file():
        raise EvidensFeil(f"{path.name} mangler")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def wilson(treff: int, antall: int, z: float = 1.959964) -> tuple[float, float] | None:
    """95 %-intervall for en andel. Bokser i samme bilde er ikke uavhengige."""
    if antall <= 0:
        return None
    p = treff / antall
    nevner = 1 + z * z / antall
    midt = (p + z * z / (2 * antall)) / nevner
    bredde = z * math.sqrt(p * (1 - p) / antall + z * z / (4 * antall * antall)) / nevner
    return max(0.0, midt - bredde), min(1.0, midt + bredde)


def _felles(navn: str, *verdier: object) -> str:
    """Én verdi fra feltene som kan ha den. Feltene kan ikke motsi hverandre."""
    funnet = {str(v) for v in verdier if v}
    if len(funnet) > 1:
        raise EvidensFeil(f"training_metadata.json har motstridende verdier for {navn}")
    if not funnet:
        raise EvidensFeil(f"training_metadata.json mangler {navn}")
    return funnet.pop()


def normaliser_metadata(meta: dict) -> dict:
    """Samme felter for begge formatene som finnes i server/training_runs.

    training/run_frozen_yolo_single_worker.py skriver flate felter. server/main.py
    (schema_version 2) skriver candidate_weights_sha256 og legger datasettet i «dataset».
    """
    datasett = meta.get("dataset") or {}
    return {
        "vekter_sha256": _felles("SHA-256 for vektene", _norm(meta.get("best_weights_sha256")),
                                 _norm(meta.get("candidate_weights_sha256"))),
        "datasett_id": _felles("datasett-ID", meta.get("dataset_version_id"), datasett.get("version_id")),
        "datasett_fingeravtrykk": _felles("datasettets fingeravtrykk", _norm(meta.get("dataset_fingerprint")),
                                          _norm(datasett.get("fingerprint"))),
        # Appserveren lagrer ikke SHA-256 for startvektene.
        "startvekter_sha256": _norm(meta.get("base_sha256")) or None,
        "status": meta.get("activation_status"),
    }


def kontroller_splitt(rader: list[dict]) -> dict:
    """Duplikater, grupper per splitt og kryssing av splittgrenser, fra alle radene i manifestet.

    Samme originalbilde kan stå under ulike gruppenavn. Da er gruppene hver for seg
    lekkasjefrie, men testen er likevel ikke uavhengig.
    """
    grupper: dict[str, set[str]] = {}
    hasher: dict[str, set[str]] = {}
    hash_grupper: dict[str, set[str]] = {}
    antall: Counter = Counter()
    per_split: dict[str, set[str]] = {split: set() for split in SPLITTER}
    for rad in rader:
        verdi, gruppe, split = _norm(rad["sha256"]).strip(), rad["group"].strip(), rad["split"]
        if not verdi or not gruppe or split not in SPLITTER:
            raise EvidensFeil("splittmanifestet har en rad uten SHA-256, gruppe eller gyldig splitt")
        antall[verdi] += 1
        grupper.setdefault(gruppe, set()).add(split)
        hasher.setdefault(verdi, set()).add(split)
        hash_grupper.setdefault(verdi, set()).add(gruppe)
        per_split[split].add(gruppe)
    return {
        "rader": len(rader),
        "grupper_per_split": {split: len(navn) for split, navn in per_split.items()},
        "dupliserte_bilder": sum(1 for n in antall.values() if n > 1),
        "overflodige_rader": sum(n - 1 for n in antall.values()),
        "bilder_i_flere_grupper": sum(1 for g in hash_grupper.values() if len(g) > 1),
        "grupper_i_flere_splitter": sum(1 for s in grupper.values() if len(s) > 1),
        "bilder_i_flere_splitter": sum(1 for s in hasher.values() if len(s) > 1),
    }


def les_kjoring(run: Path) -> dict:
    """Les én kjøring og kontroller at tallene henger sammen med filene."""
    meta = normaliser_metadata(_json(run / "training_metadata.json"))
    subtype = _json(run / "subtype_report.json")
    terskel = _json(run / "threshold_selection.json")
    misser = _json(run / "visual_miss_report.json")["cases"]
    vekter = run / "run" / "weights" / "best.pt"
    if not vekter.is_file():
        raise EvidensFeil("best.pt mangler")
    vekt_sha = sha256(vekter)
    if vekt_sha != meta["vekter_sha256"]:
        raise EvidensFeil("best.pt har en annen SHA-256 enn den registrerte")
    if subtype["officialThreshold"] != terskel["validationThreshold"]:
        raise EvidensFeil("testterskelen er ikke den terskelen som ble frosset på validering")

    with (run / "split_manifest.csv").open(newline="", encoding="utf-8") as handle:
        rader = list(csv.DictReader(handle))
    splittkontroll = kontroller_splitt(rader)
    test = [r for r in rader if r["split"] == "test"]
    fasit: Counter = Counter()
    per_bilde: Counter = Counter()
    innhold = []
    for rad in test:
        # Manifestet har SHA-256 for originalen. Serveren lagrer bildet på nytt som JPEG og
        # navngir det etter originalen, så bytene skal avvike, men navnet skal stemme.
        stamme = Path(rad["image"]).stem
        if len(stamme) < 16 or not _norm(rad["sha256"]).startswith(stamme):
            raise EvidensFeil("et testbilde hører ikke til originalen i splittmanifestet")
        etikett = run / "labels" / "test" / f"{stamme}.txt"
        innhold.append(f"{stamme}:{sha256(run / rad['image'])}:{sha256(etikett)}")
        for linje in etikett.read_text(encoding="utf-8").splitlines():
            if linje.strip():
                klasse = KLASSER[int(linje.split()[0])]
                fasit[klasse, rad["group"]] += 1
                per_bilde[klasse, rad["image"]] += 1

    miss = Counter((c["evaluationKey"], c["inspectionGroup"]) for c in misser)
    klasser = {}
    for klasse in KLASSER.values():
        antall = sum(n for (k, _), n in fasit.items() if k == klasse)
        treff = antall - sum(n for (k, _), n in miss.items() if k == klasse)
        lagret = subtype["classes"][klasse]
        if (lagret["matches"], lagret["groundTruth"]) != (treff, antall):
            raise EvidensFeil(f"{klasse}: fasit og misser gir {treff}/{antall}, rapporten sier noe annet")
        grupper = [g for (k, g) in fasit if k == klasse]
        klasser[klasse] = {
            "tp": treff,
            "fn": antall - treff,
            "nevner": antall,
            "recall": treff / antall if antall else None,
            "recall_95": wilson(treff, antall),
            # Rapporten lagrer ikke falske positive, så disse kan ikke regnes ut her.
            "fp": None,
            "presisjon": None,
            "f1": None,
            "grupper": len(grupper),
            "grupper_med_treff": sum(fasit[klasse, g] > miss[klasse, g] for g in grupper),
            "bilder": sum(1 for (k, _) in per_bilde if k == klasse),
            "flest_bokser_i_ett_bilde": max((n for (k, _), n in per_bilde.items() if k == klasse), default=0),
            "feiltyper": dict(Counter(c["classification"] for c in misser if c["evaluationKey"] == klasse)),
        }
    return {
        "kjoring": run.name[:16],
        "modell_sha256": vekt_sha,
        "startvekter_sha256": meta["startvekter_sha256"],
        "datasett_id": meta["datasett_id"],
        "datasett_fingeravtrykk": meta["datasett_fingeravtrykk"],
        "klassekart": {str(k): v for k, v in KLASSER.items()},
        "terskel": terskel["validationThreshold"],
        "terskel_valgt_paa": terskel["split"],
        "validering_makro_f1": terskel["macroF1"],
        "status": meta["status"],
        # Like verdier betyr at to kjøringer er målt på nøyaktig samme bilder og fasit.
        "testsett_sha256": hashlib.sha256("\n".join(sorted(innhold)).encode()).hexdigest(),
        "testbilder": len(test),
        "splittkontroll": splittkontroll,
        "test": klasser,
    }


def vurder(kjoring: dict, datagate_bestatt: bool, datagrunnlag_godkjent: bool, krav_vedtatt: bool) -> dict:
    """bestatt / blokkert / ukjent per krav. Samlet er bare bestatt når alt er det."""
    tk, re_ = kjoring["test"]["TK"], kjoring["test"]["RE"]
    splitt = kjoring["splittkontroll"]

    def svar(ok: bool) -> str:
        return "bestatt" if ok else "blokkert"

    krav = {
        "ml009_2_porter": svar(datagate_bestatt),
        "datagrunnlag_godkjent_av_eier": svar(datagrunnlag_godkjent),
        "akseptansekrav_vedtatt_for_test": svar(krav_vedtatt),
        "tk_testgrunnlag": svar(tk["nevner"] >= MIN_TK_I_TEST and tk["grupper"] >= MIN_TK_GRUPPER),
        "ingen_lekkasje_mellom_splitter": svar(
            splitt["grupper_i_flere_splitter"] == 0 and splitt["bilder_i_flere_splitter"] == 0),
        "treff_i_hver_klasse": svar(tk["tp"] > 0 and re_["tp"] > 0),
        "presisjon_kjent": "ukjent" if tk["presisjon"] is None or re_["presisjon"] is None else "bestatt",
    }
    verdier = set(krav.values())
    samlet = "blokkert" if "blokkert" in verdier else "ukjent" if "ukjent" in verdier else "bestatt"
    return {"samlet": samlet, "krav": krav}


def trygg_lokal_sti(path: Path, repo: Path = ROOT) -> Path:
    """Nekt å skrive kundebilder til en sti git kan plukke opp."""
    path = path.resolve()
    if path.is_relative_to(repo.resolve()):
        svar = subprocess.run(["git", "-C", str(repo), "check-ignore", "-q", str(path)], check=False)
        if svar.returncode != 0:
            raise EvidensFeil("missrapporten inneholder kundebilder og må ligge på en sti git ignorerer")
    return path


def _bilde(path: Path, bokser: list[tuple[int, list[float]]]) -> str:
    from PIL import Image, ImageDraw

    with Image.open(path) as kilde:
        bilde = kilde.convert("RGB")
    tegn = ImageDraw.Draw(bilde)
    for nummer, (cx, cy, w, h) in bokser:
        x1, y1 = (cx - w / 2) * bilde.width, (cy - h / 2) * bilde.height
        x2, y2 = (cx + w / 2) * bilde.width, (cy + h / 2) * bilde.height
        tegn.rectangle((x1, y1, x2, y2), outline=(40, 220, 70), width=max(2, bilde.width // 250))
        tegn.text((x1 + 5, y1 + 3), str(nummer), fill=(255, 255, 0))
    bilde.thumbnail((900, 900))
    ut = io.BytesIO()
    bilde.save(ut, "JPEG", quality=85)
    return base64.b64encode(ut.getvalue()).decode("ascii")


FORKLARING = {
    "no_response": "Ingen forslag i nærheten",
    "low_confidence": "Riktig sted, men for lav sikkerhet",
    "localization_error": "Forslag i nærheten, men boksen treffer ikke",
    "wrong_structure": "Bare forslag av feil klasse i nærheten",
    "evaluator_error": "Må kontrolleres: mulig feil i evalueringen",
    "ground_truth_problem": "Må kontrolleres: mulig feil i fasiten",
}


def lag_html(kjoringer: list[tuple[Path, dict]]) -> str:
    deler = [
        "<!doctype html><html lang='nb'><meta charset='utf-8'><title>Missrapport – lokal</title><style>"
        "body{font:16px system-ui;max-width:1000px;margin:2rem auto;padding:0 1rem;line-height:1.5}"
        "img{max-width:100%}table{border-collapse:collapse;width:100%}td,th{border:1px solid #bbb;padding:.4rem;"
        "text-align:left}.advarsel{border:2px solid #b00;padding:1rem}section{margin:3rem 0}</style>"
        "<h1>Missrapport for operatør</h1><p class='advarsel'><b>Bare lokalt.</b> Bildene kan vise kundeadresser. "
        "Ikke last opp eller send videre.</p><p>Grønn boks er fasiten modellen ikke traff. Tallet i boksen viser til "
        "raden under bildet. Bare det nærmeste forslagets sikkerhet og overlapp (IoU) er lagret, ikke hvor det lå. "
        "Overlapp må være minst 0,50.</p>"]
    for run, data in kjoringer:
        test = data["test"]
        deler.append(f"<h2>Kjøring {html.escape(data['kjoring'])}</h2><p>TK {test['TK']['tp']}/{test['TK']['nevner']}, "
                     f"RE {test['RE']['tp']}/{test['RE']['nevner']}, terskel {data['terskel']:.4f}</p>")
        per_bilde: dict[str, list[dict]] = {}
        for case in _json(run / "visual_miss_report.json")["cases"]:
            per_bilde.setdefault(case["imageId"], []).append(case)
        for bilde_id, cases in per_bilde.items():
            bokser = [(n, c["groundTruthBox"]) for n, c in enumerate(cases, 1)]
            rader = ""
            for n, c in enumerate(cases, 1):
                naer = c.get("nearestPrediction")
                tall = f"{naer['confidence']:.4f}</td><td>{naer['iou']:.2f}" if naer else "–</td><td>–"
                rader += (f"<tr><td>{n}</td><td>{html.escape(c['caseId'])}</td>"
                          f"<td>{html.escape(FORKLARING.get(c['classification'], c['classification']))}</td>"
                          f"<td>{tall}</td></tr>")
            deler.append(
                f"<section><h3>{html.escape(cases[0]['inspectionGroup'])}</h3>"
                f"<img alt='Testbilde med fasitbokser' src='data:image/jpeg;base64,{_bilde(run / bilde_id, bokser)}'>"
                "<table><tr><th>Nr.</th><th>Sak</th><th>Feiltype</th><th>Sikkerhet</th><th>IoU</th></tr>"
                f"{rader}</table></section>")
    return "\n".join(deler) + "</html>"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runs", type=Path, required=True, help="mappen med treningskjøringer")
    parser.add_argument("--json", type=Path, help="pseudonymisert sammendrag")
    parser.add_argument("--html", type=Path, help="lokal missrapport med bilder")
    parser.add_argument("--datagate-bestatt", action="store_true", help="alle ML-009.2-porter er bestått")
    parser.add_argument("--datagrunnlag-godkjent", action="store_true", help="Casper har godkjent datagrunnlaget")
    parser.add_argument("--krav-vedtatt", action="store_true", help="akseptansekrav er vedtatt før testen")
    args = parser.parse_args(argv)
    try:
        html_sti = trygg_lokal_sti(args.html) if args.html else None
        kjoringer, ufullstendige = [], 0
        for run in sorted(p for p in args.runs.iterdir() if p.is_dir()):
            if not (run / "subtype_report.json").is_file():
                ufullstendige += 1
                continue
            data = les_kjoring(run)
            data["modellport"] = vurder(data, args.datagate_bestatt, args.datagrunnlag_godkjent, args.krav_vedtatt)
            kjoringer.append((run, data))
        if not kjoringer:
            raise EvidensFeil("ingen evaluerte kjøringer funnet")
    except (EvidensFeil, OSError, KeyError) as feil:
        print(f"FEIL: {feil}", file=sys.stderr)
        return 2
    rapport = {"schemaVersion": 2, "ufullstendige_kjoringer": ufullstendige, "kjoringer": [d for _, d in kjoringer]}
    tekst = json.dumps(rapport, indent=2, ensure_ascii=False) + "\n"
    if args.json:
        args.json.write_text(tekst, encoding="utf-8")
    else:
        print(tekst)
    if html_sti:
        html_sti.parent.mkdir(parents=True, exist_ok=True)
        html_sti.write_text(lag_html(kjoringer), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
