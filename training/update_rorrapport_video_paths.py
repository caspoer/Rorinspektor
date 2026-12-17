"""Oppdater video-stier i data/rorrapport_video til OneDrive-mappen.

- Lager en engangs sikkerhetskopi av originalfilen (*.orig.json).
- Beholder kun videoer som finnes i den flatede OneDrive-mappen.
- Justerer antall <video>-tokens slik at de matcher antall videoer.
- Rader uten noen funnet video tas ut av SFT-filen og listes i vurderingslisten.
- Rapporttekst (assistant) endres ikke; den er fortsatt TODO.
"""
import csv
import json
import os
import shutil
from pathlib import Path

ROOT = (Path.home() / "OneDrive" / "Zapit_Videoer").as_posix()
DS = "data/rorrapport_video"
SRC = f"{DS}/rorrapport_video_sft.json"
BACKUP = f"{DS}/rorrapport_video_sft.orig.json"
REVIEW = f"{DS}/vurderingsliste_rorrapport_video.csv"

if not os.path.exists(BACKUP):
    shutil.copy2(SRC, BACKUP)

with open(BACKUP, encoding="utf-8") as fh:
    data = json.load(fh)

# Indeks over alle videofiler i hele treet (videoene ligger i adressemapper).
index = {}
for dirpath, _dirs, files in os.walk(ROOT):
    for name in files:
        index.setdefault(name, []).append(os.path.join(dirpath, name).replace("\\", "/"))


def resolve(video_path):
    """Finn faktisk sti: først i forventet adressemappe, deretter entydig basename."""
    base = os.path.basename(video_path)
    folder = os.path.basename(os.path.dirname(video_path))
    expected = f"{ROOT}/{folder}/{base}"
    if os.path.exists(expected):
        return expected
    matches = index.get(base, [])
    if len(matches) == 1:
        return matches[0]
    return None

sft_rows = []
review_rows = []

for row in data:
    videos = row.get("videos", [])
    folder = os.path.basename(os.path.dirname(videos[0])) if videos else ""
    code = folder.split("_", 1)[0] if folder else ""
    resolved = [(v, resolve(v)) for v in videos]
    found = [r for _, r in resolved if r]
    missing = [os.path.basename(v) for v, r in resolved if not r]

    if found:
        user = row["messages"][0]
        text = user["content"].replace("<video>", "")
        user["content"] = "<video>" * len(found) + text
        row["videos"] = found
        sft_rows.append(row)

    if not found:
        status = "mangler_video"
    elif missing:
        status = "delvis_video"
    else:
        status = "klar_video"
    review_rows.append({
        "code": code,
        "folder": folder,
        "status": status,
        "videos_found": len(found),
        "videos_missing": len(missing),
        "missing_files": "; ".join(missing),
        "rapporttekst": "TODO - mangler",
        "i_sft": "ja" if found else "nei",
    })

with open(SRC, "w", encoding="utf-8") as fh:
    json.dump(sft_rows, fh, ensure_ascii=False, indent=2)

with open(REVIEW, "w", encoding="utf-8", newline="") as fh:
    writer = csv.DictWriter(fh, fieldnames=list(review_rows[0].keys()))
    writer.writeheader()
    writer.writerows(review_rows)

from collections import Counter
print("original rows:", len(data))
print("rows in SFT:", len(sft_rows))
print("status:", dict(Counter(r["status"] for r in review_rows)))
print("videos in SFT:", sum(len(r["videos"]) for r in sft_rows))
