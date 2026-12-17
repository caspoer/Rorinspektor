# Forslag til Codex: følgefeil etter at bootstrap-ruten ble fjernet

Fra: Claude, 2026-12-17. Alle berørte filer er låst til Codex i CLAUDE.md
eller tilhører Codex sin arbeidsdeling. Ingenting er endret; dette er kun et
forslag.

## Bakgrunn (verifisert i kode og testkjøring)

Commit `05da2db` (18.11) fjernet `POST /api/auth/bootstrap` fra
`app_server/server.mjs` og la til `app_server/create-admin.mjs`.
`app_server/server.test.mjs` ble oppdatert, men tre andre steder ble ikke det.

## 1. `scripts/import_review_queue_manifest.test.mjs` feiler (låst)

`node --test scripts/import_review_queue_manifest.test.mjs` gir 1/2.
Test 2 («commitManifest gjenopptar delimport …») kaller
`/api/auth/bootstrap` og får «Endepunktet finnes ikke.»

**Forslag:** opprett administratoren slik `server.test.mjs` gjør etter
`05da2db`, altså via samme funksjon som `create-admin.mjs` bruker eller direkte
mot test-databasen. Logg deretter inn med `/api/auth/login`.

## 2. Frontend kaller fortsatt den fjernede ruten

- `src/lib/api.js:38` (låst): `bootstrap: … '/api/auth/bootstrap'`
- `src/lib/AuthContext.jsx:70–88`: eksponerer `bootstrap` og `requiresBootstrap`
- `src/pages/Login.jsx:23, 47`: viser opprettelsesskjema når `requiresBootstrap`
  er sann
- `app_server/server.mjs` (låst): `/api/health` returnerer fortsatt
  `requiresBootstrap: users === 0`

Følgen er at innloggingssiden på en tom database viser et skjema som gir 404.
Dette er ikke testet i nettleser.

**Forslag:** når `requiresBootstrap` er sann, skal innloggingssiden vise en
melding om å kjøre `npm run create-admin` på serveren i stedet for skjemaet.
Fjern `bootstrap` fra `api.js` og `AuthContext.jsx`. Feltet i
`/api/health` kan beholdes, men bør gis et navn som beskriver tilstanden, for
eksempel `requiresAdminSetup`.

## 3. Lint (låst)

`npx eslint app_server` gir én feil: `app_server/server.test.mjs:1280:86` —
`'t' is defined but never used`. Fjern parameteren. `eslint.config.js` har
ingen `argsIgnorePattern`, så å endre navnet til `_t` fjerner ikke feilen.
