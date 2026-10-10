# Vurderingspakke til Casper — 2026-09-06

Fra: Claude, på oppdrag fra `NESTE_STEG_CLAUDE4_20260906.md`. Kun kategorier
og antall her — ingen rå stier eller sitert begrunnelsestekst (de ligger i
CSV-ene i denne mappen, som er lokale arbeidsfiler, ikke ment for deling).
Ingen ny visuell gjennomgang av tidligere vurderte stillbilder er gjort;
alt under bygger på eksisterende, allerede registrerte data.

## 1. Kontrollerte utgangstall (mot `.codex_review/`-underlaget)

| Størrelse | Verdi | Kilde |
|---|---:|---|
| Treningsklare bokser | 3 TK / 48 RE | `reviewed_candidate_v2_20260905/freeze_gate_result.json` |
| USER_REVIEW (boks-nivå) | 180 (TK 63 / RE 117) | `tk_re_postcheck_queue_summary_20260905.json` |
| — derav TEMPORAL_CONTEXT_NEEDED | 64 | samme |
| — derav VERIFY_DISAGREEMENT | 28 | samme |
| CANDIDATE_NEGATIVE (bilde-nivå) | 117 (TK 113 / RE 4) | samme |
| UNVERIFIED_NEGATIVE_CANDIDATE | 837 | `freeze_gate_result.json` |
| CONFIRMED_NEGATIVE | 0 | samme |
| Fryseport, frø 42 + sveip 0:1000 | IKKE BESTÅTT, 0/1000 | samme |

Alle tall stemmer eksakt med forventningen i oppdraget. Ingen avvik funnet.
**Merk:** de 70 USER_REVIEW-radene fra selve reverifiseringsrunden
(`reverify_20260905/integrity_report.json`) er en ANNEN populasjon enn de
180 her — de 70 er før kryssjekk/geometri/scope, de 180 er etter.

## 2. Videokobling for de 64 TEMPORAL_CONTEXT_NEEDED-radene

| Status | Antall rader |
|---|---:|
| KANDIDAT (videofil finnes for inspeksjonsgruppen) | 51 |
| MANGLENDE (ingen videofil funnet) | 13 |
| VERIFISERT (eksakt ramme/tidsstempel bekreftet) | **0** |

**Ingen rader er VERIFISERT.** Dette prosjektet har verktøy for eksakt
ramme-matching (`training/match_videos.py` + `frame_align.py`), men de er
ikke kjørt mot noen av disse 64 radene i dette miljøet — det finnes ingen
lagret kobling å lese. Å anta en video/et tidspunkt ut fra likt filnavn er
eksplisitt ikke gjort. **Ingen klipp er laget** — posisjon kan ikke
dokumenteres for noen av de 64 uten at matchingsverktøyet faktisk kjøres.

**Driftsmerknad (viktig, uavhengig av dette oppdraget):** F:-disken (der
originalvideoene ligger) rapporterte
`HealthStatus: Warning / OperationalStatus: Full Repair Needed` ved
kontroll via PowerShell, mens en enkel filbla ing fortsatt fungerte. Dette
er ikke reparert eller rørt av meg — kun lest fra. Anbefaler at Casper
sikkerhetskopierer/sjekker disken snarest, uavhengig av TK/RE-arbeidet.

## 3. Prioritert førsterunde (arbeidsforslag, ikke fasit)

- **20 av 63** tilgjengelige TK USER_REVIEW-rader, én per inspeksjonsgruppe
  (20 unike grupper) for maksimal variasjon. Rangert med et enkelt
  nøkkelords-heuristikk på ALLEREDE registrert begrunnelsestekst (ikke ny
  bildevurdering) — se `priority_tk_batch.csv`.
- **30 av 117** tilgjengelige kandidatnegative bilder, spredt over 30 unike
  inspeksjonsgrupper — se `candidate_negative_batch.csv`. Hvert bilde skal
  vurderes for HELE bildet og BEGGE klasser (TK og RE), ikke bare den
  tidligere kandidatboksen.
- De 9 uavklarte RB/FS-reklassifiseringsforslagene fra forrige runde er
  IKKE inkludert her — de ligger utenfor aktiv TK/RE-fasit og bør vurderes
  separat under `pipe-findings-v2-draft`.
- `ZAP-0099#M1` er fortsatt uten kildebilde. Ikke inkludert i noen batch her
  (kan ikke vurderes uten bilde), og fortsatt IKKE tolket som negativ.

## 4. Hvor mye mer data trengs (nedre grense, ikke garanti)

Med uendret RE-antall (48):

| Krav (fp-tk-re-v1) | Nå | Minimum for å dekke KUN antallskravet |
|---|---:|---:|
| ≥ 20 bokser per klasse (TK) | 3 | **+17 nye, bekreftede TK-bokser** |
| ≤ 3:1 klasseforhold | 16:1 | Dekkes automatisk ved TK ≥ 16 (så TK=20 er trygt) |
| ≥ 20 bekreftede normalbilder | 0 | **+20 eksplisitt bekreftede normalbilder** |

Dette er en **nedre grense på rene antall**, ikke et løfte om bestått port.
Fryseporten krever i tillegg at hver klasse og hvert normalbilde er
representert i train/val/test-splitten (deterministisk på
inspeksjonsgruppe), at det ikke finnes duplikater, og at hver gruppe havner
i nøyaktig én split. Med bare 3-4 uavhengige TK-grupper i dag er det høyst
usikkert om +17 bokser fra få grupper vil spre seg riktig over splitten —
det kan kreve FLERE uavhengige inspeksjoner enn 17 bokser skulle tilsi hvis
de klumper seg i få grupper. Ingen frøsøk er gjort eller anbefalt for å
skjule dette — svakheten er i grunnlaget, ikke i frøvalget.

## 5. Hva Casper konkret må avgjøre eller skaffe

1. **Vurdere de 20 prioriterte TK-kandidatene** (`priority_tk_batch.csv`) —
   er de en ekte, avgrenset stikkledning?
2. **Vurdere de 30 kandidatnegative bildene** (`candidate_negative_batch.csv`)
   — er de faktisk fri for både TK og RE?
3. **Avgjøre om flere TK-inspeksjoner må samles inn** — dagens kilder gir
   trolig ikke 20 uavhengige, sikre TK-funn alene (se punkt 4).
4. **Bekrefte `YOLO_normaler_godkjent`** (837 bilder, uendret spørsmål fra
   forrige runde — se `YOLO_NORMALER_GODKJENT_PROVENANCE_20260905.md`).
5. **Beslutte om/når `match_videos.py`/`frame_align.py` skal kjøres** mot de
   64 TEMPORAL_CONTEXT_NEEDED-radene for å faktisk avklare dem — krever
   trolig at rapport-PDF-ene for disse jobbene finnes tilgjengelig.
6. **Sjekke F:-disken** (helsestatus "Full Repair Needed").
7. **De 9 RB/FS-reklassifiseringsforslagene** fra forrige runde — vurderes
   separat, ikke del av denne pakken.

## Filer i denne mappen

- `OVERSIKT.md` — dette dokumentet (delbart, ingen sensitive data).
- `video_link_status.csv` — **lokal**, inneholder lokale filnavn/stier.
- `priority_tk_batch.csv` — **lokal**, inneholder lokale bildestier og
  begrunnelsestekst.
- `candidate_negative_batch.csv` — **lokal**, inneholder lokale bildestier.

De tre CSV-ene skal IKKE committes eller deles eksternt i denne formen.
