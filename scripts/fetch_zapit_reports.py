#!/usr/bin/env python3
"""Fast parallel fetcher for zapit inspection reports."""
import json, os, time, urllib.request, urllib.error
from pathlib import Path
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

XSRF    = open('/tmp/new_xsrf.txt').read().strip()
SESSION = open('/tmp/new_session.txt').read().strip()
BASE    = "https://admin.zapit.no"
OUT     = Path("/tmp/zapit_rapporter")
OUT.mkdir(exist_ok=True)
LOCK    = threading.Lock()

def cookies():
    return f"XSRF-TOKEN={XSRF}; zapit_admin_session={SESSION}"

def fetch_json(path):
    req = urllib.request.Request(f"{BASE}{path}", headers={
        "Accept": "application/json", "X-Requested-With": "XMLHttpRequest",
        "Cookie": cookies(),
    })
    for i in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code in (401,403): return None
            if i < 2: time.sleep(2**i)
        except Exception:
            if i < 2: time.sleep(2**i)
    return None

def download_image(url, dest):
    if dest.exists(): return True
    req = urllib.request.Request(url, headers={"Cookie": cookies()})
    for i in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                dest.write_bytes(r.read())
            return True
        except Exception:
            if i < 2: time.sleep(2**i)
    return False

def process_assignment(asgn):
    uuid = asgn["uuid"]
    display_id = asgn.get("display_id", uuid)
    detail = fetch_json(f"/api/admin/assignment/{uuid}")
    if not detail:
        return display_id, 0

    count = 0
    for part in detail.get("parts", {}).values():
        observations = part.get("observations", {})
        if isinstance(observations, list):
            observations = {o.get("uuid", str(i)): o for i, o in enumerate(observations)}
        for obs_uuid, obs in observations.items():
            obs_type = obs.get("type", "UKJENT")
            images = obs.get("images", {})
            if isinstance(images, list):
                images = {im.get("uuid", str(n)): im for n, im in enumerate(images)}
            for img_uuid, img in images.items():
                sha1 = img.get("imageAnnotatedFileSha1") or img.get("imageOriginalFileSha1")
                if not sha1: continue
                cat_dir = OUT / obs_type
                with LOCK:
                    cat_dir.mkdir(exist_ok=True)
                fname = f"{display_id.replace('#','')}_{obs_uuid[:8]}_{img_uuid[:8]}.jpg"
                dest = cat_dir / fname
                url = f"{BASE}/report/{uuid}/media/image/{sha1}.jpg"
                if download_image(url, dest):
                    count += 1
    return display_id, count

# Load assignments - skip already-processed ones
with open("/tmp/all_assignments.json") as f:
    assignments = json.load(f)

inspections = [a for a in assignments if a.get("type") == "inspection"]

# Find which ones already have images by checking existing filenames
existing_ids = set()
for f in OUT.rglob("*.jpg"):
    parts = f.stem.split("_")
    if parts:
        existing_ids.add(parts[0])

todo = [a for a in inspections if a.get("display_id","").replace("#","") not in existing_ids]
print(f"Gjenstående: {len(todo)} / {len(inspections)} (allerede lastet: {len(existing_ids)})")

done = 0
errors = 0
total_imgs = 0

with ThreadPoolExecutor(max_workers=12) as pool:
    futures = {pool.submit(process_assignment, a): a for a in todo}
    for fut in as_completed(futures):
        asgn = futures[fut]
        try:
            display_id, count = fut.result()
            total_imgs += count
            done += 1
            if done % 50 == 0 or count > 10:
                print(f"  [{done}/{len(todo)}] {display_id}: {count} bilder  (total: {total_imgs})")
        except Exception as e:
            errors += 1

print(f"\nFerdig: {total_imgs} bilder fra {done} oppdrag ({errors} feil)")
print("Bilder per kategori:")
for d in sorted(OUT.iterdir()):
    if d.is_dir():
        c = sum(1 for _ in d.glob("*.jpg"))
        print(f"  {d.name}: {c}")
