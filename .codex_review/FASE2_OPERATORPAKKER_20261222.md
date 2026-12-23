# Fase 2: pakker for operatørbeslutninger (22.12.2026)

Fra Claude. Starter fase 2 i `PLAN_RESTEN_AV_PROSJEKTET_20261217.md`. Verktøyet er
`training/fase2_operatorpakker.py`, med testene i `training/tests/test_fase2_operatorpakker.py`.

Ingen beslutninger er tatt. Verktøyet fyller aldri ut et beslutningsfelt. Ingen originaldata er
endret, og ingen trening er startet.

## Hva verktøyet gjør

`bygg` lager pakkene i en ny lokal mappe. Mappen ligger utenfor git eller slutter på `.local`, fordi
bilder, filnavn og stier inneholder kundedata. Verktøyet nekter å skrive til en sti i repoet som git
ikke ignorerer. Bygget er atomisk: en feil underveis etterlater ingen mappe.

| Pakke | Innhold | Rader | Kilde i git |
|---|---|---:|---|
| A | De 20 TK-forslagene fra 13.09. Claudes forslag vises, men er ikke fasit. 5 har foreslått ny boks | 20 | `casper_review_package_20260906/vurdering_claude_tk_20260913.csv` |
| B | Radene fra ML-009.2. **Lages ikke her.** De vurderes i kjøringens egne CSV-er (05 og 06) i fase 0 | – | `ML009_2_LOKAL_VALIDERING_20261217.md` |
| C | Kandidatnegative. Runde 1 er de 30 fra Casper-pakken (30 grupper). Runde 2 er de 87 andre, ordnet med én gruppe om gangen | 117 (72 grupper) | `tk_re_postcheck_candidate_negative_20260905.csv` |
| D | Resten av USER_REVIEW: 43 TK i prioritert rekkefølge, så 117 RE ordnet etter gruppe | 160 | `tk_re_postcheck_user_review_20260905.csv` |

A og D dekker til sammen alle 180 USER_REVIEW-radene: 63 TK og 117 RE i 179 bilder. Ingen rad står i to
pakker. Ingen bilde står både i USER_REVIEW og blant kandidatnegative. Verktøyet stopper hvis det skjer.
Av radene som trenger tidskontekst (`TEMPORAL_CONTEXT_NEEDED`) ligger 2 i A og 62 i D, til sammen 64.

Hver rad får et kontaktark:

- **A og D:** hele bildet med boksen som vurderes (rød), Claudes forslag (grønn, bare A) og andre bokser
  i samme bilde (gul). Ved siden av står et utsnitt uten påtegning. Under vises opptil fire andre bilder
  fra samme inspeksjonsgruppe, hentet fra `neighbor_paths` i boks-CSV-ene. For Zapit-bilder brukes
  `__midt`, `__midt_minus30s` og `__midt_pluss30s` fra samme video. Bildene fra samme gruppe er ikke
  nødvendigvis nabobilder i tid.
- **C:** hele bildet og en kontrastforsterket kopi. Den gamle kandidatboksen vises ikke, fordi hele
  bildet skal vurderes.

`pakke_manifest.json` lagrer SHA-256 for hver kildefil og hvert bilde. Den lagrer også git-commit og
identiteten til hver rad.

`tell` validerer svarene og avviser hele tellingen ved én ugyldig rad. Ellers teller den per bilde og
skriver `telling.md` og `telling.json` i pakkemappen. Tellingen dekker:

- TK, RE, RB og FS;
- negative per scope;
- EXCLUDE, UNRESOLVED og bilder som ikke er vurdert;
- bokser som venter på tegning;
- RE-bilder som er `uavklart_for_TK`;
- tørr fryseport for `fp-tk-re-v1` og tellinger for `fp-tk-v1`.

## Regler `tell` håndhever

| Regel | Kilde |
|---|---|
| NO_FINDING på en boks gjør aldri bildet negativt alene | CLAUDE.md, `build_reviewed_candidate_v2.py` |
| EXCLUDE på én rad tar ut hele bildet, også om de andre radene for bildet ikke er fylt ut | CLAUDE.md (uklart bilde er EXCLUDE) |
| Et negativt bilde krever at hele bildet er kontrollert for TK. Med kontroll også for RE gjelder det `fp-tk-re-v1`. Uten RE-kontroll gjelder det bare `fp-tk-v1` | Beslutning 9 i ML-planen (PR #22) |
| Et RE-bilde teller som TK-negativ i `fp-tk-v1` bare når det er registrert som kontrollert for TK. Ellers er det `uavklart_for_TK` | Beslutning 9 |
| Uklart bilde er EXCLUDE, aldri negativt | CLAUDE.md |
| En klasse uten boks (`TEGNES`) telles som ventende, ikke som treningsklar | `REVIEW_QUEUE_MANIFEST_SCHEMA_V1.md` (`suggestedDecision`) |
| Bokser må bestå den tekniske boksporten (innenfor bildet, side ≤ 0,9, areal ≤ 0,45). KEEP på en for stor originalboks avvises | `simulate_freeze_gate.box_passes_gate` |
| Originalboksen hentes med kildefilens egen presisjon. Boks-CSV-ene har bare 6 desimaler, og 7 bokser i pakke D (4 TK, 3 RE) ligger så nær bildekanten at de feiler porten etter avrundingen. Finnes ikke kildefilen, merkes raden `6_desimaler`, og en KEEP som feiler, får en forklaring | `full_precision_bbox.py`, som i v2 |
| `opprinnelig_boks` og `forslag_boks` kan ikke endres i CSV-en | Sporbarhet |
| Hver beslutning har `vurdert_av` og `dato` | Sporbarhet |
| Rader kan ikke legges til, slettes, sorteres om eller få endret identitet | Sporbarhet |
| CSV med semikolon (Excel med norsk oppsett) leses | – |

## Tørr fryseport

`fp-tk-re-v1` gjenskaper grunnlinjen fra `reviewed_candidate_v2_freeze_gate_result_20260905.json`
nøyaktig: TK 3, RE 48 og 0 negative, med splittene 3/36, 0/10 og 0/2. Deretter legges godkjente bilder
til etter serverens splittregel med seed 42. Policyen leses fra `server/dataset_taxonomies.json`.

- Seed 42 er grunnlinjens seed, ikke en låst seed. Seed låses før v3 (beslutning 4 i planen).
- Projeksjonen er en nedre grense. Bokser i de samme bildene som ikke står i pakkene, er ikke med.
  Den erstatter ikke fryseporten på v3.
- `fp-tk-v1` finnes ikke i `dataset_taxonomies.json`. Kravene (30 TK i test fra 10 adressegrupper,
  20 TK-negative og omtrent 200 TK totalt) er hentet fra beslutning 10 i ML-planen og fra PR #25.
  Testkravet kan ikke kontrolleres her, fordi adressegruppene bare finnes på Caspers PC.

## Kjør på Caspers PC

Bildene finnes på stiene som står i kilde-CSV-ene (`D:\…`). Hvis de er flyttet, legg til
`--bilderot <mappe>` én gang per mappe. Da søkes bildene på filnavn.

```powershell
python training/fase2_operatorpakker.py bygg --ut .codex_review\fase2_operatorpakker_20261222.local
```

Rekkefølge: A, så C runde 1, så D (TK først), så C runde 2. `LES_MEG.md` i pakkemappen forklarer alle
feltene. Etter hver pakke:

```powershell
python training/fase2_operatorpakker.py tell --pakker .codex_review\fase2_operatorpakker_20261222.local
```

Krever `opencv-python-headless` og `numpy`, som allerede står i `training/requirements.txt`.

## Tester

- `python -m pytest training/tests/test_fase2_operatorpakker.py -q`: 32 bestått.
- `python -m pytest training/tests scripts -q`: 254 bestått og 2 hoppet over (grunnlinjen var 222).
- `python -m pytest server -q`: 29 bestått.
- Ruff (E, F og W, linjelengde 120) er ren på de nye filene.
- **Mutasjonskontroll:** åtte bevisste feil ble satt inn én om gangen. Hver ble fanget av minst én test,
  og alle ble rullet tilbake. Feilene:
  1. NO_FINDING blir negativ;
  2. `vurdert_av` er ikke påkrevd;
  3. scope blir alltid `fp-tk-re-v1`;
  4. identiteten blir ikke kontrollert;
  5. projeksjonen bruker feil seed;
  6. NEGATIVE godtas uten TK-kontroll;
  7. annen TK = JA blir ignorert;
  8. et negativt bilde godtas med bokser.

  Etter Codex-gjennomgangen av PR #30 kom fire til, også fanget av hver sin test: EXCLUDE på én rad tar ikke
  ut hele bildet, kildens presisjon blir ignorert, avvik mot kildefilen blir ikke oppdaget, og en endret
  `opprinnelig_boks` blir ikke stoppet.
- **Prøvekjøring i Linux-containeren** med de sporede bildene i `data/cleaned_pool_v2_20260820/images`.
  Bare de finnes her: 0 av 20 i A, 3 av 117 i C og 80 av 160 i D. To kontaktark er kontrollert visuelt.
  Prøvemappen er slettet etterpå.

## Ikke kontrollert

- At kildefilene for originalboksene finnes på Caspers PC (`D:\Ny mappe` og `D:\YOLO_reannotation_broad_boxes_v1`,
  som i `full_precision_bbox.py`). Her finnes de ikke, så alle 180 radene ble merket `6_desimaler` i prøvekjøringen.
  Byggingen skriver ut hvor mange rader som fikk kildens presisjon.
- Kjøring på Windows med de ekte stiene. Bildene leses med `np.fromfile` og `cv2.imdecode`, så æ, ø og å
  i stier skal fungere, men det er ikke prøvd på Windows.
- Kontaktark for A og for de fleste bildene i C. Bildene finnes ikke i containeren.
- Vurderingsappen (`training/review_app.py` på main). Ifølge `REVIEW_APP.md` bekreftet operatøren 20 nye
  TK 25.11.2026. Beslutningene ligger i `.codex_review/video_review_app_state.local` på Caspers PC og
  er ikke synlige her. Om noen av bildene i pakkene allerede er avgjort der, er ikke kontrollert.

## Beslutninger for Casper

| # | Beslutning | Anbefaling |
|---|---|---|
| 1 | Er noen av bildene allerede vurdert i vurderingsappen etter 24.11? | Eksporter CSV fra appen («Last ned beslutninger») før du starter. Da kan overlappet kontrolleres lokalt, så ingen bilder vurderes to ganger med ulik beslutning |
| 2 | Hvor skal boksene tegnes for `TEGNES`? | I appens vurderingskø (Codex) via `REVIEW_QUEUE_MANIFEST_SCHEMA_V1`, som `PENDING` med `suggestedDecision`. Det å lage manifestet er neste steg for Claude |
| 3 | Skal RE-bildene i D også kontrolleres for TK (`annen_tk_i_bildet`)? | Ja. Det koster lite per bilde, og hvert RE-bilde uten TK blir en TK-negativ for `fp-tk-v1` (beslutning 9) |
