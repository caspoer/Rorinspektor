"""Convert zapit_bilder/ (+ optionally an app-exported dataset) into a
LLaMA-Factory "sharegpt" training set with images.

Usage:
    python prepare_dataset.py --mapping mapping/zapit_to_wrc_mapping.csv \
        --zapit-dir ../zapit_bilder --out C:/rorinspektor-training/data \
        [--app-dataset path/to/ror_dataset_*.json]

Fails closed: every subfolder actually present under --zapit-dir must have
a row in the mapping CSV, or the script refuses to run. No implicit
inclusion of unmapped folders.
"""
import argparse
import base64
import csv
import json
import random
import re
import shutil
from collections import Counter
from pathlib import Path

from wrc_classes import CLASS_MAP

PROMPT = "Identifiser avvik i rørveggen. Svar KUN med gyldig JSON på formen {\"observasjoner\": [{\"kode\", \"grad\" (1-5), \"klokke\" (12,1-11), \"merknad\", \"confidence\" (0-100)}]}. Returner {\"observasjoner\": []} hvis ingen avvik."

OVERSAMPLE_APP = 4
OVERSAMPLE_NORMAL = 10
OVERSAMPLE_REPORTS = 8  # fallback factor if per-class balancing below is disabled
OVERSAMPLE_VIDEO_NORMAL = 1  # was 3 — at 3x, unlabeled-video "normal" frames made up 67% of
                              # the whole dataset (7638/11400), teaching a strong "say nothing"
                              # prior that plausibly explains near-total under-detection on
                              # real video (only 1 finding surfaced across a full inspection).
                              # 1x brings normal frames roughly in line with defect frames.
REPORT_TARGET_PER_CLASS = 60  # per-class oversampling target for real report findings — a
                               # flat 8x multiplier preserves the raw imbalance (e.g. 24x LCA
                               # vs 1x BAB) instead of correcting it, so the model learns to
                               # default to the dominant class under uncertainty. Rare codes
                               # get boosted harder (up to REPORT_OVERSAMPLE_MAX), abundant
                               # ones get little or no extra oversampling.
REPORT_OVERSAMPLE_MAX = 25     # ceiling even for a single real example, so it doesn't get
                               # multiplied enough to dominate a batch via memorization
ZAPIT_CAP_DEFAULT = 500  # per-class cap — caps the dominant classes (TK/RE/UB/VN/ME) instead of
                         # oversampling the small ones, per research: capping avoids both the
                         # extreme class imbalance AND diluting the loss signal with 88% weak labels.
VAL_FRACTION = 0.15  # held out BEFORE oversampling, per source, for real validation loss


def load_mapping(mapping_path):
    rows = {}
    with open(mapping_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            rows[row["source_code"]] = row
    return rows


def parse_bool(s):
    return str(s).strip().lower() in ("true", "1", "yes")


def parse_klokke(position):
    if not position:
        return None
    m = re.search(r"(\d{1,2})", str(position))
    if not m:
        return None
    h = int(m.group(1))
    return str(h) if 1 <= h <= 12 else None


def sharegpt_record(image_rel_path, observasjoner):
    target = json.dumps({"observasjoner": observasjoner}, ensure_ascii=False)
    return {
        "messages": [
            {"role": "user", "content": f"<image>{PROMPT}"},
            {"role": "assistant", "content": target},
        ],
        "images": [image_rel_path],
    }


def build_zapit_examples(mapping, zapit_dir, images_out_dir, cap):
    zapit_dir = Path(zapit_dir)
    present_folders = {p.name for p in zapit_dir.iterdir() if p.is_dir()}
    missing = present_folders - set(mapping.keys())
    if missing:
        raise SystemExit(
            f"FEIL: {len(missing)} mapper i zapit_bilder mangler rad i mapping-CSV: "
            f"{sorted(missing)}. Legg dem til (evt. med include_in_training=false) før dette kan kjøre."
        )

    records = []
    counts = Counter()
    capped_from = {}
    for code, row in mapping.items():
        if not parse_bool(row.get("include_in_training")):
            continue
        target_id = (row.get("target_id") or "").strip()
        target_kode = (row.get("target_kode") or "").strip()
        if not target_id or not target_kode:
            print(f"ADVARSEL: {code} er merket include_in_training=true men mangler target_id/target_kode — hoppet over.")
            continue
        if target_id not in CLASS_MAP:
            print(f"ADVARSEL: {code} peker til ukjent target_id '{target_id}' — hoppet over.")
            continue

        folder = zapit_dir / code
        if not folder.exists():
            continue
        img_paths = sorted(folder.glob("*.jpg"))
        if cap and len(img_paths) > cap:
            rng = random.Random(42)
            rng.shuffle(img_paths)
            capped_from[code] = len(img_paths)
            img_paths = img_paths[:cap]

        for img_path in img_paths:
            dest_name = f"zapit_{code}_{img_path.stem}.jpg"
            dest = images_out_dir / dest_name
            shutil.copy(img_path, dest)
            observasjoner = [{
                "kode": target_kode,
                "grad": 3,
                "klokke": "12",
                "merknad": "",
                "confidence": 50,
            }]
            records.append(sharegpt_record(f"images/{dest_name}", observasjoner))
            counts[f"zapit:{code}->{target_kode}"] += 1

    if capped_from:
        print(f"Cappet {len(capped_from)} store zapit-klasser til maks {cap} bilder hver: " +
              ", ".join(f"{k} ({v}->{cap})" for k, v in capped_from.items()))

    return records, counts


def build_video_normal_examples(videos_dir, exclude_addresses, images_out_dir, frames_per_video=2):
    """Weak 'normal' examples sampled from the bulk-downloaded videos that have
    NO matching PDF report (no ground truth). Samples from the middle 70% of
    each video only (skips first/last 15%, where technicians often linger on
    something worth noting) — reduces but does not eliminate the risk that a
    sampled frame actually shows an undocumented defect. Accepted noise
    tradeoff per user decision, since these videos would otherwise sit unused."""
    import cv2

    videos_dir = Path(videos_dir)
    if not videos_dir.exists():
        return []

    exclude_norm = {normalize_for_match(a) for a in exclude_addresses}
    records = []
    rng = random.Random(7)

    video_files = [f for f in videos_dir.iterdir() if f.suffix.lower() in (".mp4", ".mov", ".avi", ".mkv", ".webm")]
    used = 0
    for vf in video_files:
        if normalize_for_match(vf.stem) in exclude_norm:
            continue
        cap = cv2.VideoCapture(str(vf))
        if not cap.isOpened():
            continue
        fps = cap.get(cv2.CAP_PROP_FPS) or 25
        frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
        cap.release()
        if fps <= 0 or frame_count <= 0:
            continue
        duration = frame_count / fps
        lo, hi = duration * 0.15, duration * 0.85
        if hi <= lo:
            continue

        for i in range(frames_per_video):
            t = rng.uniform(lo, hi)
            cap = cv2.VideoCapture(str(vf))
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(t * fps))
            ok, frame = cap.read()
            cap.release()
            if not ok:
                continue
            safe_stem = normalize_for_match(vf.stem)[:40] or f"video{used}"
            dest_name = f"vidnormal_{safe_stem}_{i}.jpg"
            dest = images_out_dir / dest_name
            # cv2.imwrite silently fails on Windows for paths outside the
            # local codepage (æøå, #, etc. — many of these video filenames
            # have them) — encode + write via Python's own I/O instead, which
            # handles Unicode paths correctly.
            ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
            if not ok:
                continue
            dest.write_bytes(buf.tobytes())
            records.append(sharegpt_record(f"images/{dest_name}", []))
            used += 1

    print(f"Hentet {used} 'normal'-frames fra {len(video_files) - len(exclude_norm)} umerkede videoer (uten rapport).")
    return records


def normalize_for_match(s):
    import re as _re
    import unicodedata as _ud
    s = _ud.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = _re.sub(r"\s*\(\d+\)\s*$", "", s)
    return _re.sub(r"[^a-z0-9]", "", s.lower())


def build_normal_examples(training_run_dir, images_out_dir):
    training_run_dir = Path(training_run_dir)
    bg_paths = []
    for split in ("train", "val"):
        d = training_run_dir / "images" / split
        if d.exists():
            bg_paths.extend(sorted(d.glob("bg_*.jpg")))

    records = []
    for img_path in bg_paths:
        dest_name = f"normal_{img_path.parent.name}_{img_path.stem}.jpg"
        dest = images_out_dir / dest_name
        shutil.copy(img_path, dest)
        records.append(sharegpt_record(f"images/{dest_name}", []))

    return records


def build_app_examples(app_dataset_path, images_out_dir):
    entries = json.loads(Path(app_dataset_path).read_text(encoding="utf-8"))
    records = []
    normal_count = 0
    defect_count = 0
    for i, e in enumerate(entries):
        image_url = e.get("image_url", "")
        if not image_url.startswith("data:image"):
            continue
        obs_type = e.get("observation_type", "")
        if obs_type.startswith("mat_"):
            continue  # material classifier examples are out of scope here

        b64 = image_url.split(",", 1)[1]
        dest_name = f"app_{i:05d}.jpg"
        dest = images_out_dir / dest_name
        dest.write_bytes(base64.b64decode(b64))

        if obs_type == "normal":
            records.append(sharegpt_record(f"images/{dest_name}", []))
            normal_count += 1
        else:
            kode = e.get("kode", "")
            if not kode:
                continue
            klokke = parse_klokke(e.get("position")) or "12"
            observasjoner = [{
                "kode": kode,
                "grad": e.get("severity") or 3,
                "klokke": klokke,
                "merknad": e.get("description") or "",
                "confidence": e.get("confidence") or 90,
            }]
            records.append(sharegpt_record(f"images/{dest_name}", observasjoner))
            defect_count += 1

    return records, normal_count, defect_count


def build_report_examples(mapping, findings_path, images_out_dir):
    """Ekte funn parset fra PDF-rapporter (parse_reports.py + match_videos.py) —
    ekte grad/klokke/observasjonstekst, høyeste tillit av alle kildene.
    Foretrekker det uttrukne videobildet (verifisert mer presist enn PDF-ens
    egen bilde-kobling, se D:\\rorinspektor\\training\\SETUP.md) fremfor
    rapportens innebygde thumbnail, med thumbnail som reserve."""
    findings = json.loads(Path(findings_path).read_text(encoding="utf-8"))
    findings_root = Path(findings_path).parent

    records = []
    counts = Counter()
    skipped_no_mapping = 0
    for i, f in enumerate(findings):
        kode = f["kode"]
        row = mapping.get(kode)
        if row is None or not parse_bool(row.get("include_in_training")):
            skipped_no_mapping += 1
            continue
        target_kode = (row.get("target_kode") or "").strip()
        if not target_kode:
            skipped_no_mapping += 1
            continue

        src_rel = f.get("video_frame") or f.get("image")
        if not src_rel:
            continue
        src_path = findings_root / src_rel
        if not src_path.exists():
            continue

        dest_name = f"report_{i:04d}.jpg"
        dest = images_out_dir / dest_name
        shutil.copy(src_path, dest)

        klokke = str(f.get("klokke_fra")) if f.get("klokke_fra") else "12"
        observasjoner = [{
            "kode": target_kode,
            "grad": f.get("gradering") or 3,
            "klokke": klokke,
            "merknad": f.get("observasjon") or "",
            "confidence": 90,
        }]
        records.append(sharegpt_record(f"images/{dest_name}", observasjoner))
        counts[f"report:{kode}->{target_kode}"] += 1

    if skipped_no_mapping:
        print(f"MERK: {skipped_no_mapping} rapportfunn hoppet over (kode ikke i mapping-CSV eller ekskludert).")

    return records, counts


def split_val(records, frac, seed):
    """Hold out a fraction BEFORE oversampling — oversampling after would leak
    near-duplicate images across train/val and make val loss meaningless."""
    if not records or frac <= 0:
        return records, []
    rng = random.Random(seed)
    shuffled = records[:]
    rng.shuffle(shuffled)
    n_val = max(1, int(len(shuffled) * frac)) if len(shuffled) >= 4 else 0
    return shuffled[n_val:], shuffled[:n_val]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mapping", required=True)
    ap.add_argument("--zapit-dir", required=True)
    ap.add_argument("--zapit-cap", type=int, default=ZAPIT_CAP_DEFAULT,
                     help="Maks bilder per zapit-klasse (0 = ingen cap). Reduserer klasseskjevhet uten å oversample de små.")
    ap.add_argument("--app-dataset", default=None)
    ap.add_argument("--normal-dir", default=r"D:\rorinspektor\training_run",
                     help="Mappe med tidligere generert training_run/ (images/train|val/bg_*.jpg = normale, avviksfrie bilder). Tom streng for å slå av.")
    ap.add_argument("--reports-findings", default=r"C:\rorinspektor-training\reports_parsed\findings_with_video.json",
                     help="findings_with_video.json fra parse_reports.py + match_videos.py. Tom streng for å slå av.")
    ap.add_argument("--videos-dir", default=r"C:\Users\caspe\Downloads\Zapit_Videoer",
                     help="Mappe med bulk-nedlastede videoer uten rapport — brukes til svake 'normal'-frames. Tom streng for å slå av.")
    ap.add_argument("--video-normal-frames", type=int, default=2, help="Antall frames å hente per umerket video.")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    out_dir = Path(args.out)
    images_out_dir = out_dir / "images"
    images_out_dir.mkdir(parents=True, exist_ok=True)

    mapping = load_mapping(args.mapping)
    zapit_records, zapit_counts = build_zapit_examples(mapping, args.zapit_dir, images_out_dir, args.zapit_cap)
    zapit_train, zapit_val = split_val(zapit_records, VAL_FRACTION, seed=1)

    normal_records_raw = []
    if args.normal_dir:
        normal_records_raw = build_normal_examples(args.normal_dir, images_out_dir)
    normal_train_raw, normal_val = split_val(normal_records_raw, VAL_FRACTION, seed=2)
    normal_train = normal_train_raw * OVERSAMPLE_NORMAL

    app_records = []
    app_normal_count = 0
    if args.app_dataset:
        app_records, app_normal_count, _ = build_app_examples(args.app_dataset, images_out_dir)
    app_train_raw, app_val = split_val(app_records, VAL_FRACTION, seed=3)
    app_train = app_train_raw * OVERSAMPLE_APP

    report_records_raw = []
    report_counts = Counter()
    if args.reports_findings and Path(args.reports_findings).exists():
        report_records_raw, report_counts = build_report_examples(mapping, args.reports_findings, images_out_dir)
    report_train_raw, report_val = split_val(report_records_raw, VAL_FRACTION, seed=4)

    def record_kode(rec):
        return json.loads(rec["messages"][1]["content"])["observasjoner"][0]["kode"]

    report_class_counts = Counter(record_kode(r) for r in report_train_raw)
    report_oversample_factors = {
        k: min(REPORT_OVERSAMPLE_MAX, max(1, round(REPORT_TARGET_PER_CLASS / n)))
        for k, n in report_class_counts.items()
    }
    report_train = []
    for r in report_train_raw:
        report_train.extend([r] * report_oversample_factors[record_kode(r)])

    video_normal_raw = []
    covered_addresses = []
    if args.reports_findings and Path(args.reports_findings).exists():
        findings_all = json.loads(Path(args.reports_findings).read_text(encoding="utf-8"))
        covered_addresses = list({f["address"] for f in findings_all})
    if args.videos_dir:
        video_normal_raw = build_video_normal_examples(args.videos_dir, covered_addresses, images_out_dir, args.video_normal_frames)
    video_normal_train_raw, video_normal_val = split_val(video_normal_raw, VAL_FRACTION, seed=5)
    video_normal_train = video_normal_train_raw * OVERSAMPLE_VIDEO_NORMAL

    all_train = zapit_train + normal_train + app_train + report_train + video_normal_train
    all_val = zapit_val + normal_val + app_val + report_val + video_normal_val
    random.seed(0)
    random.shuffle(all_train)
    random.shuffle(all_val)

    jsonl_path = out_dir / "vlm_sft.jsonl"
    with open(jsonl_path, "w", encoding="utf-8") as f:
        for r in all_train:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    val_path = out_dir / "vlm_val.jsonl"
    with open(val_path, "w", encoding="utf-8") as f:
        for r in all_val:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    dataset_info = {
        "vlm_sft": {
            "file_name": "vlm_sft.jsonl",
            "formatting": "sharegpt",
            "columns": {"messages": "messages", "images": "images"},
            "tags": {
                "role_tag": "role", "content_tag": "content",
                "user_tag": "user", "assistant_tag": "assistant",
            },
        }
    }
    (out_dir / "dataset_info.json").write_text(json.dumps(dataset_info, indent=2, ensure_ascii=False), encoding="utf-8")

    total_normal = len(normal_train) + len(video_normal_train) + (app_normal_count and app_normal_count * OVERSAMPLE_APP or 0)
    print(f"\nSkrev {len(all_train)} treningseksempler til {jsonl_path}")
    print(f"Skrev {len(all_val)} valideringseksempler (holdt utenfor oversampling) til {val_path}")
    print(f"  - {len(zapit_train)} fra zapit_bilder (cap={args.zapit_cap or 'ingen'}, svakt merket, confidence=50) [{len(zapit_val)} i val]")
    print(f"  - {len(normal_train)} 'normal' fra {args.normal_dir or '(av)'} ({OVERSAMPLE_NORMAL}x oversamplet) [{len(normal_val)} i val]")
    print(f"  - {len(video_normal_train)} 'normal' fra umerkede videoer ({OVERSAMPLE_VIDEO_NORMAL}x oversamplet av {len(video_normal_train_raw)} unike) [{len(video_normal_val)} i val]")
    print(f"  - {len(app_train)} fra app-datasett ({OVERSAMPLE_APP}x oversamplet) [{len(app_val)} i val]")
    print(f"  - {len(report_train)} fra ekte PDF-rapporter+video (per-klasse balansert, mål={REPORT_TARGET_PER_CLASS}/klasse, "
          f"maks {REPORT_OVERSAMPLE_MAX}x, av {len(report_train_raw)} unike, confidence=90 — høyest tillit av alle kildene) [{len(report_val)} i val]")
    if report_class_counts:
        print("  Oversamplingsfaktor per WRc-kode (rapportfunn):")
        for k in sorted(report_class_counts, key=lambda x: -report_class_counts[x]):
            print(f"    {k:6s} {report_class_counts[k]:3d} unike -> {report_oversample_factors[k]:2d}x -> {report_class_counts[k] * report_oversample_factors[k]}")
    print(f"  - totalt 'normal' (ingen avvik)-treningseksempler: {total_normal} ({100 * total_normal / len(all_train):.1f}% av treningssettet)")
    print("\nFordeling zapit_bilder -> WRc-kode (etter cap):")
    for k, v in sorted(zapit_counts.items(), key=lambda x: -x[1]):
        print(f"  {k:30s} {v}")
    if report_counts:
        print("\nFordeling ekte rapporter -> WRc-kode:")
        for k, v in sorted(report_counts.items(), key=lambda x: -x[1]):
            print(f"  {k:30s} {v}")

    if total_normal == 0:
        print(
            "\nADVARSEL: Ingen 'normal' (ingen avvik)-eksempler i det hele tatt. "
            "Modellen vil mangle negativt treningssignal og kan bli forutinntatt "
            "mot alltid å rapportere et avvik."
        )


if __name__ == "__main__":
    main()
