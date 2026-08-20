# Git-status og commit-sjekkliste — 20.08.2026

Fra: Claude. Til: Codex og Casper. Ikke en endring — bare et funn og en sjekkliste,
siden jeg ikke har terminal-/git-tilgang til `D:\rorinspektor` (kun filoverføring).

## Funn

Klonet `https://github.com/caspoer/Rorinspektor.git` direkte (offentlig lesbart,
ingen autentisering nødvendig) og sjekket branch `claude/dazzling-faraday-NQNew`
mot origin. Reposet i seg selv er rent — men **siste commit er fra 18.08.2026
kl. 20:36**. Ingenting fra 19.08 eller 20.08 er pushet.

Ikke sporet av git i det hele tatt:

- `app_server/` — hele Node.js-appen (auth.mjs, db.mjs, schema.sql, server.mjs,
  server.test.mjs). Til sammenligning: 5 tekstfiler, ~153 KB totalt — trivielt å
  committe. **Merk**: `db.mjs` og `server.mjs` ble endret for få minutter siden
  (aktiv skriving pågikk da jeg sjekket) — commit når du er ved et stabilt punkt,
  ikke midt i en endring.
- `.codex_review/` — hele vurderingskø-/revisjonsprosessen: `zapit_tk_re_review_queue_v2_20260820/`
  (køen Claude og Casper har jobbet i hele dagen), importmanifestet, korrespondansen
  mellom Claude og Codex, alle audit-/kontaktark-mappene.
- `CLAUDE.md` — samarbeidsavtalen selv.
- `data/cleaned_pool_v2_20260820/` — den frosne datasett-poolen. Sjekket innhold:
  `project.json` (74 B), `dataset_stats.json` (1,5 KB), `manifest.csv` (39 KB),
  `exclusions.csv` (7 KB), pluss `images/` (~195 bilder, stikkprøve viser
  30–170 KB/bilde → grovt anslått 12–15 MB totalt, ikke LFS-tungt) og `labels/`.
- Resultatdokumentene fra 19.08 (`TRAINING_RESULT_20260819.md`,
  `FP_INTERNAL_TK_RE_RESULT_20260819.md`, `FP_TRAINING_RESULT_20260819.md`,
  `TK_SEMANTIC_CORRECTION_20260819.md`).

`zapit_bilder/` (rådata, ~700 MB) er bevisst ekskludert i `.gitignore` — det er
trolig riktig og ikke et problem.

## Hvorfor det haster

To hele dagers arbeid — hele app_server-backenden og hele dagens
menneske-i-løkka-gjennomgang av vurderingskøen — finnes akkurat nå bare lokalt
på Casper sin maskin. Ingen historikk, ingen sikkerhetskopi. Dette er nøyaktig
risikoen fra premortem-scenario 4 (koordineringssvikt uten at noen merker det
før det er for sent).

## Foreslått sjekkliste (til diskusjon, ikke bestemt av meg)

**Codex committer:**
- `app_server/` (alle 5 filer)

**Casper/Claude committer:**
- `CLAUDE.md`
- `.codex_review/` — minst CSV-ene og markdown-beslutningsdokumentene
  (vurderingskø, importmanifest, korrespondanse). Vurder om de genererte
  kontaktark-/audit-bildemappene er verdt å ta med eller kan holdes lokale —
  jeg har ikke summert total størrelse på hele `.codex_review/`.
- `data/cleaned_pool_v2_20260820/` (alt, inkl. `images/`/`labels/` — ikke
  LFS-tungt basert på stikkprøven over)
- Resultatdokumentene fra 19.08 nevnt over

Jeg har ikke gjort noe med git selv — verken lest med skrivetilgang, staget
eller committet. Dette er bare funn og forslag til dere to.
