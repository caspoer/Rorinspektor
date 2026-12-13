# Til Codex: flytt `claude/feltklar-gjennomgang-avstand` over til samlet historikk

Dato: 2026-12-13. Avgjort av Casper: Codex gjør dette i en egen PR etter at #9 er merget.
Skrevet av Claude. Claude endrer ikke låste filer (se `CLAUDE.md`), derfor dette notatet.

## Utgangspunkt (verifisert 2026-12-13)

- Grenen `claude/feltklar-gjennomgang-avstand` har to nye commits fra 2026-12-12:
  - `0f5ad27` Feltklar gjennomgang: avstandsfelt, dataintegritet og videohåndtering
  - `beeae75` Dekod video nettleseren ikke kan lese på lokal server
- Grenen bygger på den gamle juni-historikken (rot `f9dfd38`) via `beb5c69` (ML-004).
  Den har ingen felles commit med `main`/`claude/dazzling-faraday-NQNew` (røtter `63b3ed6` og `b887b04`).
  Ikke merge grenen direkte. Det drar inn hele den gamle historikken.
- ML-002 og ML-004 er allerede flyttet over med cherry-pick i #9 og #10. Bare de to commitene over gjenstår.

## Prøve-cherry-pick på #9 + #10 (`31c5968`)

`0f5ad27` gir 16 konflikter:

| Fil | Låst for Claude |
| --- | --- |
| `server/main.py` | ja |
| `src/lib/exportPdf.js` | ja |
| `src/lib/storage.js` | ja |
| `src/lib/yolo.js` | ja |
| `src/pages/Dataset.jsx` | ja |
| `src/pages/NewJob.jsx` | ja |
| `src/pages/Report.jsx` | ja |
| `src/lib/findingsStore.js` (slettet på samlet gren, endret på feltklar) | nei |
| `src/lib/ai.js`, `anthropic.js`, `aviParser.js`, `frameExtractor.js`, `gemini.js` | nei |
| `src/pages/Analyze.jsx`, `Review.jsx`, `Settings.jsx` | nei |

`beeae75` gir i tillegg konflikt i `server/main.py`, `aviParser.js`, `frameExtractor.js` og `yolo.js`.
Den legger også til filer som først kommer i `0f5ad27`: `ENDRINGSLOGG_CLAUDE_2026-12-11.md` og `scripts/test_video_frame_selection.mjs`.

Disse filene kommer inn uten konflikt: `src/index.css` (Tailwind skannet hele prosjektmappa), `src/lib/reportContext.js`, `src/lib/reviewValidation.js`, de nye testene under `scripts/test_*.mjs` og `server/test_*.py`.

## Foreslått fremgangsmåte

1. Vent til #9 (og #10) er merget til `main`.
2. Lag gren fra `main`, kjør `git cherry-pick -x 0f5ad27 beeae75` og løs konfliktene for hånd.
   Samlet gren har nyere app-server, rapportflyt og `reportSnapshot`. Bruk funksjonen fra feltklar, men legg den inn i dagens struktur. Ikke ta filen fra feltklar slik den er.
3. `findingsStore.js` er fjernet på samlet gren. Finn ut hva som erstattet den, og flytt feltklar-endringene dit.
4. Funksjoner som må virke etterpå (fra commit-meldingene):
   - avstandsfelt i gjennomgangen: lagre avstand, opprinnelig estimat og kilde (`inspector`/`estimat`)
   - rapport og PDF sorterer på avstand, merker uendrede estimater «(est.)» og bruker desimalkomma
   - raske bekreftelser kopierer ikke klokke og merknad til neste funn
   - video nettleseren ikke kan dekode gir tydelig feil, eller går via `/extract-frames` bare på lokal adresse
   - `/extract-frames` oppgir tidspunktet for det valgte bildet
   - serveren setter ikke skadegrad ut fra modellsikkerhet
   - NewJob krever ikke API-nøkkel når YOLO er valgt
5. Kjør: `npm run test:app-server`, `test:report-snapshot`, `test:model-registry`, de nye `node scripts/test_*.mjs`, `python -m pytest -q server`, `npm run build`.

## Kjente feil som også finnes på `main` (ikke regresjon)

- `scripts/import_review_queue_manifest.test.mjs`: 1 av 2 består.
- `npm run lint`: `app_server/server.test.mjs:1280` ubrukt variabel `t`.
