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
- Seks filer er sporet i `agents/mcp-server-configurations` og dermed pushet til
  `origin`:
  - `data/rorrapport_video/dataset_manifest.csv`
  - `data/rorrapport_video/rorrapport_video_sft.json`
  - `data/rorrapport_video/rorrapport_video_sft.orig.json`
  - `data/rorrapport_video/pilot_40_rapporttekst.csv`
  - `data/rorrapport_video/vurderingsliste_rorrapport_video.csv`
  - `training/pin_rorrapport_video_list.txt` (769 absolutte OneDrive-stier,
    generert fra SFT-filen)
- Filene inneholder lokale `C:/Users/...`-stier, `address_slug`, mappe-/kodefelt
  og/eller rapportfritekst. Innholdet er ikke gjengitt her.
- Siste commit før opprydningen, `71b96714`, endret `rorrapport_video_sft.json`
  og la den gamle versjonen inn som `rorrapport_video_sft.orig.json`. Begge er
  sporet.
- Lokal opprydding er gjort på grenen `chore/line-endings`:
  - `f0c83085`: de fem `data/rorrapport_video/`-filene er fjernet fra index.
  - `c7ab5598`: `training/pin_rorrapport_video_list.txt` er fjernet fra index.
  - Alle filene ligger fortsatt på disk. Commit-ene er **ikke pushet**.

## Vurdering

- `git rm --cached` hindrer at filene følger med i nye commits. Den fjerner ikke
  blobs fra historikken eller fra `origin`.
- Så lenge repoet har vært offentlig, må dataene antas å kunne være kopiert.
  Å gjøre repoet privat stopper videre eksponering, men fjerner ikke kloner,
  forks, cache eller crawler-kopier.
- Personopplysningsloven/GDPR: avklar eventuell varslingsplikt med noen som kan
  juss. Dette dokumentet konkluderer ikke i spørsmålet.

## Brancher med sensitive filer i tip

Kartlagt 16.11.2026 med `git branch -r --contains c315eac8`,
`git for-each-ref`, `git cat-file -e` per branch og `git rev-list --count` mot
default. `c315eac8` er commit-en som opprinnelig la inn filene.

| Branch | Tip | Sensitive filer i tip | Forhold til default |
|---|---|---|---|
| `claude/dazzling-faraday-NQNew` (default, `origin/HEAD`) | `904aa830` | `dataset_manifest.csv`, `rorrapport_video_sft.json` | — |
| `agents/mcp-server-configurations` | `71b96714` | alle fem + `pin_rorrapport_video_list.txt` | default + 1 commit |
| 5 × `copilot/task-91504176-*` | `904aa830` eller 5 commits bak | `dataset_manifest.csv`, `rorrapport_video_sft.json` | fullt merget, ingen unike commits |
| `codex/safety-pre-venv-clean-20260820` (kun lokal) | `3f3e239b` | `dataset_manifest.csv`, `rorrapport_video_sft.json` | 5 foran / 35 bak, ikke merget, ingen upstream |
| `claude/clever-thompson-jP47k`, `claude/elegant-brown-cute7`, `caspoer-patch-1` | — | ingen | — |

Merknader:

- `git branch -r --contains c315eac8` viser 8 refs, inkludert `origin/HEAD`.
  Alle fem copilot-branchene inneholder den opprinnelige commiten, men er fullt
  merget inn i default og har dermed ingen unikt arbeid.
- `71b96714` finnes bare på `agents/mcp-server-configurations` og på den lokale
  `chore/line-endings`.
- `codex/safety-pre-venv-clean-20260820` er ikke pushet. Den må renses eller
  rebases før den eventuelt pushes.
- `chore/line-endings` er basert på `agents` og inneholder `71b96714`. Den kan
  pushes til `agents` som fast-forward, men **ikke** til default som den er:
  da ville hele `71b96714` (1021 filer) blitt dratt inn i default.

## Pipeline-avhengighet

Søkt i hele repoet etter filnavnene. Resultat:

- Ingen bygg, tester eller automatisk pipeline leser filene.
- `prepare_dataset.py` refererer ikke til dem. Den bruker `zapit_bilder/` og
  valgfrie videoframes via egne argumenter.
- `training/update_rorrapport_video_paths.py` er et engangsskript: leser
  `rorrapport_video_sft.orig.json`, skriver `rorrapport_video_sft.json` og
  `vurderingsliste_rorrapport_video.csv`.
- `training/make_pin_list.py` genererer pin-listen fra
  `rorrapport_video_sft.json`.
- `training/pin_rorrapport_video.ps1` og
  `training/hydrate_rorrapport_video.ps1` leser pin-listen fra
  `training/pin_rorrapport_video_list.txt` (standardparameter).
- LLaMA-Factory-registreringen er beskrevet i README og ligger utenfor repoet
  (`ailere/LLaMA-Factory/data/dataset_info.json`). Den peker på en absolutt sti.
  Ingenting i dette repoet leser SFT-filen under trening. Om den eksterne
  konfigurasjonen faktisk finnes, er ikke verifisert.
- Trening er i dag blokkert av frysegaten: 0 av 393 rader har ekte
  rapporttekst, videoene er OneDrive-plassholdere, og frysegaten er FAIL.

Konsekvens: å fjerne filene fra Git bryter ingen automatisk pipeline. De lokale
filene må beholdes for engangsskriptene og for den eksterne
LLaMA-Factory-registreringen.

## Anbefalt datalagring utenfor repoet

- Kanonisk kopi: `C:/rorinspektor-training/data/rorrapport_video/` — utenfor
  repoet, i samme lokale treningsrot som `data/`, `data_v2/` og `data_v3/`.
  Mappen finnes ikke der ennå og må opprettes ved en eventuell kopiering.
- Arbeidskopien i `data/rorrapport_video/` (på D:) kan beholdes som gitignorert
  lokal kopi, slik at engangsskriptene virker uten endring.
- Hvis LLaMA-Factory skal lese den kanoniske kopien i stedet, må `file_name` i
  den eksterne `dataset_info.json` oppdateres. Det er en egen endring utenfor
  dette repoet.
- Pin-listen kan gjenskapes med `training/make_pin_list.py` og trenger ikke
  lagres i Git.
- Ta backup på kryptert ekstern disk eller annen tilgangskontrollert lagring.
  OneDrive er bare aktuelt hvis skylagring er ønsket.
- Ikke slett filene. Flytting eller sletting krever egen godkjenning.

## Branch-strategi uten historikkrewrite

Anbefalt rekkefølge, alt med vanlige commits og uten force-push:

1. **Default** (`claude/dazzling-faraday-NQNew`): egen, minimal commit basert på
   `904aa830` som fjerner `dataset_manifest.csv` og `rorrapport_video_sft.json`
   og legger til `.gitattributes`/`.gitignore`. Ikke gjenbruk
   `chore/line-endings` her.
2. **`agents/mcp-server-configurations`**: push `chore/line-endings` som
   fast-forward. Den fjerner alle fem filene og pin-listen.
3. **Copilot-branchene**: anbefalt å slette de fem, siden de er fullt merget og
   stale. Alternativt kan hver av dem få en egen cleanup-commit.
4. **`codex/safety-pre-venv-clean-20260820`**: lokal, ikke pushet. Rens den
   eller rebase den på renset default før eventuell push.
5. **Historikkrewrite**: fortsatt egen, senere oppgave med eksplisitt
   godkjenning.

## Forutsetninger før en rewrite

1. Repoet gjøres privat: GitHub → Settings → Danger Zone → Change visibility.
   **Utført 16.11.2026, verifisert med HTTP 404 for anonym tilgang.**
2. Alle som har en klone avtaler tidspunkt. Ingen aktive endringer under rewrite.
3. Ta en full speilbackup utenfor repoet først.
4. Beslutt om alle brancher og tags skal renses, eller bare berørte brancher.
5. Bekreft at de seks filene kan fjernes fra historikken. Behold lokale kopier
   utenfor repoet dersom de trengs til analyse eller trening.
6. Ikke kjør rewrite på arbeidskopien som brukes daglig. Bruk en fersk klone.

## Utkast til kommandoer (IKKE KJØRT)

```bash
# 1. Speilbackup utenfor repoet, f.eks. på ekstern disk
git clone --mirror /mnt/c/Users/<bruker>/Rorinspektor \
  /path/til/Rorinspektor-backup-20261116.git

# 2. Fersk klone for selve rewrite
git clone /mnt/c/Users/<bruker>/Rorinspektor /path/til/Rorinspektor-rewrite
cd /path/til/Rorinspektor-rewrite
git remote set-url origin https://github.com/caspoer/Rorinspektor.git

# 3. Fjern filene fra hele historikken
#    git-filter-repo må være installert (pip install git-filter-repo).
git filter-repo --invert-paths \
  --path data/rorrapport_video/dataset_manifest.csv \
  --path data/rorrapport_video/rorrapport_video_sft.json \
  --path data/rorrapport_video/rorrapport_video_sft.orig.json \
  --path data/rorrapport_video/pilot_40_rapporttekst.csv \
  --path data/rorrapport_video/vurderingsliste_rorrapport_video.csv \
  --path training/pin_rorrapport_video_list.txt

# 4. Verifiser før push
git log --all --oneline -- data/rorrapport_video/
git rev-list --objects --all | \
  grep -E 'dataset_manifest|rorrapport_video_sft|pilot_40|vurderingsliste|pin_rorrapport_video_list' \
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

- `git log --all -- <de seks stiene>` gir 0 treff.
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
5. Hvilke brancher skal oppdateres nå? **Anbefalt: default og
   `agents/mcp-server-configurations` nå; slett de fem stale
   copilot-branchene; la `codex/safety-pre-venv-clean-20260820` være lokal til
   den er rebaset.**
6. Hvor skal dataene ligge? **Anbefalt:
   `C:/rorinspektor-training/data/rorrapport_video/` som kanonisk kopi, med
   gitignorert arbeidskopi i repoet.**
