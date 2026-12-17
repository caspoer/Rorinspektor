"""Match each parsed report's findings to its source video (by address) and
extract the actual video frame at each finding's position, as a higher-res
alternative to the PDF's embedded (downscaled) photo.

Camera speed (m/s) per video is unknown, so it's estimated per-video from
the report's own "Inspeksjon fullført" (IF) marker position divided by the
video's duration — falls back to the app's own default (0.1 m/s, same as
src/constants/observations.js / server/main.py) when no IF marker was
captured for that address (e.g. aborted inspections, multi-segment videos).
This is a best-effort approximation, not exact — spot-check the output.

ERSTATTET: bruk training/match_videos.py, som forankrer mot rapportfotoet.
Rettet 17.12.2026: en adresse med flere IF-markører har flere rørstrekk, og
da gir én fart for hele videoen feil tidspunkt. Tidligere ble bare siste
IF-markør brukt. Nå hentes bare frames for adresser med nøyaktig én
IF-markør; de andre får video_frame = null i stedet for et feil bilde.
Standardfarten brukes ikke lenger som gjetning for adresser uten IF-markør.

Usage:
    python match_videos.py --videos-dir "C:\\Users\\caspe\\Downloads" \
        --parsed-dir C:\\rorinspektor-training\\reports_parsed \
        --out C:\\rorinspektor-training\\reports_parsed
"""
import argparse
import json
import re
import unicodedata
from pathlib import Path

import cv2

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


def extract_frame_at(video_path, time_s, out_path):
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return False
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    frame_idx = max(0, int(time_s * fps))
    cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
    ok, frame = cap.read()
    cap.release()
    if not ok:
        return False
    cv2.imwrite(str(out_path), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--videos-dir", required=True, action="append",
                     help="Kan gis flere ganger for å søke i flere mapper.")
    ap.add_argument("--parsed-dir", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    parsed_dir = Path(args.parsed_dir)
    findings = json.loads((parsed_dir / "findings.json").read_text(encoding="utf-8"))
    markers = json.loads((parsed_dir / "markers.json").read_text(encoding="utf-8"))
    if_per_addr = {}
    for m in markers:
        if m["kode"] == "IF":
            if_per_addr.setdefault(m["address"], []).append(m["posisjon_m"])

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
        if_pos = if_per_addr.get(addr, [])
        if duration and len(if_pos) == 1 and if_pos[0] > 0:
            hastighet = if_pos[0] / duration
            print(f"{addr}: video={video.name} ({duration:.1f}s), IF@{if_pos[0]}m -> hastighet={hastighet:.4f} m/s")
        else:
            hastighet = None
            print(f"{addr}: video={video.name}, {len(if_pos)} IF-markører -> intet gyldig tidsestimat, "
                  f"ingen frames (bruk training/match_videos.py)")
        hastighet_for[addr] = hastighet

    updated = 0
    for indeks, f in enumerate(findings):
        addr = f["address"]
        video = video_for.get(addr)
        hastighet = hastighet_for.get(addr)
        if video is None or hastighet is None:
            f["video_frame"] = None
            continue
        time_s = f["posisjon_m"] / hastighet
        # Indeksen gjør navnet unikt: to funn på samme meter i ulike strekk
        # overskrev tidligere hverandre.
        out_name = f"{addr.replace(' ', '_')}_{indeks:04d}_{f['posisjon_m']}m.jpg".replace(",", "_")
        out_path = frames_dir / out_name
        if extract_frame_at(video, time_s, out_path):
            f["video_frame"] = f"video_frames/{out_name}"
            f["video_frame_time_s"] = round(time_s, 2)
            updated += 1
        else:
            f["video_frame"] = None

    (out_dir / "findings_with_video.json").write_text(json.dumps(findings, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n{updated}/{len(findings)} funn fikk et uttrukket videobilde. Skrevet til {out_dir / 'findings_with_video.json'}")


if __name__ == "__main__":
    main()
