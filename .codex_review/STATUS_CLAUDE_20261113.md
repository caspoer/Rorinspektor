# Statusrunde 2026-11-13 — Claude

Fra: Claude. Oppfølging av `NESTE_STEG_CLAUDE4_20260906.md` og `OPPDRAG_CLAUDE_CODE_20260906.md`.
Ingen commit, ingen push, ingen trening, ingen modellaktivering, ingen databaseimport.
Ingen originalbilder eller -videoer er endret.

## 1. Endrede filer

| Fil | Endring |
|---|---|
| `prepare_dataset.py` (rot) | Gruppebasert `split_val` (hele inspeksjoner holdes ut samlet), valgfri `group` i `sharegpt_record`, `strip_group`, `inspection_group` for zapit-bilder, `_group` fjernes før JSONL-skriving |
| `training/tests/test_split.py` | Sti peker til rotmappen, der `prepare_dataset.py` ligger |
| `.codex_review/sanitized_delivery_20261113/` (ny) | Ny personvernrenset leveranse: `manifest.json`, to CSV-er, `PRIVACY_CHECK.md` |
| `.codex_review/sanitized_delivery_20260905/DO_NOT_SHARE.md` (ny) | Advarsel på den gamle leveransen, som inneholder fritekst med adressebaserte begrunnelser |
| `.codex_review/path_pseudonym_map_20261113.local` (ny) | Lokal mapping, gitignorert via `*.local`. Ikke commit |
| `.codex_review/STATUS_CLAUDE_20261113.md` | Denne filen |

Ikke endret av meg: `.github/hooks/oko.json` (modifisert i arbeidstreet, ikke av denne økten). Ingen låste filer er endret.

## 2. Tester og resultater

Python-miljø: `C:\Users\Casperer\.venvs\rorinspektor-test` (utenfor repoet, Python 3.12.10). `.venv-yolo` finnes ikke på denne maskinen.
Kjøring: `…\rorinspektor-test\Scripts\python.exe -m pytest training/tests -q -p no:cacheprovider`

| Suite | Før | Etter |
|---|---|---|
| `training/tests` | 48 passed, 1 collection error (`test_split.py`) | **57 passed, 0 errors** |
| `training/tests/test_split.py` (9 tester) | import-feil | 9 passed (også som script) |
| `training/verify_candidate_v2.py` | ikke kjørt | **overall_ok = False**, se punkt 4 |
| `server/test_*.py` | ikke kjørt | 29 passed, 4 subtests |
| `node --test` | ikke kjørt | 17 passed, 0 failed |
| `npm run build` | ikke kjørt | grønn |
| `npm run lint` (`eslint .`) | avbrutt i tidligere runde | **exit 0** |

## 3. Tellinger (fra underlaget, verifisert mot filene)

| Kategori | Antall | Kilde |
|---|---:|---|
| TK treningsklare | 3 | `freeze_gate_result.json` |
| RE treningsklare | 48 | samme |
| RB / FS i aktiv fasit | 0 | ikke en del av fp-tk-re-v1-fasiten |
| USER_REVIEW | 180 rader (TK 63 / RE 117) = 179 unike bilder | `tk_re_postcheck_user_review_20260905.csv`; ett bilde har to bokser |
| — derav TEMPORAL_CONTEXT_NEEDED | 64 | queue summary |
| CANDIDATE_NEGATIVE | 117 (TK 113 / RE 4) | candidate-negative-CSV |
| UNVERIFIED_NEGATIVE_CANDIDATE | 837 | freeze-gate |
| CONFIRMED_NEGATIVE | 0 | freeze-gate |
| EXCLUDE | 166 unike bilder | freeze-gate |
| Fryseport | FAIL, 0/1000 frø | `verify_candidate_v2.py` bekrefter |

Reverifiseringen (`reverify_20260905/integrity_report.json`): 121 rader, `overall_ok: true`. Samme tall som i handover.

## 4. Kandidat-v2 (`training_run/reviewed_candidate_v2_20260905/`)

Verifiert maskinelt med `training/verify_candidate_v2.py`, som ikke skriver filer.

- **16 av 17 sjekker består:** manifest, unike stems, label-antall, ingen stale v1-label, ingen ugyldige klasse-ID, ingen USER_REVIEW/EXCLUDE i manifestet, `confirmedNegatives = 0`, 3 TK / 48 RE, alle positive bokser består full-presisjonsgeometri, 51 positive, ingen SHA-256-duplikater, gruppelekkasje umulig strukturelt, fingerprint dokumentert, frø 42 feiler, sveip 0/1000.
- **1 FAIL: `no_missing_source_images`.** Alle 1005 manifestposter peker på `D:\`-stier fra den gamle maskinen. D: finnes ikke her, og F: (originalvideoene) er heller ikke tilkoblet. Basenavnene finnes lokalt for alle 1005 (955 unike, 50 med flere treff), men en sikker kobling til riktig original krever D:.

**Ikke bygget kandidat-v3.** Oppdraget sier å bygge v3 ved FAIL, men FAIL-årsaken er manglende tilgang til originalene og ikke datakvaliteten. En v3 ville få samme tilgangsproblem, og freeze-porten ville feile uansett. Jeg vil ikke lage en ny kandidat med 50 tvetydige bildekoblinger.

Merknad: freeze-porten teller 179 USER_REVIEW-bilder. Dokumentene sier 180, og det er boks-rader. Begge tallene er riktige, men de telles ulikt.

## 5. Personvern

- Den gamle leveransen (`sanitized_delivery_20260905`) var ikke trygg. Filen `PRIVACY_CHECK.md` der konkluderte selv med "IKKE BESTÅTT for fritekst". Den er merket `DO_NOT_SHARE.md`.
- Ny leveranse `sanitized_delivery_20261113/`: 1305 stier pseudonymisert. Fritekstfelt fjernet helt (`post_check_reason`, `user_note`, `evidence`, `note`, også inni manifestet). Kontroll: 0 lokale stier, 0 adressemønstre, 0 fritekstfelt. Det gjenstående `source_image_path`/`image_path` inneholder bare `SRC-N`.
- Null treff er ikke bevis. Det er gjort fordi fritekst er fjernet, ikke bare fordi regex ikke fant noe.
- Mappingen `.local` er ikke kopiert inn i leveransen.

## 6. Datarisiko: F:-disk

`Get-Volume`/`Get-PSDrive` viser bare C:. F: er ikke tilkoblet. Tidligere rapport sa "Full Repair Needed". Jeg har ikke reparert eller skrevet til den.

Konsekvenser: originalbilder for 1005 kandidatposter er utilgjengelige, de 64 temporal-sakene kan ikke kobles til video, og `match_videos.py` kan ikke kjøres mot originalene.

## 7. Tiltak som krever Casper

1. **Koble til D:/F:** og sjekk helsestatus på F: før noe skrives dit. Kjør deretter `verify_candidate_v2.py` på nytt. Hvis `no_missing_source_images` består, er resten av kandidat-v2 bestått.
2. **Avgjør 20 TK-kandidater** (`casper_review_package_20260906/priority_tk_batch.csv`). Claude-forslag ligger i `claude_forslag_tk_20260913.md`, og de er ikke fasit.
3. **Avgjør 30 kandidatnegative** (`candidate_negative_batch.csv`). Hele bildet må vurderes for både TK og RE.
4. **Avgjør om flere TK-inspeksjoner må samles inn.** Dagens kilder gir trolig ikke 20 uavhengige sikre TK-funn.
5. **Bekreft `YOLO_normaler_godkjent`** (837 bilder).
6. **Temporal-sakene (64):** kjør `match_videos.py`/`frame_align.py` først når F: er tilbake.
7. **`nuclear_cleanup.ps1`:** har hardkodet `D:\rorinspektor` og flytter filer til `_to_delete`. Ikke kjørt. Bør gjennomgås før bruk.
8. **Commit:** ingen commit er gjort. Endringene ligger i arbeidstreet. Si fra hvis du vil ha en commit, og hvilken melding.

## 8. Dokumentdrift

- Handover-dokumentene oppgir siste commit som `6bb15e04`. HEAD er `beac8056`.
- Dokumentene refererer til `D:\rorinspektor`. Prosjektet ligger i `C:\Users\Casperer\Rorinspektor`.
- `FASIT_REVIEW_PROGRESS.md` er allerede merket historisk. Den er ikke endret.

## 9. Antakelser

- Gruppenøkkel for zapit-bilder er inspeksjons-ID fra filnavnet (`#AM1234`). Andre kilder (rapport, app, normal, videonormal) har fortsatt ingen `_group`, og splitten er per bilde for dem. Det er en åpen lekkasjerisiko for de kildene.
- `build_zapit_examples` bruker `inspection_group` fra filnavnet. Dette er ikke verifisert mot kildeskjemaet.
- Eksisterende `vlm_*.jsonl`-filer (hvis de finnes) er bygget med den gamle per-bilde-splitten. De må bygges på nytt før bruk.

## 10. Oppfølging: gruppesplitt og OneDrive

**OneDrive:** `C:\Users\Casperer\OneDrive\Zapit_Videoer` er nå tilgjengelig (OneDrive kjører, filer kan leses). Mappen er 80 GB, og alle 9079 filer var offline. Jeg har bare lest enkeltfiler, ikke lastet ned alt.
- Dekning: 201 av 411 kandidat-grupper finnes der. Manifestets D:-stier er fortsatt ikke rettet.
- Temporal-sakene (64 rader, 47 grupper): 54 rader (40 grupper) har inspeksjonsmappe i OneDrive. 10 rader mangler.
- Mappenavnene inneholder adresser. Ingen av dem er skrevet til rapporter.

**Gruppesplitt (`prepare_dataset.py`):**
- Valgruppene velges én gang over alle kildene, slik at samme inspeksjon ikke havner både i trening og validering fra ulike kilder. Før var splitten per kilde.
- Inspeksjons-ID normaliseres (`#AM0022` og `AM0022` gir samme gruppe).
- Videonormal-eksempler grupperes på inspeksjons-ID fra videofilen.
- `_group` fjernes før JSONL-skriving (verifisert: ikke lekket).
- Ikke gruppert ennå, splittes fortsatt per bilde:
  - `bg_*.jpg` (normal): ingen inspeksjons-ID i filnavnet.
  - Rapport-funn: kilde-ID ikke verifisert lokalt (`findings_with_video.json` finnes ikke her).
  - App-datasett: formatet i `data/rorrapport_video/` samsvarer ikke med det `build_app_examples` leser. Kan ikke verifiseres lokalt.
  - Zapit-bilder uten `AM`-prefiks i filnavnet: 60 rader totalt, 4 av 33 i valideringssettet.
- Tester: `training/tests` 59 passed. `test_split.py` 11 OK, inkludert ny test for tverr-kilde-gruppering og normalisering av `#`.
- Ende-til-ende på zapit (cap 30, mappingkopi utenfor repoet der 7 manglende mapper er `include_in_training=false`): 190 train / 33 val. Overlapp på ekte inspeksjonsgrupper: 0.

**Åpent (krever deg eller data vi ikke har lokalt):**
- Bekreft at mapping-CSV-en bør få de sju manglende mappene (`Deformasjon`, `Forskjøvet_skjøt`, `Hindring`, `ME-Materialendring`, `Rust_Korrosjon`, `Tilfeldige bilder fra rapporter`, `Usikkerkategori`). Skriptet stopper uten dem.
- Kandidat-v2 bygges ikke på nytt. Manifestet peker fortsatt på D:-stier.
- Ingen trening er startet.
