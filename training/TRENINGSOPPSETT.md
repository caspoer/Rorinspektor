# Treningsoppsett — hvert parameter med begrunnelse

Regelen for dette dokumentet: **hvert tall skal enten være målt, eller
eksplisitt merket som antatt.** Et tall uten begrunnelse er en feil som
ikke har skjedd ennå.

Sist oppdatert etter kjøringen 17.08.2026 (steg 750/1716, avbrutt).

---

## MÅLT — tall som har et bevis bak seg

### `MAX_PIXELS = 512 * 512` → 334 bildetokens
Qwen2.5-VL bruker ett token per 28×28 piksler etter merge. 262144/784 = 334.
Casper sin egen måling: 6,2 GB og 5,4 s/steg med denne innstillingen.
**Bekreftet i kjøring:** 6 043 MB ved steg 5, stabilt til steg 750.

### Lengste mulige sekvens = 478 tokens
Målt mot Qwen-tokenizeren på det faktiske datasettet (6 864 Task A-rader):

| del | tokens |
|---|---|
| chat-mal + prompt | 109 (bildeplassholder = 1) |
| bildetokens, tak | 334 |
| svar, maks | 36 |
| **sum** | **478** |

Svarlengdene er nesten binære: 8 tokens for tomt svar (1 020 rader),
34–36 for én observasjon (5 844 rader). Ingen haler.

### `--maks-tokens 600`
Var 900, satt uten måling. Med et tak på 478 kunne grensen aldri slå inn.
Satt til 600: fortsatt umulig å treffe for Task A, men lavt nok til at
den faktisk fanger opp en fremtidig endring i prompt eller skjema som
sprenger sekvenslengden. En grense som ikke kan nås er ikke en grense.

### `--kun taska`
**Målt:** Task A og Task B i samme kjøring ga 13 331 MB toppminne på et
8 GB-kort, 90–193 s/steg og en ETA på 92 timer. Hver for seg: 6 043 MB
og 7,0 s/steg. Task A-sekvenser er ≤478 tokens, Task B 1 000–2 000.
Aktiveringsminnet i bakoverpasset styres av det lengste eksempelet.

### `--epochs 1` og `--max-steps 400`
**Målt:** val-tap 0,0952 ved steg 250, 0,1031 ved steg 500. Modellen ble
dårligere etter steg 250. Med 6 864 eksempler og grad_accum 8 er én epoke
858 steg — toppen kom altså etter 29 % av første epoke.
2 epoker (1 716 steg) var arvet fra det gamle oppsettet og aldri
etterprøvd. Det kostet 10 timer GPU-tid uten gevinst.
400 steg gir margin over det observerte toppunktet uten å bruke natten.

### `--save-every 50`
**Målt behov:** med 250 fikk vi kun to valideringsmålinger på ti timer,
og toppunktet lå på den første. Vi vet derfor ikke om det egentlige
optimum lå på steg 120 eller 240. Med 50 får vi 8 målinger før steg 400
og kan faktisk se kurven.

### `--tom-cache-hver 100`
**Målt problem:** farten falt fra 7,0 til ~66 s/steg gjennom kjøringen
mens minnebruken sto stille på 6 114 MB. `expandable_segments not
supported on this platform` sto i loggen — allokatoren fragmenterer av
bilder i varierende størrelse. **Merk: tiltaket er ikke verifisert ennå.**
Neste kjøring logger både allokert og reservert minne; spriker de, er
diagnosen bekreftet. Sprikker de ikke, er årsaken en annen og dette
tiltaket er feil medisin.

---

## ANTATT — tall uten bevis, som kan være feil

Disse er arvet eller valgt av meg uten måling. De står her for å være
synlige, ikke for å være riktige.

| parameter | verdi | status |
|---|---|---|
| `--lr` | 1e-4 | Arvet fra toy-testen. Aldri sammenlignet med 5e-5 eller 2e-4. |
| `--grad-accum` | 8 | Effektiv batch = 8. Aldri testet mot 4 eller 16. |
| LoRA `r` / `alpha` | 16 / 32 | Arvet fra toy-testen. |
| LoRA `target_modules` | q,k,v,o_proj | Bevisst valg (minne), men gate/up/down er aldri prøvd. |
| `MAAL_STERK` | 250 | Rundt tall jeg fant på. |
| `MAAL_SVAK` | 400 | Samme. |
| `MAKS_OVERSAMPLE` | 20 | Samme. Konsekvens: en klasse med 1 unikt bilde får 20 kopier — ren memorering. |
| `ZAPIT_CAP` | 500 | Arvet. |
| `--val-examples` | 180 | Rundt tall. Stratifisert, så neppe skadelig. |
| `VAL_FRAKSJON` / `TEST_FRAKSJON` | 0,15 / 0,15 | Konvensjon, ikke måling. |

**Den farligste i tabellen er `MAKS_OVERSAMPLE`.** Loggen fra
datasettbyggingen viste `sterk RSA 1 unike x20`. Ett bilde gjentatt tjue
ganger lærer modellen det bildet, ikke klassen — og det teller like mye i
tapet som tjue ekte eksempler. Bør ned til 5–8, men det er også et tall
uten måling, så det skal testes, ikke bare byttes.

---

## Feil i min egen kode, funnet i denne kjøringen

**Fartsmåleren var et kumulativt snitt.** `rate = elapsed / global_step`
ble skrevet ut som «s/steg». Da snittet viste 50 s/steg lå de faktiske
stegene på ~66, fordi 250 raske steg fra starten trakk snittet ned i
timevis. Nedbremsingen var usynlig i loggen, og ferdigtidspunktet jeg
oppga var feil. Rettet: farten måles nå over de siste fem stegene.

**Minneloggen viste bare allokert.** `max_memory_allocated` er et
høyvannsmerke og fanger ikke fragmentering. Nå logges `allokert/reservert`.

---

## Rutine framover

1. **Ingen nye parametre uten begrunnelse i denne fila.** Endres et tall,
   skrives årsaken inn samtidig — eller det havner i ANTATT-tabellen.
2. **Sjekk av kjøring hvert 15.–20. minutt**, ikke bare når noen spør.
   Det som leses: `s/steg` (stiger den?), `allokert/reservert` (spriker
   de?), og `val_tap` per kilde (går `report` ned?).
3. **Stopp ved to målinger uten forbedring.** `--early-stop 3` er satt,
   men jeg skal også se det selv og si fra.
4. **Ingen anslag på ferdigtid uten å oppgi hva de bygger på.**
