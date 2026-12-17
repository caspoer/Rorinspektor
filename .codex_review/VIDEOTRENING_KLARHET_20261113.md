# Klarhet for video→rapport-trening — 2026-11-13 (Claude)

Ingen trening er startet. Ingen filer i OneDrive er lest eller lastet ned.

## Status

| Krav | Status |
|---|---|
| Frysegate bestått (CLAUDE.md) | **Nei.** `verify_candidate_v2.py`: `no_missing_source_images` FAIL, frø 42 og sveip FAIL. D:/F: ikke tilkoblet. |
| Ekte rapporttekst (assistant) | **Nei.** 0 av 393 rader. Alle har `TODO`. |
| Videoer lokalt | **Nei.** 772 mp4 i `OneDrive\Zapit_Videoer`, 771 er OneDrive-plassholdere (offline). Bare 1 er lokal. |
| Videoer åpnes og dekodes | Ikke verifisert. `cv2` og `ffprobe` mangler i systempython. |

## Konsekvens

- SFT-filen (393 rader, 769 stier) peker til videoer som ikke er lokale. Å lese dem trigger nedlasting av ca. 85 GB fra OneDrive.
- Uten rapporttekst er ingen rad trenbar, uansett hvor mange videoer som finnes.
- Slutt-trening er forbudt før frysegaten er bestått.

## Nødvendige steg (rekkefølge)

1. **Pilot med rapporttekst.** Operatør skriver eller godkjenner rapporttekst for 30–50 adresser. AI-utkast gjelder bare etter menneskelig kontroll.
2. **Lokal tilgjengelighet.** Høyreklikk mappen i OneDrive → «Behold alltid på denne enheten» for pilotutvalget, ikke hele mappen. Sjekk ledig plass på C: først.
3. **Dekodingstest.** Åpne hver pilotvideo med `cv2` eller `ffprobe` i testmiljøet `C:\Users\Casperer\.venvs\rorinspektor-test`. Logg feil.
4. **Gruppesplitt per inspeksjon.** Ikke per video. Samme adresse skal ikke finnes i både trening og validering.
5. **Registrering i LLaMA-Factory.** `dataset_info.json` i `ailere/LLaMA-Factory` er utenfor repoet. Krever eksplisitt godkjenning.
6. **Tørrkjøring av konfig.** Kontroller at konfigen er gyldig, uten å starte trening.
7. **Trening først når frysegaten er grønn.**

## Tall

- Adresser med videoer i SFT: 393 (390 klare, 3 delvise).
- Adresser uten videoer: 287.
- Videoer i SFT-filen: 769. Lokalt tilgjengelige: 1.
- Rapporttekst: 0.
