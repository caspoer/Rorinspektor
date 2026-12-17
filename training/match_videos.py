"""Match each parsed report's findings to its source video (by address) and
extract the actual video frame for each finding, as a higher-res alternative to
the PDF's embedded (downscaled) photo.

HVORDAN TIDSPUNKTET FINNES (endret — les dette):
Tidligere ble tidspunktet regnet ut som `posisjon_m / hastighet`, med farten
estimert fra IF-markørens posisjon delt på videolengden. Det forutsetter jevn
kamerafart gjennom hele inspeksjonen, og det stemmer ikke: operatøren stopper
opp og filmer der det er noe å se — altså nøyaktig ved funnene. Et tidsavvik på
10 % svarer til flere meter rør, og bildet kunne dermed vise noe helt annet enn
koden sa.

Nå brukes den lineære utregningen kun som SENTRUM i et søkevindu. Rapportens
innebygde foto er fasit for hvilken frame funnet gjelder, så vi finner den
videoframen som likner mest på det (se frame_align.py) og lagrer likhetsscoren.
Funn som ikke får et godt nok treff får `video_frame = null` og faller tilbake
til rapportfotoet i prepare_dataset.py, i stedet for å bli med videre som feil
merket data.

FLERE RØRSTREKK PER ADRESSE (rettet 17.12.2026):
Én rapport kan dekke flere rørstrekk, og meterstanden starter på 0 i hvert.
Målt 17.08: 150 av 246 funn ligger i slike rapporter, og 17 av 37 adresser har
mer enn én IF-markør. Tidligere ble bare SISTE IF-markør brukt
(`{m["address"]: m["posisjon_m"] ...}`), og farten ble regnet ut som den ene
lengden delt på hele videoen. For disse adressene er det lineære estimatet
meningsløst. Nå gjelder:

  - nøyaktig én IF-markør (> 0 m): lineært estimat som sentrum i søkevinduet,
    som før.
  - ingen IF-markør eller flere: ingen estimat. Funn med rapportfoto søkes mot
    HELE videoen. Funn uten rapportfoto får ingen videoframe.

I tillegg lagres opptil --top-k adskilte kandidater per funn
(`video_frame_kandidater`), slik at OCR-kontrollen i
build_report_tk_candidates.py kan velge den som viser riktig meterstand.
Filnavnene har funnets indeks, så to funn på samme meter i hvert sitt strekk
ikke lenger overskriver hverandre.

Usage:
    python match_videos.py --videos-dir "C:\\Users\\caspe\\Downloads\\Zapit_Videoer" \
        --parsed-dir C:\\rorinspektor-training\\reports_parsed \
        --out C:\\rorinspektor-training\\reports_parsed
"""
import argparse
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import cv2

from frame_align import align_findings_in_video, imread_unicode, imwrite_unicode, signature

VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}


def normalize(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"\s*\(\d+\)\s*$", "", s)  # strip " (2)" duplicate-download suffix
    s = re.sub(r"[^a-z0-9]", "", s.lower())
    return s


def find_video_for_address(address, videos_dirs):
    target = normalize(address)
    # Bulk-downloaded filenames (zapit_download.ps1) look like
    # "#AM0154_Hoslegata 9, Bekkestua_Ednatunnelen.mp4" — DispId + address +
    # video name, not just the address — so match by substring, not equality.
    exact = []
    substring = []
    for videos_dir in videos_dirs:
        if not Path(videos_dir).exists():
            continue
        for f in Path(videos_dir).iterdir():
            if f.suffix.lower() not in VIDEO_EXTS:
                continue
            stem_norm = normalize(f.stem)
            if stem_norm == target:
                exact.append(f)
            elif len(target) >= 6 and target in stem_norm:
                substring.append(f)
    candidates = exact or substring
    if not candidates:
        return None
    # Prefer the largest file among duplicates (more likely the complete download).
    return max(candidates, key=lambda f: f.stat().st_size)


def get_video_duration(video_path):
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return None
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    cap.release()
    if fps <= 0 or frame_count <= 0:
        return None
    return frame_count / fps


TIDSESTIMAT_LINEAERT = "lineaert_en_if"
TIDSESTIMAT_INGEN_IF = "ingen_if_hele_videoen"
TIDSESTIMAT_FLERE_IF = "flere_if_hele_videoen"


def tidsestimat_per_adresse(markers):
    """IF-markører per adresse og hvilken tidsestimering som er gyldig.

    Returnerer {adresse: {"if_posisjoner": [...], "metode": ...}}. Lineært
    estimat er bare gyldig når adressen har nøyaktig én IF-markør med
    positiv lengde. Med flere IF-markører er det flere rørstrekk, og en fart
    regnet fra én av dem stemmer ikke for de andre.
    """
    per_adresse = defaultdict(list)
    for m in markers:
        if m.get("kode") == "IF":
            per_adresse[m["address"]].append(float(m["posisjon_m"]))
    ut = {}
    for adresse, posisjoner in per_adresse.items():
        if len(posisjoner) == 1 and posisjoner[0] > 0:
            metode = TIDSESTIMAT_LINEAERT
        elif len(posisjoner) > 1:
            metode = TIDSESTIMAT_FLERE_IF
        else:
            metode = TIDSESTIMAT_INGEN_IF
        ut[adresse] = {"if_posisjoner": posisjoner, "metode": metode}
    return ut


def frame_filnavn(adresse, indeks, posisjon_m, kandidat_nr):
    """Unikt filnavn per funn og kandidat. Indeksen er funnets plass i
    findings.json, så to funn på samme meter i ulike strekk ikke kolliderer."""
    return (f"{adresse.replace(' ', '_')}_{indeks:04d}_{posisjon_m}m_k{kandidat_nr}.jpg"
            .replace(",", "_"))


def histogram(scores, bins=10):
    """Enkel tekst-histogram, slik at terskelen kan settes ut fra hvordan
    scorene faktisk fordeler seg og ikke ut fra en gjetning."""
    scores = [s for s in scores if s is not None]
    if not scores:
        return ["(ingen scorer)"]
    lo, hi = min(scores), max(scores)
    if hi - lo < 1e-9:
        return [f"  alle scorer = {lo:.3f} ({len(scores)} stk)"]
    width = (hi - lo) / bins
    counts = Counter(min(bins - 1, int((s - lo) / width)) for s in scores)
    peak = max(counts.values())
    lines = []
    for b in range(bins):
        c = counts.get(b, 0)
        bar = "#" * int(round(30 * c / peak)) if peak else ""
        lines.append(f"  {lo + b * width:6.3f}–{lo + (b + 1) * width:6.3f}  {c:4d} {bar}")
    return lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--videos-dir", required=True, action="append",
                    help="Kan gis flere ganger for å søke i flere mapper.")
    ap.add_argument("--parsed-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--window", type=float, default=45.0,
                    help="Søkevindu i sekunder på hver side av det lineære estimatet.")
    ap.add_argument("--stride", type=int, default=5,
                    help="Sammenlikn hver N-te frame. Lavere = mer nøyaktig, tregere.")
    ap.add_argument("--min-score", type=float, default=0.50,
                    help="Laveste likhetsscore som godtas. Under denne settes video_frame=null "
                         "og prepare_dataset.py bruker rapportfotoet i stedet. FORELØPIG VERDI — "
                         "sett den ut fra score-fordelingen og QA-arket, ikke fra magefølelse.")
    ap.add_argument("--top-k", type=int, default=3,
                    help="Antall adskilte kandidatframes som lagres per funn, for OCR-kontrollen.")
    ap.add_argument("--min-separation", type=float, default=10.0,
                    help="Minste avstand i sekunder mellom to kandidater for samme funn.")
    ap.add_argument("--no-align", action="store_true",
                    help="Skru av bildeforankringen og bruk kun den gamle lineære utregningen "
                         "(til sammenlikning — ikke anbefalt for produksjon).")
    args = ap.parse_args()
    if args.top_k < 1:
        ap.error("--top-k må være minst 1")

    parsed_dir = Path(args.parsed_dir)
    findings = json.loads((parsed_dir / "findings.json").read_text(encoding="utf-8"))
    markers = json.loads((parsed_dir / "markers.json").read_text(encoding="utf-8"))
    estimat_for = tidsestimat_per_adresse(markers)

    out_dir = Path(args.out)
    frames_dir = out_dir / "video_frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    addresses = sorted({f["address"] for f in findings})
    video_for = {}
    hastighet_for = {}
    for addr in addresses:
        video = find_video_for_address(addr, args.videos_dir)
        video_for[addr] = video
        if video is None:
            print(f"ADVARSEL: fant ingen video for '{addr}'")
            continue
        duration = get_video_duration(video)
        info = estimat_for.get(addr, {"if_posisjoner": [], "metode": TIDSESTIMAT_INGEN_IF})
        if info["metode"] == TIDSESTIMAT_LINEAERT and duration:
            hastighet = info["if_posisjoner"][0] / duration
            print(f"{addr}: video={video.name} ({duration:.1f}s), én IF@{info['if_posisjoner'][0]}m "
                  f"-> hastighet={hastighet:.4f} m/s (sentrum i søkevinduet)")
        else:
            # Ingen gyldig fart: søk hele videoen. Ingen standardfart-gjetning.
            hastighet = None
            print(f"{addr}: video={video.name}, {len(info['if_posisjoner'])} IF-markører "
                  f"-> intet lineært estimat, søker hele videoen")
        hastighet_for[addr] = hastighet

    by_addr = defaultdict(list)
    for indeks, f in enumerate(findings):
        info = estimat_for.get(f["address"], {"if_posisjoner": [], "metode": TIDSESTIMAT_INGEN_IF})
        f["video_frame"] = None
        f["match_score"] = None
        f["video_frame_time_s"] = None
        f["video_frame_est_time_s"] = None
        f["video_frame_kandidater"] = []
        f["if_markorer"] = len(info["if_posisjoner"])
        f["tidsestimat_metode"] = info["metode"]
        if video_for.get(f["address"]) is not None:
            by_addr[f["address"]].append((indeks, f))

    stats = Counter()
    all_scores = []

    for addr, addr_findings in by_addr.items():
        video = video_for[addr]
        hastighet = hastighet_for[addr]

        targets = []
        for _indeks, f in addr_findings:
            est = f["posisjon_m"] / hastighet if hastighet else None
            sig = None
            if not args.no_align and f.get("image"):
                thumb_path = parsed_dir / f["image"]
                if thumb_path.exists():
                    sig = signature(imread_unicode(thumb_path))
                    if sig is None:
                        stats["fasitfoto_ubrukelig"] += 1
                else:
                    stats["fasitfoto_mangler"] += 1
            targets.append({"est_time_s": est, "signature": sig})

        n_sig = sum(1 for t in targets if t["signature"] is not None)
        vindu = f"±{args.window:.0f}s" if hastighet else "hele videoen"
        print(f"\n{addr}: {len(targets)} funn ({n_sig} med fasitfoto å forankre mot) "
              f"— søker {vindu}, hver {args.stride}. frame")
        results = align_findings_in_video(video, targets, args.window, args.stride,
                                          top_k=args.top_k, min_separation_s=args.min_separation)

        for (indeks, f), res in zip(addr_findings, results):
            if res is None:
                stats["ingen_frame" if hastighet else "ingen_frame_uten_estimat"] += 1
                continue
            score = res["score"]
            all_scores.append(score)
            if score is not None and score < args.min_score:
                # Dårlig treff: heller ingen videoframe enn feil videoframe.
                # prepare_dataset.py faller da tilbake til rapportfotoet.
                stats["forkastet_lav_score"] += 1
                f["match_score"] = round(score, 4)
                continue

            # Filnavnet inneholder adressen, som ofte har æ/ø/å. Skrives med
            # imwrite_unicode — cv2.imwrite feiler stille på slike stier på
            # Windows og returnerer False, noe den gamle koden ikke sjekket.
            kandidater = res.get("candidates") or [res]
            lagret = []
            for nr, kand in enumerate(kandidater, 1):
                if kand["score"] is not None and kand["score"] < args.min_score:
                    continue
                out_name = frame_filnavn(addr, indeks, f["posisjon_m"], nr)
                out_path = frames_dir / out_name
                if not imwrite_unicode(out_path, kand["frame"]):
                    print(f"  ADVARSEL: klarte ikke skrive {out_path}")
                    stats["skrivefeil"] += 1
                    continue
                lagret.append({
                    "video_frame": f"video_frames/{out_name}",
                    "time_s": round(kand["time_s"], 2),
                    "score": round(kand["score"], 4) if kand["score"] is not None else None,
                })
            if not lagret:
                continue

            beste = lagret[0]
            f["video_frame"] = beste["video_frame"]
            f["video_frame_time_s"] = beste["time_s"]
            f["match_score"] = beste["score"]
            f["video_frame_kandidater"] = lagret
            if hastighet:
                f["video_frame_est_time_s"] = round(f["posisjon_m"] / hastighet, 2)
            stats["forankret" if score is not None else "lineaert_estimat"] += 1
            stats[f"metode_{f['tidsestimat_metode']}"] += 1

    with_frame = sum(1 for f in findings if f["video_frame"])
    with_thumb = sum(1 for f in findings if not f["video_frame"] and f.get("image"))
    without_any = sum(1 for f in findings if not f["video_frame"] and not f.get("image"))

    (out_dir / "findings_with_video.json").write_text(
        json.dumps(findings, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n{'=' * 66}")
    print(f"{with_frame}/{len(findings)} funn fikk en videoframe")
    print(f"{with_thumb}/{len(findings)} faller tilbake til rapportfotoet (fortsatt brukbare)")
    print(f"{without_any}/{len(findings)} har verken videoframe eller foto — går tapt")
    print("\nFordeling:")
    for k, v in stats.most_common():
        print(f"  {k:24s} {v}")

    scored = [s for s in all_scores if s is not None]
    if scored:
        scored_sorted = sorted(scored)
        med = scored_sorted[len(scored_sorted) // 2]
        print(f"\nLikhetsscore (n={len(scored)}): min={min(scored):.3f} median={med:.3f} "
              f"maks={max(scored):.3f}")
        print(f"Terskel nå: {args.min_score}")
        for line in histogram(scored):
            print(line)
        print("\nSett terskelen ut fra denne fordelingen OG QA-arket (qa_sheet.py) — "
              "\nrørvegger likner på hverandre, så en score kan være høy uten at det er "
              "\nsamme sted. Bildene er fasit, ikke tallet.")

    print(f"\nSkrevet til {out_dir / 'findings_with_video.json'}")


if __name__ == "__main__":
    main()
