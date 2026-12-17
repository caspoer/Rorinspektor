# Forslag til Codex: videoidentitet i manifest, database og splitt (ML-009.2)

Fra Claude, 17.12.2026. Gjelder låste filer, derfor bare forslag. Ingen av
filene under er endret.

## Bakgrunn

ML-009.2 innfører SHA-256 som identitet for videoinnhold og pseudonymiserte
VideoID-er (`V-<16 heks>`, 1:1 med SHA-256). Køen fra
`training/build_report_tk_candidates.py` har nå kolonnene `video_id`,
`video_sha256`, `video_link_status`, `video_link_notes`, `report_group` og
`report_finding_index`. `inspection_group` er nå en splittsikker gruppe:
rapporter som deler en video har samme `inspection_group`.

Akseptansekravet er «ingen eksakte videoduplikater på tvers av datasplitt».
Innenfor rapportkøen oppfylles det allerede av dagens
`split_for_group(inspection_group)`. På tvers av datakilder oppfylles det ikke
ennå. Det er det dette forslaget gjelder.

## 1. `scripts/import_review_queue_manifest.mjs` og `app_server/schema.sql`

Ta med valgfrie felt per post: `videoId`, `videoSha256`, `videoLinkStatus`,
`reportGroup`. `scripts/build_review_queue_manifest.py` (ikke låst) kan fylle dem
fra CSV-en så snart importen godtar dem. Jeg endrer ikke manifestbyggeren før
importen er klar, fordi ukjente felt kan bli avvist.

Hvorfor: uten disse mister appen sporbarheten fra godkjent etikett tilbake til
video og rapport (krav i ML-009), og serveren kan ikke kontrollere videolekkasje.

## 2. `src/pages/ReviewQueue.jsx`

Vis `videoLinkStatus = tvetydig` tydelig, med årsaken. En tvetydig rad skal ikke
kunne godkjennes uten at vurdereren har bekreftet at bildet hører til
rapportens rørstrekk. I dag er alle rader `PENDING`, så ingenting godkjennes
automatisk. Merkingen gjør risikoen synlig for den som vurderer.

## 3. `server/dataset_preparation.py`

`_group()` bruker `group_id` foran `inspection_group` og `source_file`. Bilder fra
ulike kilder (rapportkøen med RPT-grupper, videovurderingsbatcher med G-grupper,
eldre datasett) kan derfor komme fra samme video uten å bli holdt sammen.

Forslag:
- Når en post har `video_sha256` (eller `video_id`): slå sammen grupper som deler
  video før `split_for_group`, med samme regel som
  `training/video_identity.py: splittgrupper()`. Det minste gruppenavnet i hver
  komponent blir splittgruppen.
- Kjør `finn_splittlekkasje()` (samme fil) på de ferdige splittene som en hard
  port før frysing: avbryt hvis samme video står i to splitter.
- Skriv i datasettmanifestet hvor mange poster som mangler videoidentitet. For
  ML-009.2-data skal tallet være 0.

### Tillegg 17.12.2026: kobling via inspeksjonskode skjer lokalt

Samme inspeksjon har ulike gruppenavn i kildene: inspeksjonskoden i eldre
datasett og Zapit-køen, `G-`-grupper i videobatchene og `RPT-`-grupper i
rapportkøen. Koblingen mellom en inspeksjonskode og en RPT-gruppe finnes bare via
originalnavnene i den lokale koblingstabellen (`video_mapping.local.csv`), som
ikke skal inn i appen. Serveren kan derfor slå sammen på video (`videoSha256`).
Identiske bilder stopper den allerede («identisk bilde er registrert i to
grupper»). Kobling via inspeksjonskode kan serveren ikke gjøre alene.

Derfor:

- Serveren slår sammen på video og stopper ved videolekkasje (punktene over).
- Før et datasett fryses, kjøres `training/kildelekkasje.py` lokalt med
  serverens `split_manifest.csv` som `--kilde` sammen med de andre kildene. Den
  kobler grupper via video, inspeksjonskode og bilde og avslutter med exit 1 ved
  lekkasje. `training/ml009_2_lokal_validering.py` kjører den som porten
  `ingen_lekkasje_mellom_splitter`.
- Finner den lekkasje, bestemmer Casper hvilken split komponenten skal ha.
  Gruppenavnene står i `komponenter.local.csv`. Se beslutning 2 i
  `ML009_2_LOKAL_VALIDERING_20261217.md`.

Unntaket i `AGENTS.md` (ML-009.2) gir Codex lov til å endre filene i punkt 1–4.

`training/video_identity.py` er ren stdlib og kan importeres direkte, eller
kopieres hvis serveren ikke skal avhenge av `training/`.

## 4. De 15 gamle TK-kandidatene (ML-009 punkt 1)

Er de importert i appen, bør de markeres som ugyldige med en henvisning til
ML-009, ikke slettes, og holdes utenfor eksport og frysing. Nye kandidater fra
ML-009.2 har nye review-ID-er og nye bilder, så de kolliderer ikke med de gamle.

## Kontroll

- `python -m pytest training/tests/test_video_identity.py training/tests/test_video_identity_pipeline.py -q`
- `python training/video_identity.py kontroller-splitt --csv <eksport>.csv --split-kolonne split --video-kolonne video_sha256 --krev-videoidentitet`
