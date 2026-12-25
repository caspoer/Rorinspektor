# Rørinspektør: git-status, sensitive data og neste steg

*Oppsummering av analysen av arbeidstreet og HEAD i Rørinspektør-repoet, 16. november 2026.*

## Prioritet

**1. Sensitive data først.** Filene i `data/rorrapport_video/` inneholder lokale `C:/Users/...`-stier, `address_slug` og fritekst fra rapporter. Det kan være personopplysninger om kunder eller adresser. Før du gjør noe annet:

- Sjekk synligheten: `gh repo view --json visibility` eller se repo-innstillingene på GitHub. Hvis du ikke har `gh`, gjør det i nettleseren.
- Hvis repoet har vært offentlig, bør du gå ut fra at dataene er kopiert. Å gjøre repoet privat fjerner ikke kopier i klonede repoer, forks, cache eller crawlere. Vurder om du har en plikt til å varsle etter personopplysningsloven. Det bør avklares med noen som kan juss.
- Hvis repoet er privat, er risikoen lavere, men filene bør likevel fjernes fra sporing.

**2. Fjerne fra sporing er trygt, historikkrensking er ikke.** `git rm --cached` på de sensitive filene endrer bare neste commit. Historikken forblir uendret. `git filter-repo` og force-push er destruktive og påvirker alle som har klonet repoet. Det bør være en egen oppgave med eksplisitt godkjenning.

## Svar på beslutningene

| # | Forslag | Anbefaling |
| --- | --- | --- |
| 1 | Lokal `core.autocrlf=input` og `.gitattributes` på ny gren | **Ja.** Begge er trygge. Ikke kjør `git add --renormalize .` før diffen er gjennomgått. |
| 2 | `.claude/settings.local.json` i `.gitignore` | **Ja.** Fjern den fra sporing hvis den er staged eller committet. |
| 3 | Tilbakeføre `Untitled-1.txt` | **Ja, etter backup.** Flytt backupen utenfor repoet, ikke bare til `/tmp`, som forsvinner ved omstart. Dette overskriver filen, så det krever godkjenning. |
| 4 | Gjøre repoet privat | **Ja, hvis det er offentlig.** Gjør sjekken i punkt 1 først. |
| 5 | Plan for `git rm --cached` og historikkrensking | **Ja, som separat plan.** Ingen rewrite eller force-push uten eksplisitt godkjenning. |

Ett tillegg: fjern de sensitive datafilene fra sporing på egen gren, og ikke push før det er besluttet hva som skal skje med historikken. Filene forsvinner da ikke fra arbeidstreet, og endringen blir synlig før den committes.

## Rekkefølge

1. Sjekk synlighet på GitHub.
2. Ta backup av `Untitled-1.txt` utenfor repoet og tilbakefør den.
3. Lag gren `chore/line-endings` med `.gitattributes`, endringer i `.gitignore` og `git rm --cached` på de sensitive filene. Ikke push.
4. Gjennomgå diffen med `git diff --cached --stat` før commit.
5. Planlegg historikkrensking separat.

## Verifisert og ikke verifisert

**Verifisert:** 324 diff-filer er CRLF-only. `Untitled-1.txt` er eneste reelle innholdsendring. `.gitattributes`-simuleringen gir ren status. HEAD er synkron med origin.

**Ikke verifisert:** om GitHub-repoet er privat nå. Om `pilot_40_rapporttekst.csv` inneholder kundetekst. Om Windows-Git har `core.autocrlf=true`.
