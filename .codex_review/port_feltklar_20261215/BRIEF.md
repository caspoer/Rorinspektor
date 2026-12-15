# Oppdrag til Codex: plan for å flytte feltklar-arbeidet over på samlet hovedlinje

Skrevet av Claude 2026-12-15 etter ønske fra Casper («lag planen med codex»).
Appen skal brukes på en ekte rørinspeksjonsjobb. Planen må holde for feltbruk.

## Regler for denne økta (viktig)

- Du skal BARE LESE. Ikke endre, opprette eller slette filer. Ikke commit.
- Ikke kjør git-kommandoer som skriver: ingen checkout, switch, cherry-pick, merge, rebase, stash, reset, fetch, worktree add/remove.
  Lesende git er greit: log, show, diff, grep, ls-tree, cat-file, merge-base, rev-list, blame.
- Ikke rør `D:\zapit_videoer` (ekte feltvideo).
- Ikke gjett. Når noe ikke er sjekket, skriv «ikke verifisert».
- Svar på norsk bokmål i Markdown. Svaret ditt blir lagret som planen.

## To kodeversjoner, begge i repoet `C:\Users\Casperer\Rorinspektor`

| Rolle | Hvordan lese | Commit |
| --- | --- | --- |
| KILDE (feltklar) | arbeidsmappa direkte (utsjekket gren `claude/feltklar-gjennomgang-avstand`) | `beeae75` |
| MÅL (samlet, = PR #9 + PR #10) | via git-ref: `git show origin/claude/project-thread-qukrqy:<sti>`, `git grep -n <mønster> origin/claude/project-thread-qukrqy -- <mappe>`, `git ls-tree -r --name-only origin/claude/project-thread-qukrqy` | `2f9291f` |

`origin/main` er `e7f7bf2`. PR #9 (`origin/claude/project-thread-puzffl`, `c862d25`) samler grener inn mot `main` og er fortsatt utkast, ikke merget.
PR #10 bygger på #9 og legger bare til to dokumentfiler. Bruk `origin/claude/project-thread-qukrqy` som MÅL.

## Fakta Claude har kontrollert (2026-12-15)

1. Felles historikk: `git merge-base` mellom KILDE og MÅL er `d6260a7` (2026-06-01). Begge har rot `f9dfd38`.
   Notatet `.codex_review/FORSLAG_TIL_CODEX_port_feltklar_20261213.md` i MÅL sier «ingen felles commit». Det er feil.
   Konklusjonen der (ikke merge direkte) står likevel: en merge drar inn hele juni-historikken.
2. KILDE har 33 commits som ikke er i MÅL. `git cherry` finner 0 som er innholdslike.
   - 2 feltklar-commits fra 2026-12-12: `0f5ad27`, `beeae75`.
   - 2 ML-commits (`429d79e` ML-002, `beb5c69` ML-004). Disse er allerede i MÅL: `experiments/ml002_transfer_learning/` er lik, bortsett fra én ny `ENDRINGSLOGG.md`. Se bort fra dem.
   - 29 juni-commits (2026-06-01 til 06-03), fra `1736e05` til `87d9ace`. Notatet fra 13.12 vurderte IKKE disse.
3. MÅL er kraftig omskrevet siden juni: innlogging (`AuthContext`, `Login.jsx`), `app_server/` med SQLite (`db.mjs`, `schema.sql`), `reportSnapshot.js`, `ReviewQueue.jsx`, `modelRegistry.js`, ny `Report.jsx`/`NewJob.jsx`/`Dataset.jsx`/`storage.js`.
4. Samarbeidsavtalen i MÅL (`CLAUDE.md` og `AGENTS.md`) lister DE SAMME 21 filene som låst, både for Claude (`CLAUDE.md`) og for Codex (`AGENTS.md`).
   Blant dem: `src/lib/storage.js`, `src/lib/exportPdf.js`, `src/lib/yolo.js`, `src/lib/reportSnapshot.js`, `src/lib/api.js`, `src/constants/observations.js`,
   `src/pages/Report.jsx`, `src/pages/NewJob.jsx`, `src/pages/Dataset.jsx`, `src/pages/ReviewQueue.jsx`, `src/pages/JobDetail.jsx`,
   `app_server/server.mjs`, `app_server/db.mjs`, `app_server/schema.sql`, `server/main.py`.
   `CLAUDE.md` sier samtidig at Codex eier «Node.js-app, database, rapportflyt, PDF». Ingen av agentene kan da endre disse filene. Casper må løse denne motsigelsen.
5. Feltklar-endringene og åpne punkter står i `ENDRINGSLOGG_CLAUDE_2026-12-11.md` i KILDE. Les hele.
6. Feltvideo (fra endringsloggen): 750 H.264 MP4 (støttes i nettleser), 17 MPEG-4 Part 2 800x608 (Chrome kan ikke dekode, 2 av dem heter .avi men er MP4), 1 skadet fil.

## Claudes funn i MÅL. Bekreft eller avkreft hvert punkt med fil:linje.

- C1. `distance_m` finnes allerede i `app_server/schema.sql:103`, og `server.mjs` lagrer `avstand` og sorterer `ORDER BY distance_m` (`server.mjs:1179`). `reportSnapshot.js:152` krever gyldig avstand ≥ 0. Det finnes ikke noe felt for avstandskilde (`inspector`/`estimat`) eller opprinnelig estimat.
- C2. `server/main.py:220` `confidence_to_grad()` setter skadegrad 2–5 ut fra modellsikkerhet. Den brukes i `/analyze` (`main.py:406`). KILDE fjernet dette (skadegrad skal settes av inspektør). Feilen finnes fortsatt i MÅL.
- C3. `server/main.py` i MÅL har 27 ødelagte norske tegn (UTF-8 lest som Latin-1, f.eks. «Ã¥pne»). Innført i `c315eac` (2026-08-16). KILDE har 0. Det gjelder brukersynlige feilmeldinger. Ingen andre filer under `src/ app_server/ server/ scripts/` har dette.
- C4. `src/lib/frameExtractor.js` (MÅL): for ikke-AVI sjekkes verken `videoWidth === 0` eller tidsavbrudd. MPEG-4 Part 2-MP4 kan derfor henge på «0/0» eller gi tomme bilder. KILDE rettet dette (`UNDECODABLE_VIDEO`, server-fallback).
- C5. `src/lib/frameExtractor.js:12-19` (MÅL): AVI sendes til `yoloServerUrl` uansett adresse, også sky- og tunneladresser. KILDE sender bare til lokal adresse og nekter opplasting ellers.
- C6. `server/main.py:301-348` `/extract-frames` (MÅL) tar første bilde i hvert intervall. Det velger ikke skarpeste, men tidspunktet er derfor riktig. `src/lib/sharpness.js` finnes ikke i MÅL.
- C7. `src/pages/Review.jsx` (MÅL) er bygd om til ett kort per funn med egne felt (`FindingCard`, `onUpdate`). Feilen der klokke og merknad ble kopiert til neste funn, kan derfor ikke oppstå. Avstandsfeltet må lages på nytt i kortet. `Review.jsx` er IKKE låst.
- C8. `src/pages/NewJob.jsx:95` (MÅL): `hasApiKey = !!getApiKey()` ser ikke på valgt leverandør. Varselet «API-nøkkel mangler» vises også med YOLO.
- C9. `src/lib/exportPdf.js:174` (MÅL) skriver avstand med punktum (`toFixed(1)`), ikke desimalkomma.
- C10. `src/index.css` (MÅL) har `@import "tailwindcss";` uten `source()`. Med MÅL sin `.gitignore` er de mappene som ikke er utelatt, bare ~158 MB (`server/training_runs` 156 MB). Faren for at bygget henger er derfor mye mindre enn på KILDE, men ikke testet i den ekte mappa.

## Oppgave

Lag en konkret plan for å få feltklar-funksjonene (og de juni-funksjonene som fortsatt trengs) inn i MÅL, slik at appen kan brukes på jobben.
Les koden i begge versjoner. Bruk `git show <commit>` for å se hva hver KILDE-commit gjorde.

Svar med disse seksjonene:

### A. Funksjonskart
Én tabell. Én rad per funksjon eller rettelse (grupper små ting). Gå gjennom ALLE app-relevante endringer i de 29 juni-commitene og de 2 feltklar-commitene.
Kolonner: Funksjon | Kilde-commit(s) | Status i MÅL (finnes likeverdig / delvis / mangler / erstattet av annen løsning / ikke lenger relevant) | Bevis i MÅL (fil:linje) | Trengs på jobben? (ja/nei/usikker + kort hvorfor).
Datasett- og treningscommits fra juni (zapit-nedlasting, YOLO-datasett, treningspipeline) skal også med, men kan stå samlet i noen få rader.

### B. Claudes funn C1–C10
For hvert punkt: bekreftet / avkreftet / delvis, med bevis.

### C. Hvor hver funksjon skal inn i MÅL
For hver rad med «delvis» eller «mangler» som trengs: målfil(er), om filen er låst, og hvordan.
Særlig viktig: avstandsfeltet. Hvor lagres avstand, opprinnelig estimat og kilde i MÅL (IndexedDB via `storage.js`, SQLite via `app_server`, `reportSnapshot`)?
Trengs skjemaendring eller migrering? Hvordan håndteres jobber som allerede er lagret uten disse feltene, slik at feltdata ikke går tapt?

### D. Rekkefølge
Små steg (helst én PR eller commit per steg) som kan testes hver for seg. Oppgi avhengigheter. Start med det jobben trenger mest.

### E. Tester
- Eksisterende testskript i MÅL (`package.json` scripts, `server/`-tester, `app_server`-tester) som skal kjøres per steg.
- Nye tester, og hvilke av KILDE sine `scripts/test_*.mjs` og `server/test_*.py` som kan flyttes.
- En manuell sjekkliste med ekte video: H.264 MP4, MPEG-4 Part 2 (via lokal server), AVI/MJPEG. Den skal også dekke avstandsfeltet gjennom hele flyten til PDF.

### F. Risiko
Tap av feltdata, regresjon i det som virker i MÅL i dag, sikkerhet (`/extract-frames` bare mot lokal adresse), ytelse på telefon.

### G. Beslutninger Casper må ta
Blant annet: motsigelsen om låste filer (fakta 4), om arbeidet skal vente på at #9 merges eller bygges på PR #10-grenen nå, og hvilke juni-funksjoner som kan droppes.

### H. Ikke verifisert
Det du ikke fikk sjekket, og hvorfor.
