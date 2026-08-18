# Rørinspektør — plan videre

Skrevet 17.08.2026. Alt som står som tall her er målt, ikke anslått.
Der noe er en antakelse, står det.

---

## Hvor vi står nå

**Task A (observasjonsgjenkjenning) er trent.** Valideringstapet på ekte
rapportfunn falt fra 0,9353 til 0,1619. Det som gjorde utslaget var å
maskere prompt- og bildetokens ut av tapet — før den fiksen gikk 94 % av
gradienten til å reprodusere en konstant.

**Vi har ingen testtall ennå.** Evalueringen (steg 4) kjører etter
treningen og gir presisjon, gjenkall og F1 per klasse på tre adresser
modellen aldri har sett. Før de tallene foreligger vet vi at modellen
*lærer*, men ikke hvor godt den *generaliserer*.

**Task B (rapportskriving) er ikke trent.** `kjor_taskb.bat` er klar.

**Detektoren finnes ikke.** 386 boksede bilder er alt som er.

**Tre ledd i kjeden din mangler helt:** OCR av DVR-overlegget, temporal
sammenslåing av funn, og korreksjonsfangst fra operatør.

---

## Grunnproblemet, tallfestet

Alt henger på dette ene:

| | |
|---|---|
| ekte rapportfunn | **246** fordelt på **37 adresser** |
| med ekte gradering | **113** |
| med ekte klokke | 197 |
| median funn per adresse | **5** |
| adresser med ≤3 funn | 13 av 37 |
| svakt merkede zapit-bilder | 3 643 |

246 funn over 37 adresser er ikke mye. Etter gruppert split sitter
treningssettet igjen med **1 unikt RSA-bilde, 2 BAB, 2 CCF, 2 OBA** blant
de sterke labelene. Oversamplingen gjentar dem 20 ganger, men 20 kopier
av ett bilde lærer modellen det bildet — ikke klassen.

**Ingen hyperparameter kan fikse dette.** Tre kjøringer på rad har vist
at modellen er ferdig utlært etter 150–250 steg. Den har lært alt som
finnes i dataene. Det som mangler er data.

---

## Fase 1 — Fullfør målingen (i gang, timer)

### 1.1 Evaluering på testsettet
Kjører automatisk som steg 4. Gir det første ærlige tallet: presisjon,
gjenkall og F1 per klasse, delt i sterke og svake labels.

**Hvorfor det er delt:** testsettet er 65 % zapit (mappenivå-label) og
bare 9,9 % ekte rapportdata. Et samletall ville vært dominert av de
svake labelene og ikke fortalt deg noe om produksjon. Blokken «STERKE
LABELS» er tallet du kan vise en kunde.

**Hva vi ser etter:** makro-F1, ikke mikro. Makro behandler CRL (sprekk)
som like viktig som LCA (tilkopling). Mikro kan se fin ut bare fordi de
tre vanligste kodene går bra.

### 1.2 Task B — rapportskriving
`kjor_taskb.bat`. 59 treningseksempler, tar minutter.

**Hvorfor separat:** målt at Task A og Task B i samme kjøring ga 13,3 GB
toppminne på et 8 GB-kort. Task A-sekvenser er ≤478 tokens, Task B
1 000–2 000, og aktiveringsminnet styres av det lengste eksempelet.

### 1.3 Beslutning etter måling
Er makro-F1 på sterke labels lav, er VLM-en ikke deteksjonsmotoren — den
er rapportskriveren, og detektoren må ta over. Det er uansett den
retningen arkitekturen din peker.

---

## Fase 2 — Datagrunnlaget (dager, krever din tid)

Dette er den eneste fasen som flytter taket. Alt annet flytter oss mot
et tak som allerede er satt.

### 2.1 Boksetegning — den største enkeltgevinsten
**5 timer arbeid. 3 594 bilder som allerede har kjent klasse.**

Du vet hva som er i hvert bilde fra mappestrukturen. Å tegne en boks
rundt noe du allerede vet hva er, krever ingen faglig vurdering — bare
et dra med musa. Fem sekunder per bilde.

**Hvorfor det er verdt så mye:** en sprekk er en tynn linje i et ellers
normalt rør. Et bildenivå-merke sier «det finnes en sprekk et sted her».
En boks sier hvor. For CRL og BAB — de to viktigste og tynneste klassene
— er forskjellen enorm. Og verktøyet er allerede bygget («Legg til
bounding-box-tegning for presis avviksmerking» i git-loggen din).

**Rekkefølge, hvis du ikke tar alt på én gang:** CRL, BAB, DAF, RSA
først. Det er de sjeldne og de dyre — sprekk og brudd utløser
strømpeforing og graving.

### 2.2 Flere PDF-rapporter
`parse_reports.py` gjør allerede jobben. Den trenger bare flere rapporter
å lese. Hver ny rapport gir ekte kode, grad, klokke og posisjon —
den eneste kilden med alt fire.

**Måltall:** 100 adresser i stedet for 37 ville tredoblet det sterke
grunnlaget og gjort det mulig å holde ut 10 testadresser uten å tømme
treningssettet.

### 2.3 Rydde i «antatt normale»
959 videoframes er merket «ingen observasjoner» uten at noen har sett på
dem. Med skjøt på kravlisten din er mange av dem trolig feil — en
tilfeldig frame inneholder nesten alltid en skjøt eller tilkopling.

**Løses av seg selv gjennom Fase 5**, når operatørens slettede funn gir
oss *verifiserte* avviksfrie bilder. Inntil da: hold andelen lav.

---

## Fase 3 — Rørledningen rundt modellen (kan gjøres nå, uavhengig)

Dette er ren kode. Ingen GPU, ingen ventetid på data. Kan bygges
parallelt med Fase 2 og testes mot de 246 ekte funnene.

### 3.1 OCR av DVR-overlegget
Overleggene er lesbare og inneholder mer enn jeg trodde: **meter, dato,
tid, kamerarotasjon (`326°r`), fall (`8°n`), trykk**.

**Rotasjonen er ikke valgfri.** Et avvik som ser ut til å ligge på klokka
12 i bildet ligger et helt annet sted i røret hvis kamerahodet er rotert
326 grader. Uten korreksjonen blir klokkeslettet feil på de fleste
bildene — og feilen ser helt riktig ut i JSON-en.

**Testbart:** vi har 106 funn med både `posisjon_m` og
`video_frame_time_s`. OCR-en kan verifiseres mot dem før den slippes løs.

**Fallverdien** (`°n`) er direkte relevant for VAA og svanke. I dag skal
modellen gjette at stående vann betyr motfall. Med fallet lest fra
overlegget vet vi det.

### 3.2 Temporal sammenslåing
Et avvik synlig i tre sekunder ved 5 bilder/sek blir i dag **15 separate
funn**. Kunden får samme sprekk listet femten ganger.

Samme kode i sammenhengende rammer = ett funn, med høyeste grad og mest
sentrale klokkeslett. Posisjonen tas fra OCR, ikke fra gjetning.

### 3.3 Oppslag, ikke generering
- **Faglig betegnelse** → `wrc_classes.py`. En modell som genererer
  betegnelsen kan skrive «Sprekk (langsgående)» om en tverrgående.
- **Tiltak** → `tiltak.py`. Tiltaket styrer hva kunden betaler for.

---

## Fase 4 — Detektoren (etter Fase 2.1)

**Målt gjennomstrømning, og dette avgjør arkitekturen:**

| | per bilde | 10 min video @ 2 fps |
|---|---|---|
| VLM (målt her) | 3,7 s | **74 minutter** |
| VLM (beste måling) | 0,7 s | 14 minutter |
| YOLOv8n | ~0,01 s | **~12 sekunder** |

Én video kan ikke ta over en time. Deteksjon hører til CV-modellen.
Klokkeslettet **regnes** fra boks + rørsenter + rotasjon — trigonometri,
ikke språkmodell.

`data.yaml` har allerede 32 klasser, inkludert `apen_skjot`,
`skjot_infiltr` og `innfiltrasjon` — som mangler i VLM-settet. Taksonomien
er på plass; det er boksene som mangler.

---

## Fase 5 — Korreksjonssløyfen (den som gjør at det fortsetter å bli bedre)

`Operatørens endring → Godkjent rapport` er det mest verdifulle i hele
diagrammet ditt, og det er ikke bygget.

**Lagre differansen, ikke bare sluttresultatet.** Lagres kun den
godkjente rapporten, vet du hva som var riktig, men ikke hva modellen
bommet på.

Fem korreksjonstyper med helt ulik verdi:

| operatøren gjorde | hva det gir |
|---|---|
| endret kode CRL→BAB | forveksling modellen faktisk gjør — mest lærerikt |
| endret grad 3→4 | ekte gradsetiketter, som vi har 113 av totalt |
| la til et funn | falsk negativ — finnes ikke i dataene i dag |
| slettet et funn | **verifisert** avviksfritt bilde — løser 2.3 |
| skrev om teksten | Task B i husets språk |

**Fellen:** godkjenning er ikke verifisering. En operatør som trykker
«godkjenn» på tolv sekunder uten endringer har stolt, ikke kontrollert.
Logg tid og antall endringer, og behandle rask uendret godkjenning som
svakt signal.

---

## Fase 6 — Produksjon

Fra prosjektmålet: rapport på e-post med nedlastingslenke til rapport og
video, lagret i database i minst 5 år.

Den godkjente rapporten er det juridiske dokumentet — hvem godkjente, når,
hva ble endret må ligge i sporet. Og at korreksjonene brukes til trening
bør være en dokumentert beslutning, ikke noe som bare skjer.

---

## Teknisk gjeld — kjent, ikke glemt

| sak | status |
|---|---|
| `MAX_PIXELS` 512²→448² | Foreslått. Reservert minne fylles fortsatt til 7 576 MB mellom oppryddinger, farten svinger 4,5–55 s/steg. |
| `--max-steps` 400 → 150–200 | **Målt.** `report` bunnet på steg 150; steg 300 var dårligere. |
| `MAKS_OVERSAMPLE = 20` | Antatt. 1 unikt bilde × 20 er memorering. Bør testes ned mot 5–8. |
| `lr`, `grad_accum`, LoRA `r`/`alpha` | Arvet, aldri sammenlignet med alternativer. |
| `BAJ` mangler i `observations.js` og `server/main.py` | Koden finnes i Python, ikke i appen. |
| `tiltak.py` ikke fagsjekket | **Må gjøres av deg før kundebruk.** |
| SR, OG, OF, SM, IS, IR, ST | 178 bilder, permanent ekskludert etter din beslutning. |

---

## Rekkefølge, hvis du bare gjør tre ting

1. **De fem timene med boksetegning.** Ingenting annet flytter taket.
2. **OCR + rotasjonskorreksjon + sammenslåing.** Ren kode, uavhengig av
   modellene, og skiller «gjenkjenner bilder» fra «leverer en rapport».
3. **Korreksjonsfangst.** Etter hundre jobber har du mer ekte data enn de
   246 funnene vi har slitt med hele veien — uten at noen setter seg ned
   for å merke bilder.
