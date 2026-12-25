"""Local image/video review app. Run: python training/review_app.py --help"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import mimetypes
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import cv2

ROOT = Path(__file__).resolve().parent.parent
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
VIDEO_EXT = {".mp4", ".avi", ".mov", ".mkv"}
DECISIONS = {"", "TK", "RE", "RB", "FS", "ANNET_AVVIK", "CONFIRMED_NEGATIVE", "EXCLUDE", "UNRESOLVED"}
BOX_CLASSES = {"TK", "RE", "RB", "FS", "ANNET_AVVIK"}
DEFAULT_VIDEO_ROOT = Path("D:/zapit_videoer")
UNKNOWN_GROUP_PREFIX = "G-UNKNOWN-"
FILE_ATTRIBUTE_OFFLINE = 0x1000


def ident(path: Path, extra: str = "") -> str:
    return hashlib.sha256((str(path.resolve()).casefold() + extra).encode()).hexdigest()[:20]


def is_offline(stat_result) -> bool:
    """True for Windows cloud placeholders. Other platforms have no st_file_attributes."""
    return bool(getattr(stat_result, "st_file_attributes", 0) & FILE_ATTRIBUTE_OFFLINE)


class Store:
    def __init__(self, state: Path, frames: Path, inventory: Path | None = None, video_root: Path = DEFAULT_VIDEO_ROOT):
        self.state, self.frames = state, frames
        self.video_root = video_root.resolve()
        self.lock = threading.RLock()
        self.items = json.loads(state.read_text(encoding="utf-8")) if state.exists() else {}
        self.groups = {}
        if inventory:
            with inventory.open(encoding="utf-8-sig", newline="") as source:
                for row in csv.DictReader(source):
                    self.groups[str((self.video_root / row["path"]).resolve()).casefold()] = row["group_id"]

    def unknown_group_count(self) -> int:
        return sum(1 for item in self.items.values()
                   if not item.get("group") or str(item["group"]).startswith(UNKNOWN_GROUP_PREFIX))

    def flush(self):
        self.state.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.items, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.state)

    def add_image(self, path: Path, group: str | None = None, video: Path | None = None, seconds: float | None = None):
        key = ident(path)
        if key not in self.items:
            self.items[key] = {"id": key, "image": str(path.resolve()), "video": str(video.resolve()) if video else "", "seconds": seconds,
                               "group": group or self.groups.get(str(path.resolve()).casefold()) or UNKNOWN_GROUP_PREFIX + key[:8],
                               "decision": "", "boxes": [], "context_checked": False, "note": ""}
        return key

    def add_intake(self, folder: Path, limit: int | None = None):
        folder = folder.resolve()
        candidates = {}
        with (folder / "video_manifest.csv").open(encoding="utf-8-sig", newline="") as source:
            for row in csv.DictReader(source):
                image = (folder / row["relative_frame"]).resolve()
                video = Path(row["source_video"]).resolve()
                seconds = float(row["seconds"])
                group = row["group"].strip()
                if (not image.is_relative_to(folder) or image.suffix.lower() not in IMAGE_EXT
                        or video.suffix.lower() not in VIDEO_EXT or not math.isfinite(seconds) or seconds < 0
                        or not group):
                    raise ValueError("Ugyldig bilde, video, tidspunkt eller gruppe i videomanifestet")
                if not image.is_file() or not video.is_file():
                    continue
                key = ident(image)
                if key not in self.items:
                    candidates.setdefault(key, (image, group, video, seconds))
                if limit is not None and len(candidates) >= limit:
                    break
        for candidate in candidates.values():
            self.add_image(*candidate)
        if candidates:
            self.flush()
        return len(candidates)

    def add_path(self, path: Path, limit: int = 100, every: float = 3.0):
        path = path.resolve()
        if not path.exists():
            raise ValueError("Stien finnes ikke")
        if limit < 1:
            raise ValueError("Maks nye bilder må være minst 1")
        if path.is_dir() and (path / "video_manifest.csv").is_file():
            return self.add_intake(path, limit)
        candidates = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file())
        added = 0
        self.frames.mkdir(parents=True, exist_ok=True)
        for source in candidates:
            if added >= limit:
                break
            if source.suffix.lower() in IMAGE_EXT:
                if ident(source) in self.items:
                    continue
                self.add_image(source)
                added += 1
            elif source.suffix.lower() in VIDEO_EXT:
                if is_offline(source.stat()):
                    continue
                group = self.groups.get(str(source).casefold(), UNKNOWN_GROUP_PREFIX + ident(source)[:8])
                capture = cv2.VideoCapture(str(source))
                if not capture.isOpened():
                    continue
                fps = capture.get(cv2.CAP_PROP_FPS)
                total = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
                if fps > 0:
                    for frame_no in range(int(3 * fps), total, max(1, int(every * fps))):
                        if added >= limit:
                            break
                        target = self.frames / f"{ident(source)}_{frame_no:09d}.jpg"
                        if ident(target) in self.items:
                            continue
                        if not target.exists():
                            capture.set(cv2.CAP_PROP_POS_FRAMES, frame_no)
                            ok, image = capture.read()
                            if not ok or not cv2.imwrite(str(target), image, [cv2.IMWRITE_JPEG_QUALITY, 85]):
                                continue
                        self.add_image(target, group, source, frame_no / fps)
                        added += 1
                capture.release()
        self.flush()
        return added

    def update(self, key: str, body: dict):
        if key not in self.items:
            raise ValueError("Ukjent bilde")
        decision = body.get("decision", "")
        boxes = body.get("boxes", [])
        if decision not in DECISIONS or not isinstance(boxes, list) or len(boxes) > 30:
            raise ValueError("Ugyldig beslutning")
        clean = []
        for box in boxes:
            if not isinstance(box, dict) or box.get("class") not in BOX_CLASSES:
                raise ValueError("Ugyldig boksklasse")
            coords = [float(box[k]) for k in ("x", "y", "w", "h")]
            x, y, w, h = coords
            if not (0 <= x < 1 and 0 <= y < 1 and 0 < w <= 1 - x and 0 < h <= 1 - y):
                raise ValueError("Boks utenfor bildet")
            clean.append({"class": box["class"], "x": x, "y": y, "w": w, "h": h})
        if decision == "CONFIRMED_NEGATIVE" and clean:
            raise ValueError("Et negativt bilde kan ikke ha avviksbokser")
        if decision in BOX_CLASSES and not clean:
            raise ValueError("Et positivt bilde trenger minst én boks")
        item = self.items[key]
        item.update({"decision": decision, "boxes": clean, "context_checked": body.get("context_checked") is True,
                     "note": str(body.get("note", ""))[:500], "group": str(body.get("group", item["group"]))[:80]})
        self.flush()

    def export(self) -> str:
        import io
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["image_id", "image", "group", "video", "seconds", "decision", "context_checked", "box_class", "bbox_cx", "bbox_cy", "bbox_w", "bbox_h", "note"])
        for item in self.items.values():
            boxes = item["boxes"] or [None]
            for box in boxes:
                values = ["", "", "", ""] if box is None else [f"{box['x']+box['w']/2:.6f}", f"{box['y']+box['h']/2:.6f}", f"{box['w']:.6f}", f"{box['h']:.6f}"]
                writer.writerow([item["id"], item["image"], item["group"], item["video"], item["seconds"], item["decision"], str(item["context_checked"]).lower(), box["class"] if box else "", *values, item["note"]])
        return output.getvalue()


def handler(store: Store):
    class Handler(BaseHTTPRequestHandler):
        def respond(self, data: bytes, kind="application/json", code=200, extra=None):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            if extra:
                self.send_header("Content-Disposition", extra)
            self.end_headers()
            self.wfile.write(data)

        def json(self, value, code=200):
            self.respond(json.dumps(value, ensure_ascii=False).encode(), code=code)

        def local_request(self) -> bool:
            """Block DNS rebinding and cross-site requests: Host and any Origin must name this server."""
            port = self.server.server_address[1]
            hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
            if port == 80:
                hosts |= {"127.0.0.1", "localhost"}
            if self.headers.get("Host", "").strip().lower() not in hosts:
                return False
            origin = self.headers.get("Origin")
            return origin is None or origin.strip().lower() in {"http://" + host for host in hosts}

        def do_GET(self):
            if not self.local_request():
                return self.json({"error": "Forespørselen er avvist"}, 403)
            url = urlparse(self.path)
            with store.lock:
                if url.path == "/":
                    self.respond((Path(__file__).with_suffix(".html")).read_bytes(), "text/html; charset=utf-8")
                elif url.path == "/api/items":
                    self.json(list(store.items.values()))
                elif url.path == "/api/export":
                    self.respond(store.export().encode("utf-8-sig"), "text/csv; charset=utf-8", extra='attachment; filename="review_decisions.csv"')
                elif url.path.startswith("/image/") or url.path.startswith("/video/"):
                    key = url.path.rsplit("/", 1)[-1]
                    item = store.items.get(key)
                    if not item:
                        return self.json({"error": "Ukjent ID"}, 404)
                    path = Path(item["image"] if url.path.startswith("/image/") else item["video"])
                    if not path.is_file():
                        return self.json({"error": "Fil mangler"}, 404)
                    size = path.stat().st_size
                    request_range = self.headers.get("Range", "")
                    match = re.fullmatch(r"bytes=(\d+)-(\d*)", request_range)
                    start = int(match.group(1)) if match else 0
                    end = min(int(match.group(2)), size - 1) if match and match.group(2) else (min(start + 2_000_000 - 1, size - 1) if match else size - 1)
                    if start >= size or end < start:
                        return self.json({"error": "Ugyldig rekkevidde"}, 416)
                    length = end - start + 1
                    self.send_response(206 if match else 200)
                    self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream")
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Content-Length", str(length))
                    if match:
                        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                    self.end_headers()
                    with path.open("rb") as source:
                        source.seek(start)
                        remaining = length
                        while remaining:
                            chunk = source.read(min(1024 * 1024, remaining))
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            remaining -= len(chunk)
                else:
                    self.json({"error": "Ikke funnet"}, 404)

        def do_POST(self):
            if not self.local_request():
                return self.json({"error": "Forespørselen er avvist"}, 403)
            if self.headers.get_content_type() != "application/json":
                return self.json({"error": "Forespørselen må være JSON"}, 415)
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 <= size <= 2_000_000:
                    raise ValueError("Ugyldig størrelse på forespørselen")
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict):
                    raise ValueError("Forespørselen må være et JSON-objekt")
                with store.lock:
                    if self.path == "/api/save":
                        store.update(str(body.get("id", "")), body)
                        self.json({"ok": True})
                    elif self.path == "/api/add":
                        unknown_before = store.unknown_group_count()
                        count = store.add_path(Path(body["path"]), min(int(body.get("limit", 100)), 1000))
                        self.json({"added": count, "unknown_group": store.unknown_group_count() - unknown_before})
                    else:
                        self.json({"error": "Ikke funnet"}, 404)
            except (ValueError, KeyError, TypeError, OSError) as error:
                self.json({"error": str(error)}, 400)

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--intake", type=Path, action="append", default=[])
    parser.add_argument("--inventory", type=Path)
    parser.add_argument("--video-root", "--videos", type=Path, default=DEFAULT_VIDEO_ROOT,
                        help="Mappen som stiene i --inventory er relative til")
    parser.add_argument("--state", type=Path, default=ROOT / ".codex_review" / "video_review_app_state.local")
    parser.add_argument("--frames", type=Path, default=ROOT / ".codex_review" / "video_review_app_frames")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    store = Store(args.state, args.frames, args.inventory, args.video_root)
    for folder in args.intake:
        store.add_intake(folder)
    if args.inventory and not store.video_root.is_dir():
        print(f"ADVARSEL: Videomappen {store.video_root} finnes ikke. Nye videoer får G-UNKNOWN-gruppe. Angi --video-root.", flush=True)
    unknown = store.unknown_group_count()
    if unknown:
        print(f"ADVARSEL: {unknown} bilder mangler kjent inspeksjonsgruppe (tom eller G-UNKNOWN). Rett gruppen før datasplitt."
              " Bruk filteret «Ukjent inspeksjonsgruppe».", flush=True)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler(store))
    print(f"Åpne http://127.0.0.1:{args.port} — {len(store.items)} bilder", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
