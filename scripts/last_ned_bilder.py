#!/usr/bin/env python3
"""
Last ned alle rørbilder fra admin.zapit.no direkte til din PC.
Krav: Python 3.8+ (ingen ekstra pakker nødvendig)

Kjør:
  python3 scripts/last_ned_bilder.py
"""
import json, time, urllib.request, urllib.error, urllib.parse, threading
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

# ── Konfig ────────────────────────────────────────────────────────────────────
EMAIL    = "andre.m@waste-water.no"
PASSORD  = "WasteWater2026"
BASE     = "https://admin.zapit.no"
UTMAPPE  = Path.home() / "Downloads" / "zapit_bilder"   # ← endres om ønskelig
WORKERS  = 10   # parallelle nedlastinger
# ─────────────────────────────────────────────────────────────────────────────

lock = threading.Lock()
_cookies: dict = {}


def login():
    req = urllib.request.Request(BASE, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req) as r:
        html = r.read().decode()
        for h in r.headers.get_all("set-cookie") or []:
            if "XSRF-TOKEN" in h:
                _cookies["XSRF-TOKEN"] = h.split("XSRF-TOKEN=")[1].split(";")[0]
            if "zapit_admin_session" in h:
                _cookies["zapit_admin_session"] = h.split("zapit_admin_session=")[1].split(";")[0]

    csrf = html.split('name="_token" value="')[1].split('"')[0]
    data = urllib.parse.urlencode({"_token": csrf, "email": EMAIL, "password": PASSORD}).encode()

    req = urllib.request.Request(BASE, data=data, headers={
        "Content-Type": "application/x-www-form-urlencoded",
        "Cookie": "; ".join(f"{k}={v}" for k, v in _cookies.items()),
        "Referer": BASE,
    })
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
    with opener.open(req) as r:
        for h in r.headers.get_all("set-cookie") or []:
            if "XSRF-TOKEN" in h:
                _cookies["XSRF-TOKEN"] = h.split("XSRF-TOKEN=")[1].split(";")[0]
            if "zapit_admin_session" in h:
                _cookies["zapit_admin_session"] = h.split("zapit_admin_session=")[1].split(";")[0]
    print("✓ Innlogget")


def cookies():
    return "; ".join(f"{k}={v}" for k, v in _cookies.items())


def hent_json(sti):
    req = urllib.request.Request(f"{BASE}{sti}", headers={
        "Accept": "application/json",
        "X-Requested-With": "XMLHttpRequest",
        "Cookie": cookies(),
    })
    for i in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode())
        except Exception:
            if i < 2:
                time.sleep(2 ** i)
    return None


def last_ned_bilde(url, dest):
    if dest.exists():
        return True
    req = urllib.request.Request(url, headers={"Cookie": cookies()})
    for i in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                dest.write_bytes(r.read())
            return True
        except Exception:
            if i < 2:
                time.sleep(2 ** i)
    return False


def behandle_oppdrag(asgn):
    uuid       = asgn["uuid"]
    display_id = asgn.get("display_id", uuid)
    detaljer   = hent_json(f"/api/admin/assignment/{uuid}")
    if not detaljer:
        return display_id, 0

    antall = 0
    for del_data in detaljer.get("parts", {}).values():
        obs_map = del_data.get("observations", {})
        if isinstance(obs_map, list):
            obs_map = {o.get("uuid", str(i)): o for i, o in enumerate(obs_map)}
        for obs_uuid, obs in obs_map.items():
            obs_type = obs.get("type", "UKJENT")
            bilder   = obs.get("images", {})
            if isinstance(bilder, list):
                bilder = {b.get("uuid", str(n)): b for n, b in enumerate(bilder)}
            for img_uuid, img in bilder.items():
                sha1 = img.get("imageAnnotatedFileSha1") or img.get("imageOriginalFileSha1")
                if not sha1:
                    continue
                kat_mappe = UTMAPPE / obs_type
                with lock:
                    kat_mappe.mkdir(parents=True, exist_ok=True)
                filnavn = f"{display_id.replace('#', '')}_{obs_uuid[:8]}_{img_uuid[:8]}.jpg"
                url = f"{BASE}/report/{uuid}/media/image/{sha1}.jpg"
                if last_ned_bilde(url, kat_mappe / filnavn):
                    antall += 1
    return display_id, antall


if __name__ == "__main__":
    UTMAPPE.mkdir(parents=True, exist_ok=True)
    print(f"Lagrer bilder i: {UTMAPPE}\n")

    login()

    print("Henter oppdragsliste...")
    alle         = hent_json("/api/admin/assignments") or []
    inspeksjoner = [a for a in alle if a.get("type") == "inspection"]

    eksisterende = {f.stem.split("_")[0] for f in UTMAPPE.rglob("*.jpg")}
    gjenstående  = [a for a in inspeksjoner
                    if a.get("display_id", "").replace("#", "") not in eksisterende]

    print(f"Totalt: {len(inspeksjoner)}  |  Gjenstående: {len(gjenstående)}\n")

    ferdig = 0
    totalt_bilder = 0

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures = {pool.submit(behandle_oppdrag, a): a for a in gjenstående}
        for fut in as_completed(futures):
            try:
                display_id, antall = fut.result()
                totalt_bilder += antall
                ferdig += 1
                if ferdig % 25 == 0 or antall > 15:
                    print(f"  [{ferdig}/{len(gjenstående)}] {display_id}: "
                          f"{antall} bilder  (totalt: {totalt_bilder})")
            except Exception:
                pass

    print(f"\n✓ Ferdig! {totalt_bilder} bilder lastet ned til:")
    print(f"  {UTMAPPE}")
    print("\nBilder per kategori:")
    for d in sorted(UTMAPPE.iterdir()):
        if d.is_dir():
            c = sum(1 for _ in d.glob("*.jpg"))
            print(f"  {d.name}: {c}")
