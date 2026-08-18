"""Finn den videoframen som faktisk svarer til et rapportfoto.

Bakgrunn — hvorfor dette erstatter en ren utregning:
match_videos.py estimerte tidspunktet for et funn som `posisjon_m / hastighet`,
der hastigheten var IF-markørens posisjon delt på videolengden. Det forutsetter
at kameraet beveger seg med jevn fart gjennom hele inspeksjonen. Det gjør det
ikke: operatøren stopper opp og filmer der det er noe å se — altså nøyaktig ved
funnene. Tid mot posisjon er en trappefunksjon, ikke en rett linje, og et
tidsavvik på 10 % svarer til flere meter rør. Bildet kan da vise noe helt annet
enn koden sier, og det er den beste treningsdataen vi har.

Rapportens innebygde foto ER fasit for hvilken frame funnet gjelder — det er
bare nedskalert. Videoen gir oppløsningen. Så i stedet for å gjette tidspunktet
søker vi opp den videoframen som likner mest på fotoet, i et vindu rundt det
lineære estimatet, og lagrer likhetsscoren så dårlige treff kan lukes bort i
stedet for å bli med videre.

Ingen avhengigheter utover cv2/numpy, og likhetsmålet er testbart uten video.
"""
import cv2
import numpy as np
from pathlib import Path

# Sammenlikningen gjøres på et lite gråtonebilde. Rørinspeksjonsbilder er mørke
# og lavkontrast, og fotoet i PDF-en er nedskalert og JPEG-komprimert — vi er
# ute etter «er dette samme sted i røret», ikke pikselnøyaktighet.
COMPARE_SIZE = (64, 64)


def imread_unicode(path):
    """cv2.imread bruker Windows' ANSI-kodeside og feiler stille på stier med
    æ/ø/å. Les bytene med Python og dekod i minnet i stedet."""
    data = Path(path).read_bytes()
    arr = np.frombuffer(data, dtype=np.uint8)
    return cv2.imdecode(arr, cv2.IMREAD_COLOR)


def imwrite_unicode(path, image, quality=90):
    """Samme problem motsatt vei: cv2.imwrite feiler stille for slike stier og
    returnerer False (som den gamle koden ignorerte). Encode i minnet og skriv
    med Python. Returnerer True bare hvis fila faktisk ble skrevet."""
    path = Path(path)
    ok, buf = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        return False
    path.write_bytes(buf.tobytes())
    return path.exists() and path.stat().st_size > 0


def signature(image):
    """Liten, normalisert gråtonevektor brukt til sammenlikning.

    Trekker fra gjennomsnittet og deler på standardavviket, slik at forskjeller
    i lysstyrke og eksponering mellom PDF-fotoet og videoframen ikke teller.
    Returnerer None for et helt flatt bilde (std = 0), der korrelasjon er
    udefinert — da har vi ingenting å matche på.
    """
    if image is None:
        return None
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    small = cv2.resize(gray, COMPARE_SIZE, interpolation=cv2.INTER_AREA).astype(np.float32)
    std = small.std()
    if std < 1e-6:
        return None
    return ((small - small.mean()) / std).ravel()


def similarity(sig_a, sig_b):
    """Pearson-korrelasjon mellom to signaturer, i [-1, 1]. 1 = identisk.

    0.0 for manglende signatur, slik at et bilde vi ikke kan sammenlikne aldri
    vinner et søk.
    """
    if sig_a is None or sig_b is None:
        return 0.0
    return float(np.dot(sig_a, sig_b) / sig_a.size)


def align_findings_in_video(video_path, targets, window_s, stride_frames, progress=None):
    """Ett sekvensielt gjennomløp av videoen som finner beste frame for hvert funn.

    `targets`: liste av dicts med
        - "est_time_s": lineært estimat (sentrum av søkevinduet)
        - "signature":  signatur av rapportfotoet, eller None hvis det mangler

    Ett gjennomløp for alle funn i samme video, ikke ett søk per funn: seek i
    komprimert video er både tregt og upresist (den hopper til nærmeste
    keyframe). Frames vi ikke skal sammenlikne hoppes over med grab(), som
    dekoder mindre enn read().

    Returnerer liste (samme rekkefølge som targets) av dicts med "frame",
    "time_s" og "score" — eller None for funn uten treff i vinduet.
    """
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return [None] * len(targets)
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    if fps <= 0:
        fps = 25

    best = [None] * len(targets)

    # Funn med fasitfoto: søk gjennom hele vinduet, med decimering.
    # Funn uten fasitfoto: ingenting å matche mot, så vi tar nøyaktig den ene
    # framen som ligger på det lineære estimatet — samme oppførsel som før,
    # men markert med score None så det er synlig i dataene hvilke det gjelder.
    searched = [(i, tg) for i, tg in enumerate(targets) if tg["signature"] is not None]
    exact_at = {}
    for i, tg in enumerate(targets):
        if tg["signature"] is None:
            exact_at.setdefault(max(0, round(tg["est_time_s"] * fps)), []).append(i)

    # Siste tidspunkt noe av interesse kan ligge på — etter dette er det ingen
    # grunn til å dekode resten av videoen. Uten dette leses en 20-minutters
    # video helt til slutt selv om alle funnene ligger på de første minuttene.
    ends = [tg["est_time_s"] + window_s for _i, tg in searched] + [i / fps for i in exact_at]
    if not ends:
        cap.release()
        return best
    last_t = max(ends)

    idx = 0
    while True:
        if not cap.grab():
            break
        frame_idx, idx = idx, idx + 1
        t = frame_idx / fps
        if t > last_t:
            break

        due = [i for i, tg in searched
               if frame_idx % stride_frames == 0 and abs(t - tg["est_time_s"]) <= window_s]
        exact = exact_at.get(frame_idx, [])
        if not due and not exact:
            continue

        ok, frame = cap.retrieve()
        if not ok:
            continue

        for i in exact:
            best[i] = {"frame": frame.copy(), "time_s": t, "score": None}

        if due:
            frame_sig = signature(frame)
            for i in due:
                s = similarity(targets[i]["signature"], frame_sig)
                if best[i] is None or s > best[i]["score"]:
                    best[i] = {"frame": frame.copy(), "time_s": t, "score": s}

        if progress and frame_idx % 5000 == 0:
            progress(t)

    cap.release()
    return best
