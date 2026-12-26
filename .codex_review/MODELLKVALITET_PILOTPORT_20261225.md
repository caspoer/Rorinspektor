# Modellkvalitet og pilotens modellport (issue #39)

Dato: 25.12.2026. Alle tall er lest fra lagrede filer på Caspers PC. Ingen trening, ny inferens,
aktivering eller endring av originaldata, splitt eller database er gjort.

## Beslutning

**Modellporten er blokkert for alle YOLO-modellene.** Piloten bør bruke manuell registrering.
Ingen YOLO-modell er registrert eller aktivert i databasen (0 rader i `model_versions` og
`operational_model_activations`).

Ny benchmark er **ikke kjørt**. Issue #39 krever først at ML-009.2-portene er bestått og at Casper har
godkjent et uavhengig datagrunnlag. Ingen av delene er dokumentert.

| Port | Status | Grunnlag |
|---|---|---|
| ML-009.2 | blokkert | 12 av 14 porter bestått i siste kjøring (17.12.2026). `datokontroll` er ikke konkludert (4 av 12 rader sammenlignet). `stikkprove_minst_24_vurdert` er ikke bestått i verktøyet. |
| Uavhengig datagrunnlag godkjent av Casper | blokkert | Ingen skriftlig godkjenning funnet. Databasen sier `frozen`, men dokumentet fra 04.12 sier `candidate_only` og ber om godkjenning. |
| Akseptansekrav vedtatt før test | bestått | Fastsatt av Casper 26.12.2026, se under. |
| Nok TK i test | blokkert | Største testsett har 11 TK-bokser i 5 grupper, 7 etter Caspers avgjørelse. Planen for `fp-tk-v1` krever minst 30 TK fra 10 adressegrupper. |
| Presisjon per klasse | ukjent | Falske positive per klasse er ikke lagret for noen modell. |

Casper har svart på alle 24 stikkprøveparene (23 ja, 1 nei), men svarene ligger i en egen logg og er
ikke ført inn i `stikkprove.csv`. Lekkasjekontrollen 17.12 brukte rapportkøen og den eldre
gruppesplitten på 8 grupper. Den dekker ikke datasett 1.1.0, som novembermodellene er målt på.

## Avgjørelser fra Casper 26.12.2026

1. **Testbildet fra 31.03.2025 (3,50 m) viser én sidegren.** Det skal telle som én TK.
2. **Krav før neste modelltest: minst 90 % recall og minst 80 % presisjon, for TK og RE hver for seg.**
   Et godt samlet FP-tall er ikke nok.

Følger:

- Testsettet i 1.1.0 har 7 TK og ikke 11, når bildet er det med fem TK-bokser i fasiten. Koblingen bygger på
  spørsmålet i PR #43; bildet er ikke åpnet på nytt. Etikettene er **ikke** endret. De rettes i en ny
  datasettversjon.
- Ingen av de to modellene på 1.1.0 traff noen av de fem boksene. Med rettet fasit har modellen fra 27.11 derfor
  2 av 7 TK, eller høyst 3 av 7 (43 %) hvis den nye boksen treffes. Modellen fra 29.11 har høyst 1 av 7.
  Endelige tall krever ny evaluering.
- Ingen modell oppfyller kravet til TK-recall. Presisjonskravet kan ikke kontrolleres, fordi falske positive
  per klasse ikke er lagret. **Modellporten er fortsatt blokkert.**
- Med 7 TK krever 90 % recall 7 av 7. Med 30 TK kreves 27 av 30.
- Fire andre bilder i 1.1.0 har 3 eller flere TK-bokser og bør kontrolleres: tre i trening (5, 3 og 3) og ett i
  validering (3). Valideringsbildet kan påvirke terskelen.

Tabellene under viser de lagrede resultatene mot den gamle fasiten.

## Rettelse: TK 0/6 gjelder en annen modell

Issue #39 og `AGENTS.md` (modul 6) knytter TK 0/6 til `yolo26n_tk_re_internal_v3_640_e80_20260819`.
Kildefilene viser noe annet:

- **TK 0/6** (4 grupper) hører til énklassemodellen `yolo26n_fp_640_e80_20260819`, epoke 38.
- **v3-modellen har TK 0/3** (2 grupper).

Konklusjonen er den samme: ingen av dem fant en eneste TK.

## Observerte resultater

IoU-krav 0,5. Terskelen er valgt på validering og ikke endret på test. **Radene kan ikke rangeres mot
hverandre på tvers av testsett.** Alle testsettene er brukt eller sett før, så ingen er en urørt slutt-test.

### August 2026

| Modell (SHA-256) | Klassekart | Testsett | Terskel | TK | RE | FP = TK ∪ RE: TP / FP / FN | Presisjon / recall / F1 |
|---|---|---|---:|---|---|---|---|
| `yolo26n_fp_640_e80` (`FCAB1D3D…`) | 0 = FP | v1, 53 bilder | 0,1602 | 0/6, 0/4 grupper | 15/31, 10/20 grupper | 15 / 26 / 22 | 0,366 / 0,405 / 0,385 |
| `yolo26n_tk_re_internal` v2 (`889128C7…`) | 0 = TK, 1 = RE | v2, 50 bilder | 0,1761 | 0/2, 0/1 grupper | 17/31, 11/20 grupper | 17 / 23 / 16 | 0,425 / 0,515 / 0,466 |
| `yolo26n_tk_re_internal_v3` (`9EC49C9A…`) | 0 = TK, 1 = RE | v3, 40 bilder | 0,1578 | 0/3, 0/2 grupper | 10/25, 9/19 grupper | 10 / 17 / 18 | 0,370 / 0,357 / 0,364 |

F1 for den første raden er regnet ut her fra TP, FP og FN. FP er bare lagret samlet, ikke per klasse.
Datasettmanifestet for v3 har SHA-256 `0F26345D998DA0C8…`, og v2 har `C426C02506B7339D…`.

### November 2026 (nyere enn baselinen i issuet)

Taksonomi `fp-tk-re-v1`, klassekart 0 = stikkledning (TK), 1 = retningsendring (RE), seed 8, status `candidate_only`.

| Kjøring (SHA-256) | Startvekter | Datasett | Terskel | TK-recall | RE-recall | Feiltyper TK |
|---|---|---|---:|---|---|---|
| 25.11 kl. 02:11 UTC (`F1251ABD…`) | `server/best.pt` | 1.0.0 (`7F6054D1…`) | 0,0456 | 0/4, 0/2 grupper | 0/2, 0/2 grupper | 4 plassering |
| 25.11 kl. 02:21 UTC (`DA92CEA1…`) | forrige rad | 1.0.0 | 0,0401 | 0/4, 0/2 grupper | 0/2, 0/2 grupper | 3 plassering, 1 feil struktur |
| 27.11 kl. 17:41 UTC (`37C7B42D…`) | `yolov8n.pt` | 1.1.0 (`DD892D50…`) | 0,1332 | **2/11**, 2/5 grupper | 1/2, 1/2 grupper | 5 plassering, 4 lav sikkerhet |
| 29.11 kl. 23:37 UTC (`2F0B9B6C…`) | `yolo26n.pt` | 1.1.0 | 0,0124 | 0/11, 0/5 grupper | 0/2, 0/2 grupper | 7 plassering, 4 lav sikkerhet |

- Beste TK-resultat er 2 av 11 (18 %). 95 %-intervallet er 5–48 %, og det er for optimistisk, fordi flere
  bokser kommer fra samme bilde. RE har bare 2 bokser i test og sier nesten ingenting.
- Testsettet er identisk for de to kjøringene på 1.0.0, og for de to på 1.1.0 (kontrollert med fingeravtrykk
  av bilder og fasit). Alle 16 testbildene i 1.0.0 er også med i 1.1.0.
- Falske positive, presisjon og F1 er **ukjent**. Rapporten fra `server/candidate_evaluation.py` lagrer bare
  treff og fasit.

### Øvrige vekter

| Modell | Status |
|---|---|
| `reannotation_multiclass/yolo26n_640_e60_20260819` (`A0C9F52C…`, 10 klasser) | Test mAP50 0,035 samlet. Ingen tall per klasse. |
| `re_tk_test/run1` (`92D75138…`) | Omvendt klassekart (0 = RE, 1 = TK) og utenom fryseporten. Må ikke brukes. |
| Fire eldre vekter fra juni, med 30 eller 32 klasser (`B38D7ACF…`, `3798D9A5…`, `ECE8CEF8…`, `A14A4772…`) | Ingen evaluering på fast testsett funnet. Den siste er `server/best.pt`. |

RB og FS inngår ikke i den aktive taksonomien og er derfor ikke målt. Kvalitet per kameratype,
materiale, lys og dimensjon er **ukjent**: feltene finnes ikke i datasettmanifestene.

## Hvorfor modellene bommer

1. **For få TK.** Datasett 1.1.0 har 34 TK-bokser i trening, 7 i validering og 11 i test.
2. **Usikker fasit i test.** 5 av de 11 TK-boksene ligger i ett bilde, stablet som striper. For meg ser de ut
   til å dekke én og samme åpning. Regelen er én TK per sidegren. Casper har bekreftet at det er én
   sidegren. Testsettet har dermed 7 TK og ikke 11, og modellene på 1.1.0 må evalueres på nytt.
   Treningsdelen har også ett bilde med 5 og to bilder med 3 TK-bokser som bør kontrolleres.
3. **Hovedløpet forveksles med TK.** Den lagrede gjennomgangen av v3 fant dette i 2 av 3 TK-bommer.

Ett valideringsbilde i 1.1.0 ligger i treningsdelen til alle tre augustmodellene. Det må ut før de kan få
terskel valgt på det settet. Ingen testbilder i 1.1.0 ble funnet igjen i augustdataene v1 og v3
(sammenlignet visuelt i 32 × 32 piksler). Samme inspeksjon med andre bilder er ikke utelukket.

## Appens sperre er ikke et kvalitetskrav

`app_server/server.mjs` på `main` krever minst **ett** treff i hver klasse, i tillegg til operatørens
godkjenninger. Modellen fra 27.11 (TK 2/11, RE 1/2) oppfyller dette tallkravet. Forslag til Codex:
`FORSLAG_TIL_CODEX_MODELLPORT_MINSTEKRAV_20261225.md`.

## Anbefaling

1. **Pilot:** bruk manuell registrering. YOLO holdes avslått. Annen AI-assistanse er ikke vurdert her og
   krever egen godkjenning (issue #7).
2. **Neste forbedring:** rett TK-fasiten der flere bokser kan være samme sidegren, og skaff deretter flere
   TK fra nye adresser gjennom pakkene i PR #30. Ikke tren på nytt før det er gjort.
3. **Casper:** kontroller de fire andre bildene med tre eller flere TK-bokser.
4. **Deretter:** fullfør ML-009.2, kjør lekkasjekontrollen på det datasettet som skal brukes, og mål
   eksisterende vekter på samme frosne testsett med falske positive per klasse.

## Missrapport for operatør

Den visuelle rapporten ligger bare lokalt, fordi minst ett testbilde viser en kundeadresse. Lag den på nytt fra
repoets rot i PowerShell:

```powershell
C:\Users\Casperer\Rorinspektor\server\venv\Scripts\python.exe training\modellport_evidens.py --runs C:\Users\Casperer\Rorinspektor\server\training_runs --json $env:TEMP\modellport.json --html .codex_review\video_review_app_modellport\MISSRAPPORT.html
```

Den viser fasitboksene som ble bommet på i de fire novemberkjøringene, med feiltype, sikkerhet og IoU for
nærmeste forslag. Boksen til det nærmeste forslaget er ikke lagret og vises derfor ikke.

## Tall og antakelser

- Datasett 1.1.0: TK 52, RE 38, bekreftede negative 61. RB 15 og FS 6 er holdt utenfor. Ekskluderte 543,
  uavklarte 69 (tall fra fryseberedskapen 04.12). Ingen er endret her.
- `fp-tk-v1` er et utkast. Kravet om 30 TK er brukt som målestokk for testgrunnlaget, ikke som vedtatt
  krav for `fp-tk-re-v1`.
- Vurderingen av de fem boksene er min visuelle vurdering, ikke en fasitendring.
- VLM-/LoRA-modellene i `C:\rorinspektor-training` er ikke YOLO-modeller og er ikke vurdert.
