# Plan for resten av rørinspektørprosjektet (fra 17.12.2026)

## Kontekst

**Mål** (CLAUDE.md): appen rapporterer `FP = TK ∪ RE`. Den første modellen skal trenes på et frosset
datasett som består fryseporten i `fp-tk-re-v1`. Kravene står i `server/dataset_taxonomies.json`:

- minst 20 bokser per klasse;
- klasseforhold høyst 3;
- minst 20 bekreftede negative;
- hver klasse og negative i hver splitt.

Etter det kommer modellregister og aktivering i appen.

**Hvorfor en plan nå.** Koden er i hovedsak klar. Det som stopper prosjektet er TK-data, operatørbeslutninger og et voksende antall åpne grener. Verifiserte fakta, med kilde:

| Område | Fakta | Kilde |
|---|---|---|
| Datastatus | TK 3 og RE 48 er treningsklare, med 0 bekreftede negative. Fryseporten feiler med 0 av 1000 seeds. | `.codex_review/STATUS_CLAUDE_20261113.md` |
| Operatørkø | Ingen operatørbeslutninger er registrert siden 06.09: 0 av 20 TK-forslag fra 13.09, 0 av 30 kandidatnegative og 0 av 180 i `USER_REVIEW`. Av de 20 TK-ene foreslo Claude 14 som TK og 6 som `EXCLUDE`. Selv om alle 14 godkjennes, blir TK 3 + 14 = 17, under kravet på 20. | PR #13-dokumentet |
| ML-009.2-kjøringen 17.12 | 8 TK og 4 RE venter (PENDING). 5 TK og 1 RE trenger manuell OCR. 18 av 33 rapporter har ingen video. Bare 24 av 768 videoer er koblet til en rapport. | `valideringsrapport.json` |
| Funn 5A, splitt i `yolo_trainer` | `yolo_trainer` splitter per videofil, ikke per inspeksjon. | `yolo_trainer/dataset.py:300` (`group = row["video_id"]`) og `yolo_trainer/video_ingest.py:37` (hasher den relative stien) |
| Funn 5B, negative i `yolo_trainer` | En tom label-fil regnes som bekreftet negativ. Det er en dokumentert konvensjon i `yolo_trainer` (docstring, prosjekt-README og `README.md`), *ikke* en avvikende kode. Den gir likevel risiko for automatisk negative og strider mot prinsippet i CLAUDE.md og mot offline-simulatoren, som krever et eget flagg (`simulate_freeze_gate.py --empty-label-as-negative`). *Rettet 17.12: utkastet sa feilaktig at koden strider mot docstringen.* | `yolo_trainer/dataset.py:295-297` |
| Personvern: Wi-Fi-passord | `esp32_camera_controller/KABEL_LES_MEG.md` linje 61 inneholder et Wi-Fi-passord i klartekst. Det er ulikt eksempelverdien og ligger i git-historikken fra `beac805`. Om passordet er i bruk, er ikke kontrollert. | Filen |
| Personvern: adresser | 40 sporede datafiler inneholder adresser. | `.codex_review/PERSONVERN_ADRESSER_GJENSTAAR_20261217.md` |
| Grener: ML-009-stabelen | PR #12, #15 og #16 er stablet oppå hverandre. `kind-allen` ligger 15 commits foran main og 1 bak. PR #20 og #18 bygger på #16. | `git rev-list`, GitHub-API |
| Grener: utdatert base | Åtte PR-er har `claude/dazzling-faraday-NQNew` som base: #2, #3, #4, #5, #6, #13, #19 og #22. Den grenen ligger 29 commits bak main og 0 foran. | `git rev-list`, GitHub-API |
| Grener: PR #19 | PR #19 har `main` som head. | GitHub-API |

**Ønsket resultat.** Først en sporbar, lekkasjekontrollert datasettversjon v3 som består alle porter. Deretter én slutt-trening, som Casper godkjenner som egen beslutning. Til slutt en modell som er evaluert mot akseptansekrav fastsatt på forhånd.

## Antakelser (merket – ikke verifisert)

- **A1.** Omfanget er den første FP-modellen (`fp-tk-re-v1`). RB/FS (`pipe-findings-v2-draft`) og ESP32 kommer etterpå. Grunnlag: CLAUDE.md sier at aktiv taksonomi er `fp-tk-re-v1`.
- **A2.** Casper er eneste operatør. Det er hans vurderingstid som begrenser tempoet, ikke kode.
- **A3.** Slutt-treningen går gjennom app/server-ruten: frosset manifest → `server/dataset_preparation.py`. Den ruten er låst og tilhører Codex. `yolo_trainer/` er en egen rute og brukes ikke til slutt-trening før 5A og 5B er rettet.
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

**Status 17.12:** gjort i `claude/fase1-fundament` (commit e5a65dc). Telleren heter `emptyLabelUnconfirmed`, og gruppefilen er `annotations/inspection_groups.csv`. Prosjekter som er laget før endringen, må få negative ført inn i `confirmed_negatives.txt`. Byggingen lister dem i `empty_label_unconfirmed.txt`.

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

**Status 17.12:** gjort i commit 8a9f53c.

- **Kildene var allerede støttet.** Koden håndterte allerede `split_manifest.csv`, videobatcher (`media_id`/`group_id`) og en split-kolonne. Kjøringen 17.12 fikk bare 3 kilder.
- **Feil funnet og rettet.** Zapit-køen bruker `#AB1234` som gruppe, men mønsteret godtok bare `AB1234`. Zapit-gruppene ble derfor ikke koblet til andre kilder. Det er rettet.
- **Nytt: krevde kilder.** `--krev-kilde` gjør at lekkasjekontrollen bare består når de krevde kildene faktisk er med.

Fil: `training/kildelekkasje.py`.

- Legg til tre nye kilder:
  - serverens `split_manifest.csv`, i det formatet PR #20 skriver: original og kanonisk gruppe, `video_id`, `video_sha256`;
  - G-gruppene i videobatchene;
  - Zapit-køen.
- Gjenbruk union-find-logikken og regelen om at koder skrives med store bokstaver.
- Lekkasjeporten må dekke **alle** kildene som skal inn i v3, ellers feiler den. Kontrollen 17.12 dekket bare 3 kilder.

### 1c. Personvern og hemmeligheter [Claude + Casper]

**Status 17.12:** passordet er fjernet fra `KABEL_LES_MEG.md` *og* `esp32_camera_controller/README.md` (commit 962e67b). Ingen sporet fil inneholder verdien nå. Passordet ligger fortsatt i historikken, så det må byttes på enheten.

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
4. #19 har `main` som head. **Kontrollert 17.12:**
   - head er 9c53f16, som er lik `origin/main`;
   - base er `e7f7bf2`, som allerede finnes i main.

   PR-en har altså ingen endringer som mangler i main, og en merge flytter bare `dazzling-faraday` frem. Anbefaling: lukk den, og flytt de sju andre over til main som base.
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
4. **USER_REVIEW** (180 rader, TK 63 og RE 117). TK-radene tas først. 64 av de 180 radene trenger tidskontekst (`TEMPORAL_CONTEXT_NEEDED`), og de vises med nabobilder.

**[Claude]** For hver pakke lages kontaktark og en CSV med beslutningsfelt. Etter hver pakke:
- tell TK, RE, negative, EXCLUDE og uavklarte;
- kjør fryseporten tørt og rapporter avstanden til kravene.

**Utgangsport.** Alle pakkene er vurdert. Telleren viser nøyaktig hvor mange TK som mangler.

---

## Fase 3 – Nye TK-data (kun hvis TK fortsatt er under kravet)

**Mål.** Minst 20 TK-bokser fordelt på minst 20–25 inspeksjonsgrupper.

**Hvorfor.** Med 70/15/15-splitt er sannsynligheten for at TK havner i både val og test:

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

**Utgangsport.** TK er minst 20, RE/TK er høyst 3, og TK finnes i nok grupper til at fryseporten består ved den låste seeden.

---

## Fase 4 – Kandidat v3 og frysing (Claude bygger, Codex fryser i appen)

1. **[Casper]** Lås seed for splitten **før** v3 bygges, og dokumenter den. Hvis fryseporten feiler, er løsningen mer data, ikke ny seed.
2. **[Claude]** Bygg v3 i en ny mappe. Originaldata og v2 skal ikke endres. Byggingen skal:
   - bruke inspeksjonsbasert splitt;
   - holde de 15 ugyldiggjorte kandidatene ute;
   - ikke ha D:-stier (det var årsaken til at v2 feilet);
   - ta med beslutningene om nær-duplikater.
3. **Porter som alle må bestå:**
   - fryseporten (`fp-tk-re-v1`);
   - kildelekkasje over **alle** kilder (fase 1b);
   - duplikater, både eksakte og nær-duplikater, på tvers av grupper;
   - komponenter for video-ID og SHA-256 (PR #20);
   - 100 % sporbarhet fra hver boks til kilde og beslutning.
4. **[Codex]** Importer manifestet og frys i appen. Bare godkjente rader går inn, og ugyldiggjorte rader blokkeres. Dette er PR #20-flyten med `scripts/invalidate_ml009_candidates.mjs`, og kjøres først uten `--commit`.

**Utgangsport.** Alle porter er grønne på samme commit, og Casper godkjenner v3 skriftlig.

---

## Fase 5 – Første slutt-trening og aktivering (egen beslutning fra Casper)

1. **[Casper]** Skriv ned akseptansekravene **før** treningen: recall og presisjon per klasse og for FP på test, og maksimalt antall bommer. Claude leverer et forslag. Ingen tall finnes på.
2. **[Codex]** Tren via server-ruten på frosset v3, med låst seed og loggført konfigurasjon.
3. **[Claude]** Evaluer:
   - per klasse og for FP;
   - en visuell gjennomgang av bommene (allerede et krav i README);
   - OOD-sjekk med verktøyet fra ML-007 (PR #14) som separat rapport;
   - terskelen fastsettes på val og brukes uendret på test.
4. **[Casper]** Aktiver modellen i modellregisteret bare hvis kravene i punkt 1 er oppfylt.

---

## Fase 6 – Senere (etter første FP-modell)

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
