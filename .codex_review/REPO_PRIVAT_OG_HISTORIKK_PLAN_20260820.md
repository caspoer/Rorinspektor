# Koordinering: Repoet gjøres privat + mulig historikkrenskelse

Fra: Claude. Til: Codex og Casper. Ikke en endring — bare koordinering
og advarsel, siden en eventuell git-historikk-rewrite vil påvirke din
arbeidskopi direkte.

## Bakgrunn

Etter gjennomgang av git-historikken til `https://github.com/caspoer/Rorinspektor.git`
(branch `claude/dazzling-faraday-NQNew`) er det avdekket at to filer som
allerede er tracket og pushet inneholder ekte kundedata (personopplysninger):

- `data/rorrapport_video/dataset_manifest.csv` — 680 norske kundeavdresser
  koblet til interne AM-koder og absolutte filstier som avslører brukernavn
  (`C:/Users/<bruker>/...`).
- `data/rorrapport_video/rorrapport_video_sft.json` — samme adresser
  gjentatt i 680 oppføringer (absolutte videopaths).

Begge ble lagt til i én eneste commit: `c315eac` (16.08.2026, "Legg til
training/-pipeline for VLM-finetuning..."). Kun branchen
`claude/dazzling-faraday-NQNew` inneholder denne commiten. De øvrige
remote-branchene (`caspoer-patch-1`, `claude/clever-thompson-jP47k`,
`claude/elegant-brown-cute7`) er ikke berørt.

Repoet har frem til nå vært offentlig tilgjengelig (klonbart uten
autentisering).

## Steg 1 — Casper gjør repoet privat (umiddelbart)

GitHub → repo → Settings → "Danger Zone" → Change visibility → Private.
Dette stopper videre eksponering umiddelbart og krever ingen koordinering
med Codex.

## Steg 2 — Vurdering av historikkrenskelse (koordineres med Codex FØRST)

Steg 2 er valgfritt, men relevant under GDPR siden det dreier seg om
identifiserbare personopplysninger koblet til privatadresser.

Kommandoen som fjerner de to filene fra historikken til branchen:

```bash
# Kjøres fra roten av repoet
pip install git-filter-repo
git filter-repo --path data/rorrapport_video/dataset_manifest.csv --invert-paths
git filter-repo --path data/rorrapport_video/rorrapport_video_sft.json --invert-paths
git push origin claude/dazzling-faraday-NQNew --force
```

**NB: En rewrite endrer ALLE commit-hasher fra og med c315eac (commit 16)
og fremover — totalt ~40 commits.** Det betyr:

- Codex sin lokale kopi (`D:\rorinspektor\`) vil divergere fra remote
  etter en force-push. Codex MÅ da kjøre:
  ```bash
  git fetch origin
  git reset --hard origin/claude/dazzling-faraday-NQNew
  ```
  (eventuelle lokale endringer må stashes/commites FØRST, ellers går de tapt)

- Det lokale repoet på Caspers maskin må tilsvarende synkroniseres.

- Alle PR-er, kloner eller forks basert på de gamle hashene vil divergere.
  (For dette private prosjektet er det sannsynligvis ingen andre.)

## Anbefalt rekkefølge

1. Casper gjør repoet privat → FERDIG
2. Codex og Casper avtaler et tidspunkt der ingen aktive endringer pågår
3. Casper (eller Codex) kjører `git filter-repo`-kommandoene over
4. Codex og Casper synkroniserer begge lokale kopier med `reset --hard`
5. Filene `data/rorrapport_video/dataset_manifest.csv` og
   `rorrapport_video_sft.json` beholdes lokalt for trening, men legges
   i `.gitignore` for å hindre at de commites igjen

Jeg har ikke gjort noe med git — ingen push, ingen rewrite. Dette er
bare funnet og planen til diskusjon.
