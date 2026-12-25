# Kamera med kabel gjennom ESP32 Dev-kortet

Dette er UART-versjonen for brukerens kabel på inntil 30 cm.

**AI-Thinker ESP32-CAM → UART-kabel → ESP32 Dev → Wi-Fi → nettleser.**

Kameraet bruker ikke Wi-Fi. Dev-kortet mottar JPEG-bilder i RAM og leverer dem fra
sin egen `/frame`-adresse. Kontrollsiden henter bilder etter hverandre og viser
løpende bildeoppdatering. Dette er ikke den tidligere MJPEG-strømmen eller en
garantert 25/30 fps videoløsning.

## Sketchene som skal lastes opp

| Kort | Åpne i Arduino IDE | Kortvalg |
| --- | --- | --- |
| Hovedstyrer | `HovedstyrerKabel/HovedstyrerKabel.ino` | ESP32 Dev Module, for et vanlig ESP32-WROOM Dev-kort |
| Kamera | `KameraKabel/KameraKabel.ino` | AI Thinker ESP32-CAM |

`CameraLink.h` må følge med i hver sketch-mappe. Filene er identiske.
**Last opp begge de nye sketchene.** De gamle `Hovedstyrer`- og `Kamera`-mappene
inneholder fortsatt den opprinnelige Wi-Fi-versjonen og bruker en annen forbindelse.

## Kobling – slå av strømmen mens du kobler

| ESP32 Dev | AI-Thinker ESP32-CAM | Funksjon |
| --- | --- | --- |
| GPIO17 / TX2 | GPIO13 | Kommandoer fra Dev til kamera |
| GPIO16 / RX2 | GPIO14 | Kamerabilder og svar til Dev |
| GND | GND | Felles signalreferanse |

Dette er **UART**, ikke SDA/SCL eller I²C. Ikke koble til I²C-pull-up-motstander.
Signalene er 3,3 V. Ikke legg 5 V på GPIO-pinnene. Hold kablene korte, inntil
30 cm i dette oppsettet, og unna støyende motorledninger. Den faktiske stabiliteten
må testes. Lengre kabel krever en ny vurdering av overføringsmåte og elektronikk.

GPIO16/17 på hovedkortet forutsettes ledige. Dette pinnevalget gjelder ikke uten
videre for WROVER-kort hvor pinnene kan være brukt av PSRAM. GPIO13/14 på kameraet
brukes av microSD-grensesnittet; **ikke bruk microSD i denne løsningen**.
Kameraets innebygde hvite lys bruker GPIO4.

### Strøm og USB-programmering

- Begge kort må ha egnet strømtilførsel. Kameraet forsynes på 5V-inngangen fra en
  stabil regulert forsyning med tilstrekkelig kapasitet, eksempelvis 5 V / 1 A.
- Ikke driv kameraet fra hovedkortets 3V3-utgang.
- Ved separate forsyninger kobles GND sammen. Ikke koble sammen to separate
  5 V-utganger. USB og ekstern 5 V må håndteres etter det aktuelle kortets oppsett.
- Kameraets U0R/U0T er fortsatt til USB–UART-adapteren ved programmering;
  forbindelsen mellom kortene bruker GPIO13/14, ikke U0R/U0T.
- Med separat USB–UART-adapter på ESP32-CAM: TX (3,3 V logikk) til U0R,
  RX til U0T og GND til GND. Koble GPIO0 til GND og trykk RST før opplasting.
  Etter opplasting fjernes GPIO0–GND, og kameraet resettes.
- Bruk vanlig **Upload / Ctrl+U**, ikke Start Debugging. Velg porten til kortet
  du programmerer. Serieoverføring mellom kortene bruker 460800 baud; dette er
  uavhengig av IDEs Upload Speed og Serial Monitor på 115200.

## Bruk

1. Kopier `HovedstyrerKabel/secrets.h.example` til `HovedstyrerKabel/secrets.h` og sett
   `WIFI_NAME` og et eget `WIFI_PASSWORD`. `secrets.h` er i `.gitignore` og skal ikke i git.
   Last deretter opp de nye sketchene til begge kort og koble som tabellen viser.
2. Start begge kortene. Kameraets Serial Monitor skal vise «KABLET kamera».
3. Koble mobil/PC til Wi-Fi-nettverket med navnet og passordet fra `HovedstyrerKabel/secrets.h`.
4. Åpne **http://192.168.4.1**. Last siden på nytt hvis du har den gamle siden åpen.
5. Siden skal vise «Kamera via kabel» og bilder på 320 × 240 piksler.
6. Bruk Start/Stopp og lysknappene. Kameralyset slukkes automatisk etter omtrent
   10 sekunder. En pågående bildeoverføring kan forsinke dette noe.

Wi-Fi-passordet settes bare i `HovedstyrerKabel/secrets.h`. Kameraet trenger ikke
Wi-Fi-passord. Nettverket er ment for betrodde brukere; alle tilkoblede kan se
bilder og styre lyset. Det er ikke separat innlogging eller TLS.

## Kapasitet og feilhåndtering

- QVGA JPEG (320 × 240), kvalitet 18, høyst 48 KiB per bilde.
- UART: 460800 baud, 8N1. Maksimal nyttelast på ledningen er teoretisk 46080
  byte/s før protokoll- og programoverhead. Et 15 KiB bilde bruker derfor minst
  ca. 0,33 sekunder på kabelen alene. Opptak, nettleservisning og pauser kommer i tillegg.
- Lav bildefrekvens forventes. Skisseinnstillingene er en første funksjonell
  prototype, ikke en garanti om videoflyt eller en målt bildefrekvens.
- Ett bilde og én UART-transaksjon om gangen. Bruk én nettleservisning.
- CRC32 beskytter både kommandofelt og nyttelast. Lengdegrense og sekvensnummer
  kontrolleres før data brukes. Feil gir ny forespørsel ved neste oppdatering.
- `/status` på Dev-kortet viser UART-status, mottatte bilder og overføringsfeil.
- Stopp av video stanser nye bildeforespørsler etter den som allerede pågår.
  Lyskommandoer kan vente til en pågående bildeoverføring er ferdig.
- Ingen bilder lagres. Kamerainitialiseringsfeil krever kontroll av strøm,
  kamerakabel og kortvalg, fulgt av reset.

## Fysisk kontroll etter opplasting

1. Bekreft bilde fra Dev-kortets `/frame`; kameraet skal ikke ha Wi-Fi-adresse.
2. Prøv lys på/av mens bildene oppdateres.
3. Stopp/start visningen, og bekreft automatisk slukking av lyset.
4. Slå av begge kort, koble fra datakabelen, og start igjen: siden skal melde
   at den ikke får bilder. Slå av før du kobler til igjen; start og bekreft gjenoppretting.
5. La løsningen kjøre og kontroller `/status` for gjentatte overføringsfeil.

## Verifikasjon 7. september 2026

Kompilering med ESP32-kjerne 3.3.11 bestod for begge sketchene:

| Sketch | Kort-ID | Programplass | Globale variabler |
| --- | --- | --- | --- |
| HovedstyrerKabel | esp32:esp32:esp32 | 925 580 byte (70 %) | 47 056 byte (14 %) |
| KameraKabel | esp32:esp32:esp32cam | 372 909 byte (11 %) | 34 100 byte (10 %) |

Hovedstyrerens kamerabuffer på 48 KiB og UART-buffere allokeres under kjøring og
kommer i tillegg til kompilatorens oppgitte globale variabler.

`node --test tests/uart-ui.test.cjs` bestod: 4 tester, 0 feil. Testene kontrollerer
at protokollfilene er identiske, at siden henter bilder fra Dev-kortets adresse,
at gamle bilde-URL-er frigjøres, at visningen gjenopprettes etter feil, at stopp
forkaster et pågående bilde, og at mislykkede lyskommandoer vises til brukeren.
HTTP-responsene er simulert. CRC-protokollen, elektrisk UART-forbindelse, kamera,
lys, faktisk bildefrekvens og RAM under drift er ikke verifisert på fysisk utstyr.
Ingen firmware er lastet opp av Codex.

## Kilder

- [Espressifs UART-API](https://docs.espressif.com/projects/arduino-esp32/en/latest/api/serial.html)
- [Espressifs kameradriver](https://github.com/espressif/esp32-camera)
- [AI-Thinker-kamerapinner](https://github.com/espressif/arduino-esp32/blob/master/libraries/ESP32/examples/Camera/CameraWebServer/camera_pins.h)
