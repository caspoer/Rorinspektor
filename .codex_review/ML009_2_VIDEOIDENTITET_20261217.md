# ML-009.2 – Video Identity Integration (17.12.2026)

Status: implementert og testet med syntetiske data i skymiljøet. Ikke kjørt mot
ekte videoer, rapporter eller OCR. Ikke merget. Ingen modelltrening.

## Datagrunnlag (verifisert av Casper med PowerShell, ikke av Claude)

| Mål | Verdi |
|---|---|
| Videofiler totalt (OneDrive 776 + D: 768) | 1 544 |
| Unike videoer etter SHA-256 | 768 |
| Eksakte kopier | 776 |
| Lesefeil | 0 |
| Koblinger original → pseudonymisert | 776 (760 videoer med én OneDrive-kopi, 8 med to) |
| Unike VideoID-er | 768 |

`training/video_identity.py verifiser` kontrollerer disse tallene på nytt fra
CSV-filene (se kjøreplanen nedenfor). Testen `test_ekte_struktur_gir_768_unike_og_776_kopier`
bygger samme struktur syntetisk og kontrollerer at tellingene blir 1 544 / 768 / 768 / 776.

## Hva som er gjort

1. **Gjennomgang før ny kode.** Eksisterende pseudonymisering
   (`scripts/pseudonymize_zapit_media.py` på `feature/review-app-vurdering`) lager
   `V-<16 heks>` og `G-<16 heks>`. Samme VideoID-format og samme regex for
   inspeksjonskoden (`#([A-Z]{2}\d{4})`) er brukt. Ingen nye ID-er lages; ID-ene
   kommer fra den lokale koblingstabellen.
2. **Koblingstabellen i `training/match_videos.py`:** nytt `--video-mapping`.
   Adressen matches mot originalnavnene i tabellen (samme regel som før: eksakt
   navn foran delstreng, minst 6 tegn). Filen som åpnes er den pseudonymiserte
   kopien.
3. **Originale filnavn virker fortsatt:** `--videos-dir` er uendret. Det må velges
   enten `--videos-dir` eller `--video-mapping`, ikke begge.
4. **SHA-256 er identiteten:** filer med samme SHA-256 er én video. Den søkes én
   gang og telles én gang, også når den har flere originalnavn eller ligger i
   flere mapper.
5. **VideoID i pipelinen:** `findings_with_video.json` får `video_id`,
   `video_sha256` og pseudonymisert `video_fil`. Videoframes får navn etter
   VideoID, ikke adresse. Køen (`report_tk_review_queue.csv`) og stikkprøven får
   `video_id`, og køen får også `video_sha256`.
6. **Sporbarhet rapport → inspeksjon → strekk → video → meterstand → kandidat:**
   køraden har `report_group` (rapportens RPT), `report_segment` (S1, S2 …),
   `report_finding_index` (indeks i `findings_with_video.json`), `video_id`,
   `video_sha256`, `video_time_s`, `ocr_video_position_m` og `review_id`. Lokalt har
   `findings_with_video.json` i tillegg `video_inspeksjoner` (inspeksjonskoder fra
   originalnavnene) og adressen. RPT → adresse står i den lokale pseudonymfilen.
7. **Tvetydige og manglende koblinger føres i egne registre.** Hvert funn får
   `video_kobling_status` (`entydig` / `tvetydig` / `mangler`) med årsaker:

   | Årsak | Status |
   |---|---|
   | `flere_videoer_uklart_valg` – flere unike videoer, strekknavnet avgjør ikke | tvetydig |
   | `videoer_fra_flere_inspeksjoner` – rapportens videoer har ulike inspeksjonskoder | tvetydig |
   | `samme_video_flere_rapporter` – samme SHA-256 hører til flere rapporter | tvetydig |
   | `samme_video_flere_inspeksjoner` – samme innhold under flere inspeksjonskoder | tvetydig |
   | `noen_videoer_utilgjengelige` – en av videoene som skulle søkes mangler | tvetydig |
   | `ingen_video_for_rapport` | mangler |
   | `videofil_mangler_paa_disk`, `video_kan_ikke_aapnes` | mangler |
   | `originalnavn_med_ulikt_innhold` (fra koblingstabellen) | registreres |

   Registrene skrives alltid, også tomme: `video_mangler.local.csv` og
   `video_tvetydig.local.csv`. Tall uten adresser står i
   `match_videos_oppsummering.json`, sammen med behandlingstiden.
   **Ingen automatisk godkjenning:** tvetydige rader merkes i køen
   (`video_link_status`, `video_link_notes` og `VIDEO?` på kontaktarket) og blir
   `PENDING` i manifestet som alle andre rader. Testen
   `test_tvetydige_rader_godkjennes_ikke_automatisk` kontrollerer dette.
8. **Duplikatkontroll på tvers av datasplitt:**
   - I køen slås rapporter som deler en video (samme SHA-256) sammen til én
     `inspection_group` (det minste RPT-nummeret). Serveren splitter etter
     `inspection_group` (`server/dataset_preparation.py`, `sha256(seed:group)`),
     så samme video kan ikke havne i to splitter innenfor rapportkøen.
     `report_group` beholder rapportens egen RPT.
   - `video_identity.py kontroller-splitt` er en frittstående port: den nekter
     (exit 1) når samme video står i mer enn én split, på tvers av én eller flere
     CSV-filer.
9. **Regresjonstester med syntetiske data:** `training/tests/test_video_identity.py`
   (22) og `training/tests/test_video_identity_pipeline.py` (10).
10. **Ny ML-009-validering:** kan bare kjøres på Caspers PC (videoer, PDF-er og
    tesseract er der). Se kjøreplanen.

Funnet i egen gjennomgang og rettet før commit: når to rapporter slås sammen
til én `inspection_group`, ville samme strekknavn og meter i hver sin rapport
fått samme `observation_bundle`. Bunten og strekketiketten følger nå
`report_group`. Regresjonstesten
`test_sammenslaatte_rapporter_er_fortsatt_ulike_observasjoner` feiler på den
gamle koden og består på den nye.

Andre rettelser:
- `.gitignore`: `*.local` dekket bare filer som slutter på `.local`, ikke
  `*.local.json` og `*.local.csv`. Påstanden i koden om at pseudonymfilen er
  gitignorert stemte derfor ikke. Kontrollert med `git check-ignore`. Nå dekkes
  `*.local.json`, `*.local.csv`, `video_inventory*.csv` og `video_mapping*.csv`.
  Ingen sporede filer rammes.
- `training/match_videos.py`: en reell adresse og en brukersti i modulteksten er
  erstattet med oppdiktede eksempler.
- `ml009_stikkprove.py`: `--ekskluder` gjør en ny stikkprøve uavhengig av den
  forrige (samme RPT, kode og posisjon trekkes ikke på nytt). `evaluer` teller
  per koblingsstatus og har `krav_ml009_final_minst_24_vurdert`.

## Endrede filer

| Fil | Endring |
|---|---|
| `training/video_identity.py` | ny: koblingstabell, inventarkontroll, splittgrupper, splittport |
| `training/match_videos.py` | `--video-mapping`, SHA-256-duplikater, koblingsstatus, registre, oppsummering |
| `training/build_report_tk_candidates.py` | videokolonner, `report_group`, splittsikker `inspection_group`, `--krev-videoidentitet` |
| `training/ml009_stikkprove.py` | `video_id`, `video_kobling_status`, `--ekskluder`, telling per status |
| `training/tests/test_video_identity.py` | ny |
| `training/tests/test_video_identity_pipeline.py` | ny |
| `.gitignore` | lokale koblingsfiler |
| `.codex_review/ML009_2_VIDEOIDENTITET_20261217.md` | dette dokumentet |
| `.codex_review/FORSLAG_CODEX_VIDEOIDENTITET_20261217.md` | forslag til endringer i låste filer |

Ingen låste filer er endret.

## Tester (kjørt i skymiljøet 17.12.2026)

| Kommando | Resultat |
|---|---|
| `python -m pytest training/tests scripts/test_build_review_queue_manifest.py -q` | 144 passed, 2 skipped (før endringen: 112 passed, 2 skipped; +32 nye) |
| `python -m pytest training/tests scripts -q` | 153 passed, 2 skipped |
| `python -m pytest server -q` | 29 passed |
| `npm run test:app-server`, `test:trainer`, `test:report-snapshot`, `test:model-registry`, `test:review-manifest-builder` | består |
| `npm run test:review-import` | 1 av 2 feiler: `commitManifest gjenopptar delimport … idempotent etter cutover`. **Feiler likt på uendret HEAD (d013672)** i en egen arbeidskopi. Ikke forårsaket av ML-009.2; filen er Codex sin. |

De 2 hoppede testene krever PyMuPDF/pytesseract og ble hoppet over også før.

## Kjøreplan på Caspers PC (ML-009-validering)

Erstattet av én samlet kommando: se `ML009_2_LOKAL_VALIDERING_20261217.md` (`training/ml009_2_lokal_validering.py`). Stegene under er de samme, men kjøres der for hånd.

Alle utmapper er nye. Ingen kommando skriver over originaldata, og skriptene
nekter å skrive i en ikke-tom mappe.

```bat
cd C:\rorinspektor-pr15
git fetch origin claude/kind-allen-mhgaw9
git switch claude/kind-allen-mhgaw9
```

1. Kontroller inventaret (bare lesing; rehash av 5 tilfeldige filer):
```bat
python training\video_identity.py verifiser --koblingstabell C:\rorinspektor-training\video_mapping.local.csv --inventar C:\rorinspektor-training\video_inventory_sha256.csv --unikt-inventar C:\rorinspektor-training\video_inventory_unique.csv --forvent-unike 768 --sjekk-disk --rehash-antall 5
```
   Forventet: `"ok": true`, `unike_videoer` 768, `overflodige_kopier` 776.

2. Parse rapportene på nytt med rettet bildeparsing (commit 10186c3), til en ny mappe.
   `--reports-dir` er mappen med PDF-rapportene, den samme som sist:
```bat
python training\parse_reports.py --reports-dir "<mappen med PDF-rapportene>" --out C:\rorinspektor-training\reports_parsed_ml009_2
```
3. Rapport–video-kobling via koblingstabellen:
```bat
python training\match_videos.py --video-mapping C:\rorinspektor-training\video_mapping.local.csv --parsed-dir C:\rorinspektor-training\reports_parsed_ml009_2 --out C:\rorinspektor-training\reports_parsed_ml009_2
```
4. Kø med obligatorisk OCR, datokontroll, kontroll mot kjente bilder og videoidentitet
   (`--known-images` som tidligere kjøringer):
```bat
python training\build_report_tk_candidates.py --parsed-dir C:\rorinspektor-training\reports_parsed_ml009_2 --pseudonym-map C:\rorinspektor-training\report_pseudonyms.local.json --known-images "D:\Ny mappe\images" --out C:\rorinspektor-training\report_tk_queue_ml009_2 --krev-videoidentitet
```
5. Ny, uavhengig stikkprøve (nytt frø, forrige stikkprøve utelatt):
```bat
python training\ml009_stikkprove.py lag --parsed-dir C:\rorinspektor-training\reports_parsed_ml009_2 --pseudonym-map C:\rorinspektor-training\report_pseudonyms.local.json --out C:\rorinspektor-training\ml009_stikkprove_ml009_2 --fro 20261218 --ekskluder "<forrige stikkprove.csv>"
python training\ml009_stikkprove.py evaluer --csv C:\rorinspektor-training\ml009_stikkprove_ml009_2\stikkprove.csv
```

### Tall som skal rapporteres, og hvor de står

| Resultat | Kilde |
|---|---|
| Rapportfunn | `match_videos_oppsummering.json` → `funn`; `summary.json` → `counts.funn_totalt` |
| Tilgjengelige videoer | `unike_videoer_i_koblingstabell` (forventet 768) |
| Vellykkede videokoblinger | `funn_med_videoframe`; `videokobling.entydig/tvetydig/mangler` |
| OCR-godkjente kandidater | `summary.json` → `counts.i_koen` |
| Avviste meterstander | `counts.hoppet_over_ocr_meterstand_avviker` + `hoppet_over_rapportfoto_viser_annen_meterstand` |
| Datoavvik | `counts.hoppet_over_annen_inspeksjonsdato` |
| Uleselige meterstander | `counts.til_manuell_ocr_kontroll` (`manual_ocr_check.csv`) |
| Duplikater | `counts.hoppet_over_eksakt_duplikat_kjent`, `…_i_koen`, `flagget_naer_duplikat` |
| Per klasse og inspeksjonsgruppe | `reconciliation.per_class`; gruppér `report_tk_review_queue.csv` på `inspection_group` |
| Treffprosent | `ml009_stikkprove.py evaluer` → `andel_riktig_av_vurdert` og `per_videokobling` |
| Behandlingstid | `match_videos_oppsummering.json` → `behandlingstid_s` |

## Gjenstående blokkeringer

1. **Ingen kjøring mot ekte data.** Punkt 10 og alle tall over krever Caspers PC.
   Tallene i dette dokumentet er Caspers, ikke målt av Claude.
2. **Video på tvers av datakilder.** Sammenslåingen virker innenfor rapportkøen.
   Serveren bruker `group_id` foran `inspection_group`, så bilder fra andre kilder
   (videovurderingsbatcher med G-grupper, eldre datasett) kan komme fra samme
   video uten å bli slått sammen. Det krever at serveren får videoidentitet per
   bilde. Det er en låst fil; se forslaget til Codex.
3. **Manifestet tar ikke med `video_id`/`video_sha256`.**
   `scripts/build_review_queue_manifest.py` ignorerer ekstra kolonner, og
   importen er låst. Sporbarheten finnes i kø-CSV-en, men ikke i appens database.
   Se forslaget til Codex.
4. **De 15 gamle TK-kandidatene** (ML-009 punkt 1) ligger på Caspers PC og
   eventuelt i appens database. Koden lager nye kandidater i nye mapper med nye
   ID-er, men de gamle må arkiveres og ugyldiggjøres der de er importert. Det
   gjelder Codex sin database.
5. **Kundeopplysninger i GitHub fra før.** ML-009.2 legger ikke til noen og
   fjerner to. 16 sporede filer har likevel adresselignende strenger eller
   brukerstier, blant annet `training/tests/test_adressegruppe.py`,
   `training/tests/test_match_videos_segmenter.py`, `training/prepare_dataset_v3.py`,
   `parse_reports.py` og rotkopien `match_videos.py`. Git-historikken har dem
   også. Om adressene tilhører kunder er ikke kontrollert. Det krever en egen
   opprydding, og eventuell historikkrensing etter `REPO_PRIVAT_OG_HISTORIKK_PLAN_20260820.md`.
6. **Testen `test:review-import` feiler fra før** (se tabellen). Den hører til Codex.
7. **Strekknavn i filnavnene er ikke kontrollert** mot ekte data (gjelder fortsatt
   fra PR #15). Uten strekknavn blir adresser med flere videoer `tvetydig`.
