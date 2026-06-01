#!/usr/bin/env python3
"""
Bygger YOLOv8-datasett fra bilder lastet ned fra zapit.no.
Kjøres etter at scripts/fetch_zapit_reports.py er fullført.

Bruk:
  python3 scripts/build_yolo_dataset.py [--src /sti/til/bilder] [--out yolo_dataset]
"""
import argparse
import json
import random
import shutil
from pathlib import Path
from collections import Counter

# ── Kodemappe: zapit-kode → YOLO-klassenavn ───────────────────────────────────
# Koder som IKKE er defekter hoppes over automatisk (ikke med i CODE_MAP).
# Hoppet over:
#   RE  = Retningsendring       (ikke en defekt)
#   KM  = Kum/kumtype           (ikke en defekt)
#   ME  = Materialendring       (ikke en defekt)
#   DE  = Dimensjonsendring     (ikke en defekt)
#   OG  = Overgang bunnledning  (ikke en defekt)
#   SI  = Retningsmarkør        (ikke en defekt)
#   PR  = Punktreparasjon       (reparert – ikke aktiv defekt)
#   SP  = Synlig pakning        (tvetydig, for lite data)
#   SM  = Sedimenter            → avleiring (DEB)  — aktivert nedenfor

CODE_MAP: dict[str, str] = {
    # Vann og infiltrasjon
    "VN": "vannlinje",       # Vannivå / oppstuvning            → VAA
    "VT": "vannlinje",       # Vannivå tilkobling               → VAA
    "IF": "innfiltrasjon",   # Innfiltrasjon / lekkasje         → IAA
    "IA": "innfiltrasjon",   # Inspeksjon avbrutt pga. vann     → IAA
    "IU": "innfiltrasjon",   # Innsig / utlekk                  → IAA
    "IS": "skjot_infiltr",   # Innsig i skjøt                   → JAC

    # Strukturelle skader
    "RB": "rorbrudd",        # Rørbrudd                         → BAB
    "SB": "sprekk_lang",     # Sprekker / Brudd                 → CRL
    "SR": "sprekk_lang",     # Sprekker (ring / langsgående)    → CRL
    "DF": "deformasjon",     # Deformasjon                      → DAF
    "FS": "feilstilling",    # Feilstilling                     → MSA
    "OF": "overflateskade",  # Overflateskade                   → CCB
    "PF": "overflateskade",  # Produksjonsfeil – overflateskade → CCB

    # Stikkledning / tilkobling
    "TK": "stikkledning",    # Tilkobling stikkledning          → LCA
    "IR": "stikkl_forsk",    # Innstukket rør (forskjøvet)      → LCB

    # Avleiring / hinder / rot
    "UB": "avleiring_fast",  # Rust / fett / sedimenter (fast)  → DEH
    "SM": "avleiring",       # Sedimenter (løse)                → DEB
    "HI": "hinder_fast",     # Hindring / hinder                → OBA
    "RØ": "rotinntrenging",  # Røtter                           → RSA
    "KS": "korrosjon",       # Korrosjon / slitasje             → CCF
}

# Klasseliste – MÅ stemme 100 % med server/main.py CLASS_MAP (ID-rekkefølge)
CLASS_NAMES: list[str] = [
    "sprekk_lang", "sprekk_tverr", "rorbrudd", "hull", "avskalling", "gjengroing",
    "rotinntrenging", "deformasjon", "deformasjon_v", "deformasjon_h", "svanke",
    "feilstilling", "korrugering", "korrosjon", "overflateskade", "avleiring",
    "avleiring_fast", "cement_utstikk", "hinder_fast", "hinder_avleiret",
    "fremmedlegeme", "skjot_forsk", "apen_skjot", "mangelfull_skjot", "skjot_infiltr",
    "stikkledning", "stikkl_forsk", "stikkl_skadet", "innfiltrasjon", "vannlinje",
]
CLASS_TO_ID = {n: i for i, n in enumerate(CLASS_NAMES)}

MIN_PER_CLASS = 5  # klasser med færre bilder droppes


def build(src: Path, dest: Path, val_split: float = 0.2, seed: int = 42) -> None:
    random.seed(seed)

    entries: list[tuple[Path, str]] = []
    skipped_codes: dict[str, int] = {}

    for code_dir in sorted(src.iterdir()):
        if not code_dir.is_dir():
            continue
        code = code_dir.name
        yolo_class = CODE_MAP.get(code)
        jpgs = list(code_dir.glob("*.jpg"))
        if not jpgs:
            continue
        if not yolo_class:
            skipped_codes[code] = len(jpgs)
            continue
        for img in jpgs:
            entries.append((img, yolo_class))

    if not entries:
        raise SystemExit("Ingen bilder funnet. Kjør scripts/fetch_zapit_reports.py først.")

    # Dropp klasser med for få eksempler
    counts = Counter(cls for _, cls in entries)
    valid  = {cls for cls, n in counts.items() if n >= MIN_PER_CLASS}
    dropped = {cls: n for cls, n in counts.items() if cls not in valid}
    entries = [(p, cls) for p, cls in entries if cls in valid]

    print(f"\n{'='*55}")
    print(f"Totalt bilder (etter filtrering):  {len(entries)}")
    print(f"Aktive klasser:                    {len(valid)}")

    if dropped:
        print(f"Droppet (< {MIN_PER_CLASS} bilder):           {dropped}")
    if skipped_codes:
        skipped_str = ", ".join(f"{k}:{v}" for k, v in sorted(skipped_codes.items()))
        print(f"Koder ikke-defekt / ukjent:        {skipped_str}")

    print(f"\nKlassefordeling:")
    final_counts = Counter(cls for _, cls in entries)
    for cls, n in sorted(final_counts.items(), key=lambda x: -x[1]):
        bar = "█" * min(40, max(1, n // max(1, len(entries) // 200)))
        print(f"  {cls:<22} {n:>4}  {bar}")

    # Stratifisert 80/20-split per klasse
    by_class: dict[str, list[Path]] = {}
    for p, cls in entries:
        by_class.setdefault(cls, []).append(p)

    train_set: list[tuple[Path, str]] = []
    val_set:   list[tuple[Path, str]] = []
    for cls, paths in by_class.items():
        random.shuffle(paths)
        n_val = max(1, int(len(paths) * val_split))
        val_set   += [(p, cls) for p in paths[:n_val]]
        train_set += [(p, cls) for p in paths[n_val:]]

    print(f"\nTrening: {len(train_set)}  |  Validering: {len(val_set)}")
    print(f"{'='*55}")

    # Opprett mappestruktur
    for split in ("train", "val"):
        (dest / "images" / split).mkdir(parents=True, exist_ok=True)
        (dest / "labels" / split).mkdir(parents=True, exist_ok=True)

    def write_split(items: list[tuple[Path, str]], split: str) -> None:
        for i, (img_path, cls_name) in enumerate(items):
            cls_id = CLASS_TO_ID[cls_name]
            shutil.copy2(img_path, dest / "images" / split / f"{split}_{i:05d}.jpg")
            # Hel-bilde bounding box i YOLO-format: cls cx cy w h
            (dest / "labels" / split / f"{split}_{i:05d}.txt").write_text(
                f"{cls_id} 0.5 0.5 0.9 0.9\n"
            )

    write_split(train_set, "train")
    write_split(val_set,   "val")

    # data.yaml
    (dest / "data.yaml").write_text(
        f"path: {dest.absolute()}\n"
        f"train: images/train\n"
        f"val:   images/val\n"
        f"nc: {len(CLASS_NAMES)}\n"
        f"names: {json.dumps(CLASS_NAMES)}\n"
        f"\n"
        f"# Aktive klasser i dette datasettet:\n"
        f"# {json.dumps(sorted(valid, key=lambda c: CLASS_TO_ID[c]))}\n"
    )

    # Metadata
    (dest / "dataset_meta.json").write_text(json.dumps({
        "total":              len(entries),
        "train":              len(train_set),
        "val":                len(val_set),
        "nc":                 len(CLASS_NAMES),
        "active_classes":     sorted(valid, key=lambda c: CLASS_TO_ID[c]),
        "class_distribution": dict(final_counts),
        "code_mapping":       CODE_MAP,
        "skipped_codes":      skipped_codes,
    }, ensure_ascii=False, indent=2))

    print(f"\nDataset lagret:  {dest.absolute()}")
    print(f"\nTrening (CLI):")
    print(f"  yolo train model=yolov8n.pt data={dest.absolute()}/data.yaml \\")
    print(f"       epochs=50 imgsz=640 batch=16")
    print(f"\nEller via FastAPI-serveren (server/main.py) – send POST /train.")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--src", default="/tmp/zapit_rapporter",
                   help="Mappe med nedlastede bilder (undermapper per kode)")
    p.add_argument("--out", default="yolo_dataset",
                   help="Navn på utmappe (relativ til prosjektrot)")
    p.add_argument("--val-split", type=float, default=0.2)
    p.add_argument("--seed",      type=int,   default=42)
    args = p.parse_args()

    src  = Path(args.src)
    dest = Path(__file__).parent.parent / args.out

    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)

    build(src, dest, args.val_split, args.seed)
