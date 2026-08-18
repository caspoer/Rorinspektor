> **UTDATERT PÅ REKKEFØLGEN.** Skrevet før `*_v3`-linja fantes. `PLAN.md` og
> `TRENINGSOPPSETT.md` er nyere og gjelder foran denne. Konkret:
>
> - **Steg 0b skal IKKE kjøres.** `frame_align.py` forankrer til rapportfotoet
>   som fasit, og den fasiten holder ikke: 61 % av funnene ligger i
>   flersegment-rapporter der posisjon → tid er flertydig, og OCR av
>   DVR-overlegget viste at kun 4 av 24 videobilder traff riktig meterstand.
>   Søkevinduet sentreres da på et meningsløst estimat, og metoden gir
>   feilmerking høy score. Bruk OCR-veien (`overlegg.py` / `reparer_kobling.py`)
>   i stedet.
> - Bruk `prepare_dataset_v3.py`, `train_v3.py` og `eval_taskA_v3.py`, ikke
>   variantene uten `_v3` som denne fila beskriver.
> - Det som fortsatt gjelder herfra: begrunnelsen for tapsmaskeringen, kravet om
>   et ærlig nullpunkt før/etter, og at `deteksjon.recall` er nøkkeltallet.

# Kjøreplan — modellforbedring fase 1 og 2

Alle kommandoer kjøres fra `D:\rorinspektor\training\` med treningsmiljøets Python:

```
set PY=C:\rorinspektor-training\venv\Scripts\python.exe
```

---

## Hva som ble endret, og hvorfor

### Fase 1 — treningssignalet (`train.py`, `masking.py`)

**Tapet ble beregnet over hele sekvensen.** `labels = input_ids.clone()` uten
maskering betydde at modellen brukte mesteparten av gradienten på å reprodusere
bildeplaceholdere og en konstant prompt.

Målt tokensammensetning for ett typisk eksempel (Qwen2.5-VL-tokenizer,
`max_pixels=512²`):

| Del | Tokens |
|---|---|
| Chat-mal + prompt | 109 |
| Bilde-tokens (`<image_pad>`) | ~334 |
| Svar: JSON med ett funn | 42 |
| Svar: `{"observasjoner": []}` | 8 |

Andelen av tapet som var selve oppgaven: **8,7 %** på et avviksbilde og
**1,8 %** på et normalbilde. Gradienten på oppgaven var altså skalert ned ~11x.
Nå maskeres alt foran assistant-svaret med `-100`, så 100 % av tapet er svaret.

**`<|im_end|>` manglet i treningsmålet.** Modellen lærte aldri å stoppe etter
JSON-en. Nå ligger EOS i målet.

**`evaluate()` brukte samme umaskerte tap**, så val_loss var nesten ufølsom for
om modellen faktisk ble bedre. Den arver nå maskeringen.

**Konsekvens du må være klar over:** loss-tallene før og etter denne fiksen er
ikke sammenlignbare — de måler to forskjellige ting. Sammenlign modeller med
`eval_taskA.py`, ikke med loss-kurver på tvers av fiksen. Av samme grunn er
`--lr 1e-4` nå den effektive læringsraten den ser ut som; tidligere kjøringer lå
reelt nærmere 1e-5.

### Fase 2 — troverdig måling (`prepare_dataset.py`, `eval_taskA.py`)

**Val-splitten lekket.** Splitten var tilfeldig per bilde. Filnavnene i
`zapit_bilder/` har inspeksjons-ID som prefiks (`ML3786_...` går igjen både i og
på tvers av klassemapper) — naboframes av samme skade havnet altså i både train
og val, og målte tall ble systematisk for høye. Splitten er nå gruppebasert:
inspeksjons-ID for zapit, adresse for rapportfunn, videofil for `vidnormal`.
`prepare_dataset.py` avbryter hvis en gruppe eller en bildefil ender opp på
begge sider.

**Evalueringen målte bare ett samletall.** `eval_taskA.py` rapporterer nå tre
nivåer: deteksjon (precision/recall/F1 — «hvor mange avvik overses?»),
klassifisering per WRc-kode med support, og det gamle samletallet. Den teller
også JSON-parsefeil for seg, som før ble stilltiende talt som «ingen funn».
`--out-json` lagrer resultatet så kjøringer kan sammenlignes over tid.

### Datakvalitet — tre feil i rapportkjeden (`match_videos.py`, `frame_align.py`)

Rapportfunnene er den beste dataen vi har (`confidence=90`, oversamplet opptil
25x per klasse). Alle tre feilene under rammet nettopp dem.

**1. Bilder som forsvant i stillhet.** `extract_frame_at()` brukte
`cv2.imwrite()`, som på Windows bruker ANSI-kodesiden og feiler for stier med
æ/ø/å — samme feil som allerede var kommentert og fikset i `prepare_dataset.py`.
Returverdien ble ikke sjekket; funksjonen returnerte `True` uansett. Filnavnet
bygges fra adressen. Opptelling i `Zapit_Videoer`: **388 av 1375 videoer (28 %)**
har ikke-ASCII i navnet. `findings_with_video.json` pekte altså på en mengde
bildefiler som aldri ble skrevet. Nå skrives de med `imencode` + `write_bytes`,
og det verifiseres at fila finnes og ikke er tom.

**2. Funn ble kastet i stedet for å bruke reservebildet.**
`build_report_examples()` gjorde `continue` når `video_frame`-stien ikke fantes,
og falt aldri tilbake til rapportens innebygde foto — som lå der og var fullt
brukbart. Sammen med feil 1 betyr det at en stor del av de beste
treningseksemplene aldri kom med i trening, uten en eneste feilmelding. Nå
prøves videoframe først, så rapportfoto, og det telles opp hvilken kilde hvert
eksempel endte med.

**3. Konstant kamerafart var en gjetning som bommer der det betyr mest.**
Tidspunktet ble regnet ut som `posisjon_m / hastighet`. Men operatøren stopper
opp og filmer der det er noe å se — altså ved funnene. Tid mot posisjon er en
trappefunksjon, ikke en rett linje. På en 30 m ledning filmet på 300 s gir 10 %
tidsfeil ~3 m avvik, og bildet kan vise en helt annen del av røret enn koden
sier. Nå brukes utregningen kun som sentrum i et søkevindu: rapportfotoet er
fasit for hvilken frame funnet gjelder, så `frame_align.py` finner den
videoframen som likner mest, og lagrer likhetsscoren. Treff under terskelen får
`video_frame = null` og faller tilbake til rapportfotoet.

Verifisert i test: med et lineært estimat som bommer med 5 sekunder (125 frames)
forankrer den til riktig frame ±2.

### Tester

`tests/` inneholder 27 enhetstester uten GPU-avhengighet — maskeringsgrensen mot
ekte tokenizer, metrikk-tellingen mot håndregnede fasitverdier, splittlogikken
inkludert degenererte tilfeller, og bildeforankringen mot syntetiske videoer med
kjente frames (inkludert rundtur for filnavn med æ/ø/å).

---

## Steg for steg

### 0. Kjør testene først

```
%PY% tests\test_masking.py
%PY% tests\test_metrics.py
%PY% tests\test_split.py
%PY% tests\test_frame_align.py
```

Alle fire skal si `OK`. Hvis maskeringstesten feiler er det fordi chat-malen
eller tokenizeren har endret seg — ikke tren videre før det er avklart.

### 0b. Bygg rapportfunnene på nytt (merkekvalitet)

Dette må gjøres før datasettet bygges, fordi rapportfunnene er den beste
treningsdataen vi har og en stor del av dem var ødelagt. Se «Datakvalitet»
lenger ned for hva som var galt.

```
%PY% match_videos.py ^
    --videos-dir "C:\Users\caspe\Downloads\Zapit_Videoer" ^
    --parsed-dir C:\rorinspektor-training\reports_parsed ^
    --out C:\rorinspektor-training\reports_parsed ^
    --window 45 --stride 5 --min-score 0.5
```

Se på score-fordelingen som skrives ut. **Ikke stol på terskelen 0,5** — den er
satt uten data. Lag QA-arket og se på bildene:

```
%PY% qa_sheet.py --parsed-dir C:\rorinspektor-training\reports_parsed ^
    --out qa_rapportfunn.html --n 60 --order worst
```

Åpne `qa_rapportfunn.html`. Hvert kort viser rapportfotoet (fasit) ved siden av
videoframen vi valgte. **Viser de samme sted i røret?** Dårligste treff vises
først. Finn scoren der parene begynner å se riktige ut, sett `--min-score` til
den og kjør `match_videos.py` på nytt. Det tar noen minutter og er den eneste
måten å vite at merkingen faktisk stemmer.

### 1. Bygg datasettet på nytt med gruppebasert splitt

Skriv til en **ny** mappe, så `data_v2` beholdes urørt som fallback:

```
%PY% prepare_dataset.py ^
    --mapping mapping\zapit_to_wrc_mapping.csv ^
    --zapit-dir ..\zapit_bilder ^
    --out C:\rorinspektor-training\data_v3
```

Se etter i utskriften:
- «Valideringsdekning» — hvilke klasser som faktisk har valideringseksempler.
  Klasser uten val-eksempler blir ikke målt, og det står eksplisitt.
- Ingen `FEIL: ... grupper finnes i både train og val`.

### 2. Mål et ærlig nullpunkt FØR du trener

Den eksisterende adapteren ble trent på det gamle treningssettet. Etter den nye
splitten er noen av bildene som nå er «validering» ting den modellen faktisk har
trent på. Filtrer dem bort først:

```
%PY% check_val_contamination.py ^
    --old-train C:\rorinspektor-training\data_v2\vlm_sft.jsonl ^
    --new-val   C:\rorinspektor-training\data_v3\vlm_val.jsonl ^
    --out-clean C:\rorinspektor-training\data_v3\vlm_val_clean.jsonl
```

Kjør så nullpunktene på det rene delsettet:

```
:: dagens adapter
%PY% eval_taskA.py --adapter C:\rorinspektor-training\output_fresh_phase2\final_lora_adapter ^
    --val C:\rorinspektor-training\data_v3\vlm_val_clean.jsonl ^
    --data-root C:\rorinspektor-training\data_v3 ^
    --n 200 --quiet --out-json evals\baseline_gammel_adapter.json

:: basismodellen uten finjustering — viser hvor mye finjusteringen faktisk gir
%PY% eval_taskA.py ^
    --val C:\rorinspektor-training\data_v3\vlm_val_clean.jsonl ^
    --data-root C:\rorinspektor-training\data_v3 ^
    --n 200 --quiet --out-json evals\baseline_basismodell.json
```

Uten disse to tallene vet vi ikke om fase 1 hjalp — vi ville bare gjettet.

### 3. Kort røyktest før full kjøring

```
%PY% train.py ^
    --data C:\rorinspektor-training\data_v3\vlm_sft.jsonl ^
    --val-data C:\rorinspektor-training\data_v3\vlm_val.jsonl ^
    --data-root C:\rorinspektor-training\data_v3 ^
    --out C:\rorinspektor-training\output_v3_smoke ^
    --max-steps 30
```

Sjekk:
- Startloss ligger nå typisk i området 1–3, ikke 0,1. Det er forventet og
  riktig — tapet måler endelig bare svaret.
- `Val loss FØR trening` skrives ut, og loss faller over de 30 stegene.
- Ingen strøm av «Hoppet over eksempel» (kjøringen avbryter selv hvis over
  halvparten feiler).
- Minnebruk under 8 GB.

### 4. Full treningskjøring

```
%PY% train.py ^
    --data C:\rorinspektor-training\data_v3\vlm_sft.jsonl ^
    --val-data C:\rorinspektor-training\data_v3\vlm_val.jsonl ^
    --data-root C:\rorinspektor-training\data_v3 ^
    --out C:\rorinspektor-training\output_v3 ^
    --epochs 2
```

### 5. Mål på nytt og sammenlign

```
%PY% eval_taskA.py --adapter C:\rorinspektor-training\output_v3\final_lora_adapter ^
    --val C:\rorinspektor-training\data_v3\vlm_val_clean.jsonl ^
    --data-root C:\rorinspektor-training\data_v3 ^
    --n 200 --quiet --out-json evals\v3_etter_fase1.json
```

Bruk **samme `--val`, `--n` og `--seed`** som i steg 2, ellers sammenligner du
ikke det samme. Tallet som betyr mest for rapportkvalitet er
`deteksjon.recall` — hvor stor andel av de ekte avvikene som i det hele tatt
når frem til rapporten.

---

## Hva som IKKE er gjort ennå (fase 3)

Bevisst utelatt, så vi kan se hva fase 1 og 2 alene ga:

1. **Flere funn per bilde.** Datasettet har maks én observasjon per bilde, så
   modellen kan aldri lære å melde to avvik i samme frame. Evalueringen er
   allerede klargjort for det.
2. **`vidnormal_*`-eksemplene er svake negativer.** Frames fra videoer uten
   rapport er merket «ingen avvik» uten at noen har sett på dem. Hvert slikt
   bilde som faktisk viser en skade er direkte trening på falske negativer —
   altså på nøyaktig den feilen vi prøver å bli kvitt.
3. **LoRA kun på `q/k/v/o_proj`.** Målt minnebruk er 6,2 av 8 GB, så det er rom
   for å teste `gate/up/down_proj` i tillegg.
4. **`grad`/`klokke` er syntetiske** for alle zapit-eksempler (alltid 3 og 12).
   Modellen lærer altså å gjette disse konstantene. Evalueringen teller dem
   ikke, men rapporten viser dem til kunden.
5. **`parse_reports.py` parer bildetekst med foto etter nærmeste y-posisjon på
   siden.** Er den paringen feil, er rapportfotoet feil — og da forankrer
   `frame_align.py` til feil sted uten at scoren avslører det. QA-arket viser
   bildeteksten sammen med fotoet, så det kan kontrolleres med øyet, men det er
   ikke automatisk verifisert.

Ta én av dem om gangen og mål mellom hver — ellers vet vi ikke hva som virket.
