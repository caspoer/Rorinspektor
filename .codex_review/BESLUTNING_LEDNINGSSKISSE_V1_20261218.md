# Beslutning: ledningsskisse i Rørinspektør v1

Dato: 2026-12-18
Status: godkjent av brukeren (alle sju anbefalinger godtatt)
Rekkefølge: bygges **etter** at de manglende kravene i pilotporten (issue #7) er på plass. Skisse er ikke et krav i pilotporten.

## Beslutninger

| # | Spørsmål | Beslutning |
|---|---|---|
| 1 | Hva skal skissen være? | Ledningsskisse for oppdraget. Ikke frihånd oppå observasjonsbilder i v1. |
| 2 | Autoutkast fra data? | Ja. Skissen lages automatisk fra oppdragsdata og er tydelig merket som utkast til operatøren har kontrollert den. |
| 3 | Én skisse per oppdrag eller per strekk? | Én skisse per oppdrag i v1. Per strekk kan komme senere. |
| 4 | Bakgrunn | Blankt rutenett. Kartutsnitt fra Kartverket er utsatt: det krever nettilgang, avklarte bruksvilkår og en personvernvurdering. |
| 5 | Låste filer | Codex gjør integrasjonen i låste filer. Claude kan lage selve komponenten i nye, ulåste filer. |
| 6 | Bruk i felt | Designes for berøring først: store trykkflater (minst 44–48 px), fungerer på nettbrett med finger og penn. |
| 7 | Krav for godkjenning? | Nei. Rapporten kan godkjennes uten skisse i v1. |

## Hva som finnes i koden i dag

- Ingen skissefunksjon. Søk etter «skisse» og «sketch» gir bare treff i ESP32-koden, der «sketch» betyr Arduino-program.
- Et oppdrag har `segmenter[]` (se `migrateJob` i `src/lib/storage.js`). Hvert segment har blant annet `fraKum`, `tilKum`, `retning`, `lengde`, `dim`, `material` og `obs[]`.
- Det finnes **ingen geometri**: ingen koordinater, vinkler eller himmelretning. Et autoutkast kan derfor bare vise hvordan kummer og strekk henger sammen (topologi) og avstander langs strekket, ikke riktig plassering i terrenget.

## Foreslått arbeidsdeling

**Claude (nye, ulåste filer):**

1. `src/lib/sketchLayout.js`: ren funksjon som lager et utkast fra `job.segmenter`. Kummer blir noder (samme kumnavn = samme node), segmenter blir linjer med lengde, dimensjon og materiale, og observasjoner plasseres etter avstand langs linjen. Ingen tilgang til lagring eller nett.
2. `src/lib/sketchLayout.test.mjs`: tester for sammenkobling av kummer, rekkefølge av observasjoner, manglende lengde og tomme oppdrag.
3. `src/components/LedningsSkisse.jsx`: visning og redigering på rutenett (flytte kummer, legge til og fjerne linjer, tekstetiketter), med berøring først. Tar inn utkast og lagret skisse, og sender endringer ut via en `onChange`-prop.

**Codex (låste filer):**

1. Lagring av skissen per oppdrag i database og API (`app_server/schema.sql`, `app_server/db.mjs`, `app_server/server.mjs`, `src/lib/api.js`, `src/lib/storage.js`), med versjon og en markering av om den er operatørkontrollert.
2. Fane eller seksjon for skissen i `src/pages/JobDetail.jsx`.
3. Valgfri visning av skissen i `src/pages/Report.jsx`, i `src/lib/exportPdf.js` og i rapport-snapshot (`src/lib/reportSnapshot.js`). Et utkast som ikke er kontrollert skal ikke komme med i en godkjent rapport uten at operatøren har bekreftet det.
4. Godkjenning av rapport skal **ikke** blokkeres av manglende skisse (beslutning 7).

## Åpne spørsmål til senere

- Skal skissen vise strømningsretning med piler (fra `retning`)?
- Skal en kontrollert skisse låses sammen med rapportversjonen, slik PDF-en gjør i dag med SHA-256?
- Kartbakgrunn: hvilken kilde og hvilke bruksvilkår, hvis den skal komme etter v1?
