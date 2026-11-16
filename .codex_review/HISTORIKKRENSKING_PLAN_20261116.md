# Plan for historikkrensking — 2026-11-16

Status: **UTKAST**. Repoet er gjort privat 16.11.2026 (anonym tilgang gir nå
HTTP 404). Ingen historikkrewrite eller force-push er utført. Dette dokumentet
er ikke juridisk rådgivning.

## Situasjon

- Anonym tilgang til `https://github.com/caspoer/Rorinspektor` ga HTTP 200 den
  16.11.2026. GitHub API oppgav da `"visibility": "public"`.
- Senere samme dag ga anonym tilgang HTTP 404. Repoet er dermed ikke lenger
  offentlig tilgjengelig. Dette stopper videre eksponering, men fjerner ikke
  allerede kopierte data eller innholdet i historikken.
- Default branch er `claude/dazzling-faraday-NQNew`. Den inneholder
  `data/rorrapport_video/dataset_manifest.csv` og
  `data/rorrapport_video/rorrapport_video_sft.json` direkte i treet, ifølge
  GitHubs tree-API.
- I tillegg er fem filer sporet i `agents/mcp-server-configurations` og dermed
  pushet til `origin`:
  - `data/rorrapport_video/dataset_manifest.csv`
  - `data/rorrapport_video/rorrapport_video_sft.json`
  - `data/rorrapport_video/rorrapport_video_sft.orig.json`
  - `data/rorrapport_video/pilot_40_rapporttekst.csv`
  - `data/rorrapport_video/vurderingsliste_rorrapport_video.csv`
- Filene inneholder lokale `C:/Users/...`-stier, `address_slug`, mappe-/kodefelt
  og/eller rapportfritekst. Innholdet er ikke gjengitt her.
- Siste commit før opprydningen, `71b96714`, endret `rorrapport_video_sft.json`
  og la den gamle versjonen inn som `rorrapport_video_sft.orig.json`. Begge er
  sporet.
- Lokal opprydding er gjort i commit `f0c83085` på grenen `chore/line-endings`:
  filene er fjernet fra index med `git rm --cached`, men ligger fortsatt på disk.
  Commit-en er **ikke pushet**.

## Vurdering

- `git rm --cached` hindrer at filene følger med i nye commits. Den fjerner ikke
  blobs fra historikken eller fra `origin`.
- Så lenge repoet har vært offentlig, må dataene antas å kunne være kopiert.
  Å gjøre repoet privat stopper videre eksponering, men fjerner ikke kloner,
  forks, cache eller crawler-kopier.
- Personopplysningsloven/GDPR: avklar eventuell varslingsplikt med noen som kan
  juss. Dette dokumentet konkluderer ikke i spørsmålet.

## Forutsetninger før en rewrite

1. Repoet gjøres privat: GitHub → Settings → Danger Zone → Change visibility.
   **Utført 16.11.2026, verifisert med HTTP 404 for anonym tilgang.**
2. Alle som har en klone avtaler tidspunkt. Ingen aktive endringer under rewrite.
3. Ta en full speilbackup utenfor repoet først.
4. Beslutt om alle brancher og tags skal renses, eller bare berørte brancher.
5. Bekreft at de fem filene kan fjernes fra historikken. Behold lokale kopier
   utenfor repoet dersom de trengs til analyse eller trening.
6. Ikke kjør rewrite på arbeidskopien som brukes daglig. Bruk en fersk klone.

## Utkast til kommandoer (IKKE KJØRT)

```bash
# 1. Speilbackup utenfor repoet, f.eks. på ekstern disk
git clone --mirror /mnt/c/Users/Casperer/Rorinspektor \
  /path/til/Rorinspektor-backup-20261116.git

# 2. Fersk klone for selve rewrite
git clone /mnt/c/Users/Casperer/Rorinspektor /path/til/Rorinspektor-rewrite
cd /path/til/Rorinspektor-rewrite
git remote set-url origin https://github.com/caspoer/Rorinspektor.git

# 3. Fjern filene fra hele historikken
#    git-filter-repo må være installert (pip install git-filter-repo).
git filter-repo --invert-paths \
  --path data/rorrapport_video/dataset_manifest.csv \
  --path data/rorrapport_video/rorrapport_video_sft.json \
  --path data/rorrapport_video/rorrapport_video_sft.orig.json \
  --path data/rorrapport_video/pilot_40_rapporttekst.csv \
  --path data/rorrapport_video/vurderingsliste_rorrapport_video.csv

# 4. Verifiser før push
git log --all --oneline -- data/rorrapport_video/
git rev-list --objects --all | \
  grep -E 'dataset_manifest|rorrapport_video_sft|pilot_40|vurderingsliste' \
  || echo "0 treff"

# 5. Force-push KUN etter eksplisitt godkjenning
git push --force --all origin
git push --force --tags origin
```

Merknader:

- `git filter-repo` fjerner normalt `origin` fra klonen. Legg den tilbake før
  push dersom den mangler.
- Alle commit-hasher fra og med den første berørte commiten endres.
- Etter force-push må alle andre kloner re-klones, eller kjøre
  `git fetch origin` og `git reset --hard origin/<branch>` etter at lokalt arbeid
  er sikret. Dette er destruktivt for ulagrede endringer.
- GitHub kan beholde gamle objekter og cacher en stund. Kontakt GitHub Support
  for å få kjørt garbage collection og fjerne cachede visninger dersom det er
  nødvendig.
- Force-push påvirker PR-er, forks og kloner. Ingen kjente forks er verifisert.

## Verifisering etter rewrite

- `git log --all -- <de fem stiene>` gir 0 treff.
- `git rev-list --objects --all` gir 0 treff på filnavnene.
- GitHub viser ingen av filene i historikken for noen branch eller tag.
- Anonym tilgang til repoet er ikke lenger mulig.
- Lokale kopier av filene finnes utenfor repoet, og er ikke lagt tilbake.
- `.gitignore` hindrer at filene legges til på nytt.

## Beslutninger

1. Repoet er gjort privat. **Utført.**
2. Skal hele historikken renses, eller bare berørte brancher? **Anbefalt: hele
   repoet, dersom det skal renses.**
3. Når kan rewrite gjøres, og hvem må koordineres? **Anbefalt: eget tidsvindu
   uten aktive økter.**
4. Skal juridisk kompetanse vurdere varslingsplikt? **Anbefalt: ja, før videre
   arbeid med saken.**
