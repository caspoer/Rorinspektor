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

DEFAULT_HASTIGHET = 0.1  # m/s, matches app default (src/pages/NewJob.jsx)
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
    ap.add_argument("--no-align", action="store_true",
                    help="Skru av bildeforankringen og bruk kun den gamle lineære utregningen "
                         "(til sammenlikning — ikke anbefalt for produksjon).")
    args = ap.parse_args()

    parsed_dir = Path(args.parsed_dir)
    findings = json.loads((parsed_dir / "findings.json").read_text(encoding="utf-8"))
    markers = json.loads((parsed_dir / "markers.json").read_text(encoding="utf-8"))
    marker_by_addr = {m["address"]: m["posisjon_m"] for m in markers if m["kode"] == "IF"}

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
        if duration and addr in marker_by_addr and marker_by_addr[addr] > 0:
            hastighet = marker_by_addr[addr] / duration
            print(f"{addr}: video={video.name} ({duration:.1f}s), IF@{marker_by_addr[addr]}m "
                  f"-> hastighet={hastighet:.4f} m/s")
        else:
            hastighet = DEFAULT_HASTIGHET
            print(f"{addr}: video={video.name}, ingen IF-markør -> standard hastighet={hastighet} m/s")
        hastighet_for[addr] = hastighet

    by_addr = defaultdict(list)
    for f in findings:
        f["video_frame"] = None
        f["match_score"] = None
        f["video_frame_time_s"] = None
        if video_for.get(f["address"]) is not None:
            by_addr[f["address"]].append(f)

    stats = Counter()
    all_scores = []

    for addr, addr_findings in by_addr.items():
        video = video_for[addr]
        hastighet = hastighet_for[addr]

        targets = []
        for f in addr_findings:
            est = f["posisjon_m"] / hastighet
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
        print(f"\n{addr}: {len(targets)} funn ({n_sig} med fasitfoto å forankre mot) "
              f"— søker ±{args.window:.0f}s, hver {args.stride}. frame")
        results = align_findings_in_video(video, targets, args.window, args.stride)

        for f, res in zip(addr_findings, results):
            if res is None:
                stats["ingen_frame"] += 1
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
            out_name = f"{addr.replace(' ', '_')}_{f['posisjon_m']}m.jpg".replace(",", "_")
            out_path = frames_dir / out_name
            if not imwrite_unicode(out_path, res["frame"]):
                print(f"  ADVARSEL: klarte ikke skrive {out_path}")
                stats["skrivefeil"] += 1
                continue

            f["video_frame"] = f"video_frames/{out_name}"
            f["video_frame_time_s"] = round(res["time_s"], 2)
            f["match_score"] = round(score, 4) if score is not None else None
            f["video_frame_est_time_s"] = round(f["posisjon_m"] / hastighet, 2)
            stats["forankret" if score is not None else "lineaert_estimat"] += 1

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
