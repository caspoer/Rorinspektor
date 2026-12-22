# Plan for resten av rørinspektørprosjektet (fra 17.12.2026)

*Oppdatert 18.12.2026:* konteksten og fase 2–6 følger Caspers beslutning 17.12.2026 om at første
modell bare er TK (`fp-tk-v1`). Det som tidligere sto om `fp-tk-re-v1`, gjelder nå TK+RE-modellen
som kommer etterpå (fase 6). Begrunnelse og beslutning 7–18 står i
`.codex_review/FASE3_MODELLTRENING_OG_EVALUERING_PLAN_20261217.md` («ML-planen», PR #22).
Endringene i låste filer står i `.codex_review/FORSLAG_TIL_CODEX_TK_FORSTE_MODELL_FP_TK_V1_20261217.md`
(«Codex-forslaget», PR #22).

## Kontekst

**Mål** (CLAUDE.md): appen rapporterer `FP = TK ∪ RE`. Taksonomien `fp-tk-re-v1` endres ikke.

**Første modell er bare TK.** Den trenes på et frosset datasett i taksonomien `fp-tk-v1` (utkast),
med TK som eneste treningsklasse og uten FP-aggregat. Codex legger inn `fp-tk-v1` sammen med endret
validering. Taksonomien har `trainingSupported: false` til Casper godkjenner. Krav:

- frysepolicy som i `fp-tk-re-v1`, for én klasse: minst 20 TK-bokser, minst 20 bekreftede
  TK-negative, TK og negative i hver splitt;
- minst 30 TK i test fra minst 10 ulike adressegrupper. Med 70/15/15 betyr det omtrent 200 TK
  totalt;
- splitt per pseudonymisert adressegruppe, så ingen rør deles mellom splittene;
- TK-negative: negative under `fp-tk-re-v1` gjelder også. Bilder med bare RE gjelder bare hvis
  de er registrert som vurdert for TK (`vurdert_for`), ellers `uavklart_for_TK`;
- RE-annotasjonene beholdes urørt og sporbare. RE-tallene (forekomster og antall ulike rør)
  rapporteres ved siden av TK;
- ingen trening før Casper har godkjent `fp-tk-v1`, splitten og kravene.

**Senere TK+RE-modell** (`fp-tk-re-v1`, fase 6). Kravene står i `server/dataset_taxonomies.json`:

- minst 20 bokser per klasse;
- klasseforhold høyst 3;
- minst 20 bekreftede negative;
- hver klasse og negative i hver splitt.

Etter det kommer modellregister og aktivering i appen.

**Hvorfor en plan nå.** Koden er i hovedsak klar. Det som stopper prosjektet er TK-data, operatørbeslutninger og et voksende antall åpne grener. Verifiserte fakta, med kilde:

| Område | Fakta | Kilde |
|---|---|---|
| Datastatus | TK 3 og RE 48 er treningsklare, med 0 bekreftede negative. Fryseporten feiler med 0 av 1000 seeds. | `.codex_review/STATUS_CLAUDE_20261113.md` |
| Datastatus for `fp-tk-v1` | 3 TK, 0 i test. 0 TK-negative. Feltet `vurdert_for` finnes ikke ennå, så ingen av de 48 RE-bildene er registrert som vurdert for TK. De er `uavklart_for_TK`. Selv om alt som venter blir godkjent, er det høyst 79 TK, mot omtrent 200 som trengs. | Codex-forslaget, avsnitt 2 |
| Operatørkø | Ingen operatørbeslutninger er registrert siden 06.09: 0 av 20 TK-forslag fra 13.09, 0 av 30 kandidatnegative og 0 av 180 i `USER_REVIEW`. Av de 20 TK-ene foreslo Claude 14 som TK og 6 som `EXCLUDE`. Selv om alle 14 godkjennes, blir TK 3 + 14 = 17, under kravet på 20. | PR #13-dokumentet |
| ML-009.2-kjøringen 17.12 | 8 TK og 4 RE venter (PENDING). 5 TK og 1 RE trenger manuell OCR. 18 av 33 rapporter har ingen video. Bare 24 av 768 videoer er koblet til en rapport. | `valideringsrapport.json` |
| Funn 5A, splitt i `yolo_trainer` | `yolo_trainer` splitter per videofil, ikke per inspeksjon. | `yolo_trainer/dataset.py:300` (`group = row["video_id"]`) og `yolo_trainer/video_ingest.py:37` (hasher den relative stien) |
| Funn 5B, negative i `yolo_trainer` | En tom label-fil regnes som bekreftet negativ. Det strider mot docstringen på linje 10 og mot CLAUDE.md. | `yolo_trainer/dataset.py:295-297` |
| Personvern: Wi-Fi-passord | `esp32_camera_controller/KABEL_LES_MEG.md` linje 61 inneholder et Wi-Fi-passord i klartekst. Det er ulikt eksempelverdien og ligger i git-historikken fra `beac805`. Om passordet er i bruk, er ikke kontrollert. | Filen |
| Personvern: adresser | 40 sporede datafiler inneholder adresser. | `.codex_review/PERSONVERN_ADRESSER_GJENSTAAR_20261217.md` |
| Grener: ML-009-stabelen | PR #12, #15 og #16 er stablet oppå hverandre. `kind-allen` ligger 15 commits foran main og 1 bak. PR #20 og #18 bygger på #16. | `git rev-list`, GitHub-API |
| Grener: utdatert base | Åtte PR-er har `claude/dazzling-faraday-NQNew` som base: #2, #3, #4, #5, #6, #13, #19 og #22. Den grenen ligger 29 commits bak main og 0 foran. | `git rev-list`, GitHub-API |
| Grener: PR #19 | PR #19 har `main` som head. | GitHub-API |

**Ønsket resultat.** Først en sporbar, lekkasjekontrollert datasettversjon v3 som består alle porter. Deretter én slutt-trening, som Casper godkjenner som egen beslutning. Til slutt en modell som er evaluert mot akseptansekrav fastsatt på forhånd.

## Antakelser (merket – ikke verifisert)

- **A1.** *Avklart 17.12.2026, ikke lenger en antakelse:* omfanget er den første modellen, som bare er TK (`fp-tk-v1`). TK+RE-modellen med FP (`fp-tk-re-v1`), RB/FS (`pipe-findings-v2-draft`) og ESP32 kommer etterpå. CLAUDE.md sier fortsatt at aktiv intern taksonomi er `fp-tk-re-v1`, og den endres ikke.
- **A2.** Casper er eneste operatør. Det er hans vurderingstid som begrenser tempoet, ikke kode.
- **A3.** Slutt-treningen går gjennom app/server-ruten: frosset manifest → `server/dataset_preparation.py`. Den ruten er låst og tilhører Codex. `yolo_trainer/` er en egen rute og brukes ikke til slutt-trening før 5A og 5B er rettet. For `fp-tk-v1` må Codex først ha lagt inn taksonomien og den endrede valideringen (Codex-forslaget, avsnitt 3.1).
- **A4.** Arbeidsdelingen i CLAUDE.md gjelder hele veien.

## Kritisk sti

Fase 0 → 2 → 3 → 4 → 5. Fase 1 går parallelt og må være ferdig før fase 3.

---

## Fase 0 – Avslutt ML-009.2-valideringen

Eier: Casper kjører, Claude analyserer.

1. **[Casper]** Kjør `kjor` på nytt til en **ny** `--ut`. Det er nødvendig fordi datoportens telling (`ocr_date_check`) bare finnes i køer bygd etter commit fd92eff. Kommandoene står i `.codex_review/ML009_2_LOKAL_VALIDERING_20261217.md`.
2. **[Casper]** Vurder manuelt:
   - `05` (24 rader før OCR);
   - `06` (alle OCR-godkjente rader, i forrige kjøring 12);
   - radene med manuell OCR (forrige kjøring: 6).
3. **[Casper]** Kjør `evaluer`.
4. **[Claude]** Analyser resultatet og rapporter i CLAUDE.md-formatet. Oppdater beskrivelsen av PR #16.
   - Si tydelig fra at 12 av 12 riktige bare gir Wilson-nedre grense 0,757. Kravet på 95 % er oppfylt for denne køen, men det er ikke statistisk dokumentert. Det krever minst 73 rader uten feil.

**Utgangsport.** Alle automatiske porter er bestått, og begge manuelle porter er vurdert. Det er minst 24 nye manuelt vurderte funn. Køen har ingen feil når den har 12 rader (`tillatte_feil`). Ingen kandidat er gjenbrukt. Originaldataene er uendret (6113 filer, samme hash).

**Gjenbruk:**
- `training/ml009_2_lokal_validering.py`: `evaluer_kjoring`, `_port_95`, `_datoport`, `samsvar_mellom_utvalg`;
- `training/ml009_stikkprove.py`: `tillatte_feil`.

---

## Fase 1 – Rydd fundamentet (parallelt med fase 0 og 2)

### 1a. `yolo_trainer` – rett 5B og 5A [Claude]

Filer: `yolo_trainer/dataset.py` og `yolo_trainer/tests/test_dataset.py`.

- **5B.** En tom label-fil skal ikke lenger regnes som negativ. Bildet telles som `tom_label_uavklart` og holdes utenfor. Bare stammer i `annotations/confirmed_negatives.txt` er negative. Det følger reglene i CLAUDE.md om umerkede og uklare bilder.
- **5A.** Splittgruppen skal være inspeksjonsgruppen, ikke videofilen.
  - Gruppen leses fra en mappingfil `video_id → inspeksjonsgruppe` som er påkrevd.
  - Grupper som deler video eller SHA-256, slås sammen transitivt med union-find. Logikken gjenbrukes fra `training/kildelekkasje.py`, på samme måte som PR #20 gjør i `server/`.
  - Mangler mappingen, avvises byggingen med 409. Unntaket er et eksplisitt eksperimentflagg, og da merkes resultatet «ikke for slutt-trening».
- **Tester:**
  - tom label gir ingen negativ;
  - to videoer fra samme inspeksjon havner i samme splitt;
  - manglende mapping gir 409;
  - en konflikt mellom mapping og SHA gir feil.

### 1b. Utvid kontrollen av kildelekkasje [Claude]

Fil: `training/kildelekkasje.py`.

- Legg til tre nye kilder:
  - serverens `split_manifest.csv`, i det formatet PR #20 skriver: original og kanonisk gruppe, `video_id`, `video_sha256`;
  - G-gruppene i videobatchene;
  - Zapit-køen.
- Gjenbruk union-find-logikken og regelen om at koder skrives med store bokstaver.
- Lekkasjeporten må dekke **alle** kildene som skal inn i v3, ellers feiler den. Kontrollen 17.12 dekket bare 3 kilder.

### 1c. Personvern og hemmeligheter [Claude + Casper]

- **[Claude]** Bytt passordet i `KABEL_LES_MEG.md` med en henvisning til `secrets.h` / `secrets.h.example`.
  - **[Casper]** Bytt passordet på enheten, siden det allerede ligger i historikken.
- **[Codex]** Bytt adresseplassholderen i `src/pages/Dataset.jsx:908`. Filen er låst; forslaget står i PERSONVERN-dokumentet.
- **[Casper beslutter, Claude utfører]** De 40 sporede filene med adresser:
  - ta dem ut av sporing med `git rm --cached` og legg dem i `.gitignore`;
  - de lokale filene beholdes.
  - Først må skriptene som peker på dem, få konfigurerbare stier. Listen står i PERSONVERN-dokumentet, punkt 3.
  - Historikkrensing er en egen beslutning og følger `HISTORIKKRENSKING_PLAN_20261116.md`.
  - Før en eventuell rensing må testadressene noteres lokalt, ellers kan testsplitten ikke gjenskapes.

### 1d. Konsolider PR-ene [Casper beslutter, Claude forbereder]

Rekkefølgen under er en anbefaling. Ingen merge skjer uten at Casper ber om det.

1. Når fase 0 er vurdert, gjennomgås stabelen #12 → #15 → #16 som én enhet og merges til main i den rekkefølgen. Deretter flyttes base for #20 og #18 til main.
2. #20 (Codex) merges etter Codex' egen fulle npm-regresjon. Den er ikke kjørt ennå, ifølge PR-teksten.
3. De sju andre PR-ene med utdatert base (#2, #3, #4, #5, #6, #13, #22) får main som ny base. Hver av dem blir enten merget eller lukket. #2 og #3 kontrolleres først mot det #17 allerede har gjort.
4. #19 har `main` som head. **[Claude]** kontrollerer at den ikke har innhold som mangler i main, og foreslår deretter at den lukkes.
5. Eksperimentene #8, #14 og #18 blir stående som utkast til det finnes data (fase 6).
6. Stabelen #10 → #11 og #21 vurderes for seg.

---

## Fase 2 – Operatørbeslutninger som finnes fra før (Casper; Claude lager pakkene)

Dette er det billigste datapåfyllet. Rekkefølgen følger hvor mye hver beslutning gir:

1. **De 20 TK-forslagene fra 13.09** i Casper-pakken. Claude foreslo 14 som TK, 5 av dem med ny boks, og 6 som `EXCLUDE`. Dette er forslag, ikke fasit.
2. **Radene fra ML-009.2:** 8 TK og 4 RE som venter (PENDING), pluss 5 TK og 1 RE med manuell OCR.
3. **Kandidatnegative:**
   - Minstekravet er 20 bekreftede. Målet er minst 30, fra minst 15 inspeksjonsgrupper, så både val og test får negative.
   - Kandidatene hentes fra `CANDIDATE_NEGATIVE` (117).
   - Uklare bilder settes til `EXCLUDE`, aldri til negativ.
   - For `fp-tk-v1` teller en negativ bare når `negative_scope` dekker `fp-tk-v1`. Negative under `fp-tk-re-v1` dekker også `fp-tk-v1` (Codex-forslaget, avsnitt 3.3).
   - Et bilde med bare RE blir TK-negativ bare hvis det er registrert som vurdert for TK. Ellers er det `uavklart_for_TK`. Vurderingen må gjelde hele bildet.
   - Eksisterende negative uten scope (`negative_confirmed` og `NEGATIVE`) telles først. Ingen migrering.
4. **USER_REVIEW** (180 rader, TK 63 og RE 117). TK-radene tas først. 64 av de 180 radene trenger tidskontekst (`TEMPORAL_CONTEXT_NEEDED`), og de vises med nabobilder.

**[Claude]** For hver pakke lages kontaktark og en CSV med beslutningsfelt. Etter hver pakke:
- tell TK, RE, negative, EXCLUDE og uavklarte, og i tillegg `uavklart_for_TK`, TK-negative og adressegrupper med TK;
- rapporter avstanden til kravene for `fp-tk-v1` (se Kontekst);
- kjør fryseporten tørt med `training/simulate_freeze_gate.py --taxonomy fp-tk-v1` når Codex har lagt inn taksonomien. Verktøyet kjenner ikke `fp-tk-v1` i dag, og det sjekker ikke kravet om 30 TK og 10 adressegrupper i test.

**Utgangsport.** Alle pakkene er vurdert. Telleren viser nøyaktig hvor mange TK og TK-negative som mangler for kravene i `fp-tk-v1`.

---

## Fase 3 – Nye TK-data (kun hvis TK fortsatt er under kravet)

**Mål** (`fp-tk-v1`). Minst 30 TK i test fra minst 10 ulike adressegrupper. Med 70/15/15 betyr det omtrent 200 TK totalt. Bare omtrent 15 % av adressegruppene havner i test, så TK må komme fra langt flere enn 10 adressegrupper totalt. Minimum i frysepolicyen (20 TK-bokser) er ikke nok.

Hvert nytt TK-bilde må ha en adressegruppe for å kunne brukes. Bilder uten kjent adresse slås først opp i den lokale koblingstabellen (`video_mapping.local.csv`) på Caspers PC. Uten treff holdes de utenfor `fp-tk-v1` og telles som `uten_adressegruppe` (avgjort av Casper 22.12.2026; Codex-forslaget, avsnitt 3.5).

**Hvorfor få grupper er en risiko.** Tabellen er fra PR #13 og gjaldt det tidligere målet (minst 20 TK). Den viser sannsynligheten for at TK havner i både val og test med 70/15/15-splitt:

| Grupper | Sannsynlighet |
|---:|---:|
| 15 | 0,83 |
| 20 | 0,92 |
| 25 | 0,97 |

Tallene er fra PR #13. Seed endres ikke for å få porten til å passere.

Opptrappingsrekkefølgen er fra billigst til dyrest. Neste trinn tas bare hvis kravet ikke er nådd.

1. **[Claude]** Øk dekningen fra rapport til video.
   - Bruk `training/rapporter_uten_video.py` på de 18 rapportene uten video.
   - Treffene på nivåene `translitterert`, `inspeksjonskode` og `gate_og_nummer` er forslag til ny kobling. Casper bekrefter hver av dem.
   - `finn_for_adresse` i `match_videos.py` (normaliseringen der fjerner æ og ø) endres bare hvis diagnosen viser systematiske tap, og da med regresjonstester.
2. **[Claude]** Kjør ML-009-køen på nytt med de nye koblingene: `build_report_tk_candidates.py` med OCR- og datoport. Ingenting godkjennes automatisk.
3. **[Claude]** Lag kandidatforslag fra de omtrent 744 videoene uten rapportkobling.
   - Bare uttrekk av bilder og kontaktark. Merkingen er manuell, og bokser tegnes etter reglene for TK-bokser.
   - Ingen umerkede bilder går inn som negative.
4. **[Casper]** Nye inspeksjoner eller opptak er siste utvei. Det er en egen beslutning.

**Utgangsport.** Med den låste seeden er kravene i `fp-tk-v1` oppfylt: minst 30 TK i test fra minst 10 adressegrupper, minst 20 TK-negative, og TK og negative i hver splitt. RE/TK-forholdet gjelder ikke for `fp-tk-v1`. RE-tallene rapporteres ved siden av.

---

## Fase 4 – Kandidat v3 og frysing (Claude bygger, Codex fryser i appen)

1. **[Casper]** Lås seed for splitten **før** v3 bygges, og dokumenter den. Hvis fryseporten feiler, er løsningen mer data, ikke ny seed.
2. **[Claude]** Bygg v3 for `fp-tk-v1` i en ny mappe. Originaldata og v2 skal ikke endres. Byggingen skal:
   - splitte per pseudonymisert adressegruppe (`ADR-…`, HMAC med en lokal nøkkel som aldri ligger i git). Grupper som deler video eller inspeksjon, slås sammen (Codex-forslaget, avsnitt 3.5);
   - skrive `negative_scope` og `vurdert_for` per bilde (Codex-forslaget, avsnitt 3.3);
   - beholde RE-annotasjonene urørt og sporbare;
   - holde de 15 ugyldiggjorte kandidatene ute;
   - ikke ha D:-stier (det var årsaken til at v2 feilet);
   - ta med beslutningene om nær-duplikater.
3. **Porter som alle må bestå:**
   - fryseporten for `fp-tk-v1`;
   - testkravet: minst 30 TK i test fra minst 10 adressegrupper. Kravet håndheves i Claudes verktøy, ikke i `freezePolicy` (Codex-forslaget, avsnitt 3.6);
   - kildelekkasje over **alle** kilder (fase 1b), og ingen adressegruppe i mer enn én splitt;
   - duplikater, både eksakte og nær-duplikater, på tvers av grupper;
   - komponenter for video-ID og SHA-256 (PR #20);
   - 100 % sporbarhet fra hver boks til kilde og beslutning;
   - ingen adresser eller nøkler i manifestet, `split_manifest.csv` eller feilmeldinger.
4. **[Codex]** Importer manifestet og frys i appen. Bare godkjente rader går inn, og ugyldiggjorte rader blokkeres. Dette er PR #20-flyten med `scripts/invalidate_ml009_candidates.mjs`, og kjøres først uten `--commit`. Det krever at `fp-tk-v1` er lagt inn i appen.

**Utgangsport.** Alle porter er grønne på samme commit. Casper godkjenner v3, `fp-tk-v1`, splitten og kravene skriftlig. Først da settes `trainingSupported` til `true` i `fp-tk-v1`.

---

## Fase 5 – Første slutt-trening og aktivering (egen beslutning fra Casper)

1. **[Casper]** Skriv ned akseptansekravene **før** treningen: recall og presisjon for TK på test, og maksimalt antall bommer. `fp-tk-v1` har ikke FP-aggregat, så det settes ingen FP-krav. Allerede vedtatt i ML-planen: grunnlinjen er modellen som er aktiv i appen nå, evaluert på nytt på samme frosne testsett (beslutning 2), og recall per klasse kan falle høyst 0,05 (beslutning 3). Claude leverer et forslag til resten. Ingen tall finnes på.
2. **[Codex]** Tren via server-ruten på frosset v3 (`fp-tk-v1`), med låst seed og loggført konfigurasjon.
3. **[Claude]** Evaluer:
   - TK: presisjon, recall, F1 og bommer, med RE-tallene (forekomster og antall ulike rør) rapportert ved siden av. Ingen FP-tall;
   - sammenligningen med grunnlinjen gjøres med `training/sammenlign_modeller.py` (PR #22) når TK-støtten er lagt inn (ML-planen, avsnitt 5, punkt 5);
   - en visuell gjennomgang av bommene (allerede et krav i README);
   - OOD-sjekk med verktøyet fra ML-007 (PR #14) som separat rapport;
   - terskelen fastsettes på val og brukes uendret på test.
4. **[Casper]** Aktiver modellen i modellregisteret bare hvis kravene i punkt 1 er oppfylt. I appen vises TK fra `fp-tk-v1` aldri som FP (Codex-forslaget, avsnitt 3.2).

---

## Fase 6 – Senere (etter første modell)

- **TK+RE-modellen med FP** (`fp-tk-re-v1`). RE-annotasjonene ligger urørt og sporbare. Kravene i `fp-tk-re-v1` gjelder (Kontekst), og ML-planens beslutning 1 og 1b: minst 25 positive per klasse i test fra minst 10 inspeksjoner.
- **VLM (Qwen)** beholdes som eksperiment til den er målt på testsettet etter reglene i ML-planen (beslutning 17).
- **`pipe-findings-v2`** (RB og FS). Rapportene har bare 2 RB og 21 FS, så RB trenger egen datainnsamling før taksonomien kan aktiveres.
- **ML-010** (PR #18): live OCR og segmentutfylling.
- **ML-002, ML-004 og ML-007** som eksperimenter mot frosset v3.
- **ESP32-S3-kameraet** (PR #5, WIP): fortsetter på egen gren. Pinner og strømbudsjett verifiseres mot datablad og kortdokumentasjon før noe flashes.

---

## Beslutninger for Casper (med anbefaling)

| # | Beslutning | Anbefaling |
|---|---|---|
| 1 | Ny `kjor` eller eksisterende mappe | Ny `kjor` til ny `--ut`. Datoportens telling finnes bare i nye køer. |
| 2 | 3 videoer med innhold fra flere inspeksjoner | Slå sammen gruppene transitivt (union). Det tryggeste mot lekkasje, og ingen data går tapt. |
| 3 | 4 nær-duplikater | Behold det skarpeste bildet i hvert par og sett resten til `EXCLUDE`. Ligger paret i to grupper, slås gruppene sammen. |
| 4 | Seed for splitten | Lås og dokumenter den før v3. Seed endres aldri for å få en port til å passere. |
| 5 | Lekkasjekilder | Ta med alle: serverens `split_manifest`, G-batchene og Zapit-køen. |
| 6 | `yolo_trainer` | Rett 5B nå. Krev mapping for 5A. Ruten er bare for eksperimenter til begge er rettet. |
| 7 | Wi-Fi-passordet | Fjern det fra dokumentasjonen og bytt det på enheten. |
| 8 | 40 sporede filer med adresser | Ta dem ut av sporing og behold dem lokalt. Historikkrensing er en egen beslutning. |
| 9 | Rekkefølge for PR-ene | Som i fase 1d. Stabelen #12/#15/#16 tas først etter fase 0. |
| 10 | Kilde til nye TK | Følg opptrappingen i fase 3. Nye opptak er siste utvei. |
| 11 | Akseptansekrav for modellen | Fastsettes før trening (fase 5). |

Beslutningene fra 17.12.2026 om første modell (bare TK) står i ML-planen, beslutning 7–18. De går foran denne planen der de to er uenige.

---

## Verifisering

**Hver commit fra Claude:**
- `python -m pytest training/tests scripts -q`. Grunnlinjen ved 041356e er 222 bestått og 2 hoppet over.
- `python -m pytest server -q`. Grunnlinjen er 29 bestått.
- `python -m pytest yolo_trainer -q` i fase 1a.
- Ruff (E, F og W, linjelengde 120) på nye og endrede filer.
- Personvernsøk i diffen (adresser, AM-koder, brukerstier, VideoID-er) før push.

**Utgangsportene per fase** er listet i hver fase. Hver av dem kontrolleres med maskinlesbar rapport (JSON) og en kort markdown under `.codex_review/`.

**Ende-til-ende før fase 5:**
1. Bygg v3 fra originaldataene på Windows.
2. Kontroller at hashene til originaldataene er uendret.
3. Kjør alle portene.
4. Importer i appen. Codex kjører npm-testene og en ende-til-ende-kjøring med frysing.
5. Sammenlign telling og grupper i appens manifest med v3-rapporten. Avviket skal være 0.

**Ikke verifisert her** (krever Caspers PC): ekte kjøringer, GPU-trening, fysisk ESP32 og om passordet i dokumentasjonen er i bruk.
