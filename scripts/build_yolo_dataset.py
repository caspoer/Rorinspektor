#!/usr/bin/env python3
"""
Build a YOLOv8 dataset from downloaded zapit images.
Maps zapit observation codes → YOLO class names.
Output: /home/user/Rorinspektor/yolo_dataset/ (YOLO directory structure)
"""
import shutil, random, json
from pathlib import Path

SRC  = Path("/tmp/zapit_rapporter")
DEST = Path("/home/user/Rorinspektor/yolo_dataset")

# Mapping: zapit code → YOLO class name (from src/constants/observations.js + server CLASS_MAP)
# Codes that are not defects are excluded.
CODE_MAP = {
    "VN": "vannlinje",        # Vannivå/oppstuvning       → VAA
    "IF": "innfiltrasjon",    # Innfiltrasjon/lekkasje    → IAA
    "DF": "deformasjon",      # Deformasjon               → DAF
    "HI": "hinder_fast",      # Hindring                  → OBA
    "KS": "korrosjon",        # Korrosjon/slitasje        → CCF
    "OF": "overflateskade",   # Overflateskade            → CCB
    "RØ": "rotinntrenging",   # Røtter                    → RSA
    "SR": "sprekk_lang",      # Sprekker                  → CRL
    "SB": "sprekk_lang",      # Sprekker/Brudd            → CRL
    "TK": "stikkledning",     # Tilkobling stikkledning   → LCA
    "FS": "feilstilling",     # Feilstilling              → MSA
    "UB": "avleiring_fast",   # Rust/fett/sedimenter      → DEH
    "RB": "rorbrudd",         # Rørbrudd                  → BAB
    "IA": "innfiltrasjon",    # Inspeksjon avbrutt (vann) → IAA
    # Skip: RE (retningsendring), KM (kum), ME (materialendring), SP (synlig pakning), UKJENT
}

CLASS_NAMES = [
    "sprekk_lang", "sprekk_tverr", "rorbrudd", "hull", "avskalling", "gjengroing",
    "rotinntrenging", "deformasjon", "deformasjon_v", "deformasjon_h", "svanke",
    "feilstilling", "korrugering", "korrosjon", "overflateskade", "avleiring",
    "avleiring_fast", "cement_utstikk", "hinder_fast", "hinder_avleiret",
    "fremmedlegeme", "skjot_forsk", "apen_skjot", "mangelfull_skjot", "skjot_infiltr",
    "stikkledning", "stikkl_forsk", "stikkl_skadet", "innfiltrasjon", "vannlinje",
]
CLASS_TO_ID = {n: i for i, n in enumerate(CLASS_NAMES)}

# Setup dirs
for split in ("train", "val"):
    (DEST / "images" / split).mkdir(parents=True, exist_ok=True)
    (DEST / "labels" / split).mkdir(parents=True, exist_ok=True)

# Collect all images with their class
entries = []
skipped_codes = set()
for code, yolo_class in CODE_MAP.items():
    src_dir = SRC / code
    if not src_dir.exists():
        continue
    for img_path in src_dir.glob("*.jpg"):
        entries.append((img_path, yolo_class))

# Report skipped codes
for d in SRC.iterdir():
    if d.is_dir() and d.name not in CODE_MAP and d.name not in ("UKJENT",):
        imgs = list(d.glob("*.jpg"))
        if imgs:
            skipped_codes.add(f"{d.name}({len(imgs)})")

print(f"Totalt bilder til dataset: {len(entries)}")
print(f"Koder uten mapping (skippes): {', '.join(sorted(skipped_codes)) or 'ingen'}")

if not entries:
    print("Ingen bilder funnet! Kjør fetch-scriptet først.")
    exit(1)

# Class distribution
dist = {}
for _, cls in entries:
    dist[cls] = dist.get(cls, 0) + 1
print("\nKlassefordeling:")
for cls, cnt in sorted(dist.items(), key=lambda x: -x[1]):
    print(f"  {cls}: {cnt}")

# Shuffle and split 80/20
random.seed(42)
random.shuffle(entries)
split_idx = max(1, int(len(entries) * 0.8))
train_set = entries[:split_idx]
val_set   = entries[split_idx:] if len(entries) > 1 else entries[:1]

print(f"\nTrening: {len(train_set)} | Validering: {len(val_set)}")

def write_set(items, split):
    for i, (img_path, cls_name) in enumerate(items):
        cls_id = CLASS_TO_ID[cls_name]
        dest_img = DEST / "images" / split / f"{split}_{i:05d}.jpg"
        dest_lbl = DEST / "labels"  / split / f"{split}_{i:05d}.txt"
        shutil.copy2(img_path, dest_img)
        # Whole-image bounding box (same as server/main.py)
        dest_lbl.write_text(f"{cls_id} 0.5 0.5 0.9 0.9\n")

write_set(train_set, "train")
write_set(val_set,   "val")

# Write data.yaml
yaml_content = f"""path: {DEST.absolute()}
train: images/train
val: images/val
nc: {len(CLASS_NAMES)}
names: {json.dumps(CLASS_NAMES)}
"""
(DEST / "data.yaml").write_text(yaml_content)

# Write metadata
meta = {
    "total_images": len(entries),
    "train": len(train_set),
    "val": len(val_set),
    "classes": len(CLASS_NAMES),
    "class_distribution": dist,
    "code_mapping": CODE_MAP,
    "skipped_codes": list(skipped_codes),
}
with open(DEST / "dataset_meta.json", "w", encoding="utf-8") as f:
    json.dump(meta, f, ensure_ascii=False, indent=2)

print(f"\nDataset bygget i: {DEST}")
print(f"Bruk data.yaml for YOLOv8-trening:")
print(f"  yolo train model=yolov8n.pt data={DEST}/data.yaml epochs=50 imgsz=640")
