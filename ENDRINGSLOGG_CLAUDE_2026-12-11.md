# Endringslogg – Claude-økt 2026-12-11 (ikke committet)

## Kodeendringer
1. `src/index.css`: `@import "tailwindcss" source("../src");` – bygget hang fordi Tailwind skannet ~8 GB usporede filer (venv, treningskjøringer, bilder). Bygget tar nå ~1,2 s, og CSS-en er byte-identisk med et rent bygg.
2. `src/pages/NewJob.jsx`: advarselen «API-nøkkel mangler» vurderer nå valgt leverandør (YOLO trenger server-URL, Gemini sin egen nøkkel), på samme måte som Analyze.jsx.
3. `src/lib/reviewValidation.js` + `src/pages/Review.jsx`: ny `reviewEditState()` og `showFinding()`. Retter en dataintegritetsfeil der raske «Bekreft»-klikk kopierte klokke og merknad fra forrige funn til neste. Verifisert ende-til-ende: funn 2 og 3 lagres nå med `klokke: null` og `merknad: ""`, og PDF-en stemmer.
4. `src/lib/frameExtractor.js`:
   - «.avi»-filer som egentlig er MP4 (`ftyp` på byte 4) leses nå som vanlig video.
   - Video som nettleseren ikke kan dekode (0×0, f.eks. MPEG-4 Part 2/«FMP4», H.265) gir tydelig feil. Før hang appen på «Trekker ut frames... 0/0» etter et ufanget unntak.
   - Alle tegnefeil avviser nå løftet.
5. `src/pages/Analyze.jsx`: AVI-hintet skjules ved feil og lover ikke lenger mer enn appen klarer.
6. Tester: `scripts/test_review_validation.mjs` (+4 sjekker), `scripts/test_video_frame_selection.mjs` (feilmerket MP4, 0×0-video, tegnefeil). Alle 8 app-tester består. ESLint gir ingen nye feil.

## 2026-12-12: Avstandsfelt i gjennomgangen (godkjent av bruker)
7. `src/pages/Review.jsx`:
   - Hele bildet vises (`objectFit: contain`, svart bakgrunn), så kameraets meterverdi i overlegget er synlig.
   - Nytt felt «AVSTAND (M)», forhåndsutfylt med estimatet (tid × hastighet). Inspektøren retter det til meterverdien i bildet.
   - Ugyldig verdi stopper bekreftelsen med en melding.
8. `src/lib/reviewValidation.js`: `formatDistanceInput`, `parseReviewedDistance` (godtar komma/punktum og valgfri «m», runder til cm, avviser tomt, negativt, tekst og over 10 km) og `reviewedDistance`. Disse lagrer `avstand`, `avstandEstimert` (originalt estimat) og `avstandKilde` (`inspector`/`estimat`).
9. `src/lib/exportPdf.js`:
   - Observasjoner sorteres på avstand, som i skjermrapporten.
   - Uendret estimat merkes «(est.)».
   - Desimalkomma i stedet for punktum.
10. `src/pages/Report.jsx`: «(est.)» vises på uendrede estimater.
11. Tester: `test_review_validation.mjs` (avstand), `test_report_pdf_segments.mjs` (sortering, «(est.)», komma). Nummereringen i bildefeil-advarselen følger nå sortert rekkefølge.

Verifisert ende-til-ende med ekte H.264-video (V-0A63D58BFD68CA32.mp4): overlegget «0,10 M» er synlig, og rettingen 0,06 → 0,10 lagres som `inspector`. Uendret 0,42 lagres som `estimat`, «abc» blokkeres, og rapport og PDF er sortert og merket likt.

Nytt åpent punkt: en ny analyse av samme segment legger nye funn ved siden av de gamle (fantes fra før). Gamle observasjoner uten `avstandKilde` merkes ikke «(est.)».

## 2026-12-12: Dekoding på lokal server (godkjent av bruker)
12. `src/lib/frameExtractor.js`:
    - Når nettleseren ikke kan dekode videoen (0×0, eller AVI med en annen codec enn MJPEG), sendes den til `/extract-frames`, men **bare** når serveradressen er lokal (localhost, 127.x, 10.x, 172.16–31.x, 192.168.x, 169.254.x, *.local, ::1).
    - Skyadresser og tunneler (onrender, devtunnels.ms, ngrok osv.) får en melding, og video sendes ikke.
    - Serverens svar valideres, og avstanden regnes ut i appen.
    - Dekodbar video bruker aldri serveren.
13. `src/lib/aviParser.js`: feilen «ukjent codec» er merket `UNDECODABLE_VIDEO`.
14. `src/pages/Analyze.jsx`: sender serveradressen til `extractFrames`.
15. `server/main.py`:
    - `/extract-frames` oppgir tidspunktet for det valgte bildet, ikke intervallstart. Før var avstanden feil med opptil ett intervall.
    - Gir feil når ingen bilder kan dekodes.
    - `AnalyzeRequest.dim` godtar tall. Før ga det 422, men feltet brukes ikke.
16. `src/lib/yolo.js`: viser grunnen serveren oppgir ved avvisning, i stedet for «sjekk at serveren kjører».
17. Tester:
    - `server/test_extract_frames_fmp4.py`: syntetisk MPEG-4 Part 2-video med .avi-navn, valgt tidspunkt, opprydding av temp-fil og dim som tall.
    - `test_video_frame_selection.mjs`: lokal/ikke-lokal adresse, opplasting, serverfeil og ugyldig svar.

Verifisert ende-til-ende med V-6071B0035AD11CDA.avi (MPEG-4 Part 2 i MP4-beholder) mot lokal server: dekodet og analysert på 14 s, 18 funn, overlegget lesbart.

Merk: VS Code-portvideresending (devtunnels.ms) går via Microsofts relé og regnes derfor ikke som lokal.

## Annet
- Ultralytics `settings.json` ble tilbakestilt av biblioteket (den gamle filen var ugyldig). `sync=False` er satt.

## Funn i videomaterialet (D:\zapit_videoer, bare lest)
- 750 H.264 MP4: støttes.
- 17 MPEG-4 Part 2 800x608 (15 heter .mp4, 2 heter .avi, men er MP4): Chrome kan ikke dekode dem. De dekodes nå av den lokale serveren (punkt 12), eller må konverteres til H.264.
- 1 skadet fil: `V-27AF82025AAE863F.mp4` (moov atom not found).

## Åpne punkter (ikke endret)
- Avstand: LØST manuelt 2026-12-12 (se punkt 7–11). Automatisk lesing (OCR) av meterverdien er ikke laget.
- Modellen merker nesten alle bilder som stikkledning og gir doble deteksjoner, altså mange falske positive.
- Bildeuttrekk stopper når appen er i bakgrunnen eller skjermen er låst (requestAnimationFrame).
- PDF viser «Grad: Ikke oppgitt» for koder uten grad. (Desimalkomma er rettet.)
- `gates.py` `source_hash_waiver_ok` slipper gjennom når et felt mangler (fail-open). Anbefaling: `is True`.
- Gjenstående lint i Review.jsx (setLoadState i effect), og 2 gamle feil i Analyze.jsx.
