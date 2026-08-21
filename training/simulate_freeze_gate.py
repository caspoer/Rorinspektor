"""Evaluate the fp-tk-re-v1 freeze gate offline, before any database exists.

The authoritative gate lives in ``app_server/server.mjs`` (``frozenDatasetManifest``)
and is mirrored in ``server/dataset_preparation.py``.  Neither can run without a
populated SQLite database, so this reproduces the same arithmetic directly from
the candidate image sources.  The policy itself is always read from
``server/dataset_taxonomies.json`` so it cannot drift from the contract.

The split is byte-for-byte the server's rule::

    bucket = sha256(f"{seed}:{group}") % 100      # <70 train, <85 val, else test

Sources can be combined:

* ``--yolo-source DIR`` with ``--source-class ID=name`` reads a YOLO project
  (``labels/*.txt`` plus ``images/``); an empty label file is a candidate
  negative.  Repeat the flag to combine projects; with ``--first-source-wins``
  an earlier project's label overrides a later one for the same stem, which is
  how a reannotation queue supersedes the original project it was cut from.
* ``--negatives DIR`` reads a directory of operator-approved normal images as
  explicit confirmed negatives.
* ``--manifest FILE`` reads a review-queue import manifest and uses only the
  items whose decision is a positive finding or ``NEGATIVE``.

Nothing is written anywhere; this only reports.
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TAXONOMIES = REPO_ROOT / "server" / "dataset_taxonomies.json"
IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".bmp", ".webp")

# Same limits as normalize_bbox in scripts/build_review_queue_manifest.py and
# MAX_BOX_AREA / MAX_BOX_SIDE in server/dataset_preparation.py.  A box outside
# these never reaches a dataset, so counting it would overstate the inventory.
MAX_BOX_SIDE = 0.90
MAX_BOX_AREA = 0.45


def box_passes_gate(cx: float, cy: float, w: float, h: float) -> bool:
    if not (0 < w <= MAX_BOX_SIDE and 0 < h <= MAX_BOX_SIDE):
        return False
    if w * h > MAX_BOX_AREA:
        return False
    return not (cx - w / 2 < 0 or cx + w / 2 > 1 or cy - h / 2 < 0 or cy + h / 2 > 1)


class Item:
    __slots__ = ("key", "group", "digest", "negative", "classes", "origin")

    def __init__(self, key, group, digest, negative, classes, origin):
        self.key = key
        self.group = group
        self.digest = digest
        self.negative = negative
        self.classes = classes            # {className: box count}
        self.origin = origin


def load_policy(taxonomy_version: str):
    data = json.loads(TAXONOMIES.read_text(encoding="utf-8"))
    taxonomy = data["taxonomies"].get(taxonomy_version)
    if taxonomy is None:
        raise SystemExit(f"Ukjent taksonomi: {taxonomy_version}")
    class_names = list(taxonomy["classMap"].values())
    return taxonomy["freezePolicy"], class_names


def split_for_group(group: str, seed: int) -> str:
    bucket = int(hashlib.sha256(f"{seed}:{group}".encode("utf-8")).hexdigest(), 16) % 100
    if bucket < 70:
        return "train"
    if bucket < 85:
        return "val"
    return "test"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def group_for_stem(stem: str) -> str:
    """The AM/job prefix is one inspection group, as in training/dataset_audit.py."""
    return stem.split("_", 1)[0]


def read_yolo_source(root: Path, class_by_id: dict[int, str], hash_images: bool,
                     empty_is_negative: bool = False) -> list[Item]:
    labels, images = root / "labels", root / "images"
    if not labels.is_dir():
        raise SystemExit(f"Fant ingen labels/ under {root}")
    by_stem = {}
    for path in images.iterdir() if images.is_dir() else []:
        if path.suffix.lower() in IMAGE_SUFFIXES:
            by_stem.setdefault(path.stem, path)

    items = []
    rejected = collections.Counter()
    for label in sorted(labels.glob("*.txt")):
        text = label.read_text(encoding="utf-8", errors="ignore").strip()
        counts = collections.Counter()
        for line in text.splitlines():
            parts = line.split()
            if not parts:
                continue
            name = class_by_id.get(int(parts[0]))
            if not name:
                continue
            if len(parts) == 5 and not box_passes_gate(*(float(v) for v in parts[1:])):
                rejected[name] += 1
                continue
            counts[name] += 1
        image = by_stem.get(label.stem)
        if image is None:
            continue
        # A label file with rows only for classes we do not map is neither a
        # positive nor a confirmed negative; it must not become either.
        if text and not counts:
            continue
        if not text and not empty_is_negative:
            # Project rule: an unlabelled image is never automatically a
            # negative.  Only an explicit operator confirmation makes one.
            continue
        items.append(Item(
            key=label.stem,
            group=group_for_stem(label.stem),
            digest=sha256_file(image) if hash_images else f"NOHASH:{label.stem}",
            negative=not text,
            classes=dict(counts),
            origin=root.name,
        ))
    if rejected:
        print(f"  {root.name}: {sum(rejected.values())} bokser avvist av geometrigaten "
              f"({', '.join(f'{k}={v}' for k, v in sorted(rejected.items()))})")
    return items


def read_manifest(path: Path, hash_images: bool) -> list[Item]:
    data = json.loads(path.read_text(encoding="utf-8"))
    items = []
    for entry in data["items"]:
        decision = entry.get("decision")
        if decision not in {"TKx1", "TKx2", "REx1", "NEGATIVE"}:
            continue
        counts = collections.Counter(a["className"] for a in entry.get("annotations", []))
        image = Path(entry["sourceImagePath"])
        items.append(Item(
            key=entry["reviewId"],
            group=entry["inspectionGroup"].lstrip("#"),
            digest=(entry.get("sourceImageSha256")
                    or (sha256_file(image) if hash_images and image.is_file() else f"NOHASH:{entry['reviewId']}")),
            negative=decision == "NEGATIVE",
            classes=dict(counts),
            origin=path.name,
        ))
    return items


def cap_class(items: list[Item], class_name: str, cap: int,
              protect: str = "") -> tuple[list[Item], list[str]]:
    """Drop whole inspection groups until the class is at or under the cap.

    Groups are dropped largest-first by deterministic sort so the result is
    reproducible, and a group is never split across the cap boundary.  Groups
    that also carry another class are kept, so capping cannot silently starve
    a second class.  Groups holding an item whose origin matches ``protect``
    are never dropped, so operator-reviewed ground truth survives a cap meant
    to thin out bulk material.
    """
    other = [c for c in {k for it in items for k in it.classes} if c != class_name]
    per_group = collections.Counter()
    mixed = set()
    protected = set()
    for it in items:
        per_group[it.group] += it.classes.get(class_name, 0)
        if any(it.classes.get(c) for c in other):
            mixed.add(it.group)
        if protect and protect in it.origin:
            protected.add(it.group)
    total = sum(per_group.values())
    droppable = sorted((g for g in per_group
                        if g not in mixed and g not in protected and per_group[g]),
                       key=lambda g: (-per_group[g], g))
    dropped = []
    for group in droppable:
        if total <= cap:
            break
        total -= per_group[group]
        dropped.append(group)
    keep = {g for g in per_group if g not in set(dropped)}
    return [it for it in items if it.group in keep or not it.classes.get(class_name)], dropped


def evaluate(items: list[Item], seed: int, policy: dict, class_names: list[str]):
    """Return (ok, [feilmeldinger], detaljer) using the server's exact checks."""
    errors = []
    class_counts = {name: 0 for name in class_names}
    negatives = 0
    seen = {}
    stats = {s: {"images": 0, "groups": set(), "negatives": 0,
                 "classes": {n: 0 for n in class_names}} for s in ("train", "val", "test")}

    for it in items:
        prior = seen.get(it.digest)
        if prior is not None:
            errors.append(f"Datasettet inneholder identiske bilder ({prior} og {it.key}).")
            continue
        seen[it.digest] = it.key
        split = split_for_group(it.group, seed)
        st = stats[split]
        st["images"] += 1
        st["groups"].add(it.group)
        if it.negative:
            negatives += 1
            st["negatives"] += 1
        for name, n in it.classes.items():
            class_counts[name] += n
            st["classes"][name] += n

    too_small = [(n, c) for n, c in class_counts.items() if c < policy["minBoxesPerClass"]]
    if too_small:
        errors.append(f"Minst {policy['minBoxesPerClass']} bokser kreves per klasse: "
                      + ", ".join(f"{n}={c}" for n, c in too_small) + ".")
    if min(class_counts.values(), default=0) > 0:
        ratio = max(class_counts.values()) / min(class_counts.values())
        if ratio > policy["maxClassRatio"]:
            errors.append(f"Klasseubalansen er {ratio:.2f}:1; maksimum er {policy['maxClassRatio']}:1.")
    else:
        ratio = float("inf")
    if negatives < policy["minConfirmedNegatives"]:
        errors.append(f"Minst {policy['minConfirmedNegatives']} eksplisitt bekreftede "
                      f"normalbilder kreves; fant {negatives}.")
    for split, st in stats.items():
        missing = [n for n, c in st["classes"].items() if c == 0] if policy["requireEveryClassInEverySplit"] else []
        if policy["requireNegativesInEverySplit"] and st["negatives"] == 0:
            missing.append("normalbilder")
        if missing:
            errors.append(f"{split} mangler {', '.join(missing)}; samle flere uavhengige inspeksjonsgrupper.")

    return not errors, errors, {"classCounts": class_counts, "confirmedNegatives": negatives,
                                "ratio": ratio, "splits": stats}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--yolo-source", type=Path, action="append", default=[])
    ap.add_argument("--source-class", action="append", default=[],
                    help="Kilde-klasseid til taksonomiklasse, f.eks. 3=stikkledning")
    ap.add_argument("--manifest", type=Path, action="append", default=[])
    ap.add_argument("--negatives", type=Path, action="append", default=[],
                    help="Katalog med operatorgodkjente normalbilder")
    ap.add_argument("--empty-label-as-negative", action="store_true",
                    help="Tell tom labelfil som bekreftet negativ (bryter prosjektregelen; av som standard)")
    ap.add_argument("--first-source-wins", action="store_true",
                    help="Ved samme filnavn vinner den forste --yolo-source")
    ap.add_argument("--taxonomy", default="fp-tk-re-v1")
    ap.add_argument("--cap", action="append", default=[],
                    help="Tak for en klasse, f.eks. retningsendring=60")
    ap.add_argument("--protect-origin", default="",
                    help="Kilder som aldri kappes, f.eks. manifest")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--seed-sweep", default="", help="Sveip frø, f.eks. 0:500")
    ap.add_argument("--no-hash", action="store_true", help="Hopp over bildehashing (raskere, men finner ikke duplikater)")
    args = ap.parse_args()

    policy, class_names = load_policy(args.taxonomy)
    class_by_id = {}
    for spec in args.source_class:
        cid, _, name = spec.partition("=")
        if name not in class_names:
            raise SystemExit(f"{name!r} finnes ikke i {args.taxonomy}: {class_names}")
        class_by_id[int(cid)] = name

    items: list[Item] = []
    seen_stems: set[str] = set()
    for root in args.yolo_source:
        batch = read_yolo_source(root, class_by_id, not args.no_hash, args.empty_label_as_negative)
        if args.first_source_wins:
            batch = [it for it in batch if it.key not in seen_stems]
        # Claim every stem the source has a label file for, including the empty
        # ones.  An empty label in a reannotation queue is the operator's
        # decision that the image holds no observation, so a later source must
        # not reintroduce the box that was deliberately deleted.
        seen_stems.update(p.stem for p in (root / "labels").glob("*.txt"))
        items += batch
    for root in args.negatives:
        for image in sorted(root.iterdir()):
            if image.suffix.lower() in IMAGE_SUFFIXES:
                items.append(Item(image.stem, group_for_stem(image.stem),
                                  sha256_file(image) if not args.no_hash else f"NOHASH:{image.stem}",
                                  True, {}, root.name))
    for path in args.manifest:
        items += read_manifest(path, not args.no_hash)
    if not items:
        raise SystemExit("Ingen poster lest inn.")

    print(f"Taksonomi {args.taxonomy}: {class_names}")
    print(f"Frysepolicy: {json.dumps(policy, ensure_ascii=False)}\n")

    by_origin = collections.Counter(it.origin for it in items)
    print("=== BEHOLDNING ===")
    for origin, n in by_origin.most_common():
        print(f"  {origin}: {n} poster")
    totals = {n: sum(it.classes.get(n, 0) for it in items) for n in class_names}
    groups = {n: {it.group for it in items if it.classes.get(n)} for n in class_names}
    print(f"  negative (kandidater): {sum(1 for it in items if it.negative)}")
    for n in class_names:
        print(f"  {n}: {totals[n]} bokser i {len(groups[n])} grupper")
    print(f"  unike inspeksjonsgrupper totalt: {len({it.group for it in items})}")

    for spec in args.cap:
        name, _, raw = spec.partition("=")
        items, dropped = cap_class(items, name, int(raw), args.protect_origin)
        print(f"\nTak {name} <= {raw}: droppet {len(dropped)} grupper "
              f"({', '.join(dropped[:8])}{' ...' if len(dropped) > 8 else ''})")
        print(f"  {name} etter tak: {sum(it.classes.get(name, 0) for it in items)} bokser")

    print(f"\n=== GATE MED FRO {args.seed} ===")
    ok, errors, detail = evaluate(items, args.seed, policy, class_names)
    print(f"  klassebokser: {detail['classCounts']}   forhold: "
          f"{'uendelig' if detail['ratio'] == float('inf') else format(detail['ratio'], '.2f')}:1")
    print(f"  bekreftede negative: {detail['confirmedNegatives']}")
    for split, st in detail["splits"].items():
        print(f"  {split:5s} bilder={st['images']:4d} grupper={len(st['groups']):3d} "
              f"negative={st['negatives']:3d} klasser={st['classes']}")
    print(f"  RESULTAT: {'BESTATT' if ok else 'IKKE BESTATT'}")
    for e in errors:
        print(f"    - {e}")

    if args.seed_sweep:
        lo, _, hi = args.seed_sweep.partition(":")
        passing, reasons = [], collections.Counter()
        for seed in range(int(lo), int(hi)):
            good, errs, _ = evaluate(items, seed, policy, class_names)
            if good:
                passing.append(seed)
            else:
                for e in errs:
                    reasons[e.split(";")[0].split("(")[0].strip()] += 1
        span = int(hi) - int(lo)
        print(f"\n=== FRO-SVEIP {lo}:{hi} ===")
        print(f"  {len(passing)} av {span} fro bestar" + (f": {passing[:20]}" if passing else ""))
        if not passing:
            print("  hyppigste arsaker:")
            for reason, n in reasons.most_common(6):
                print(f"    {n:4d}x  {reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
