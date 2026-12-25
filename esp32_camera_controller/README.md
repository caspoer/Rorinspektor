# ESP32 hovedstyrer og AI-Thinker ESP32-CAM

**Ny kabelversjon:** Se [KABEL_LES_MEG.md](KABEL_LES_MEG.md) og sketchene
`HovedstyrerKabel` / `KameraKabel` for kamera → UART-kabel → Dev-kort → nettside.
Resten av denne filen beskriver den opprinnelige Wi-Fi-versjonen.

To separate Arduino-sketcher. Hovedstyrer oppretter Wi-Fi og kontrollside;
kameraet leverer MJPEG-video og styrer det innebygde hvite lyset på GPIO4.
Video går direkte fra kamera til nettleser over hovedstyrerens Wi-Fi.
Hovedstyreren videresender lyskommandoer og følger kameraets registrering.

## Forutsetninger

- Hovedstyrer: vanlig ESP32-utviklingskort, foreløpig antatt ESP32 Dev Module.
- Kamera: AI-Thinker ESP32-CAM med OV2640; ikke ESP32-S3.
- Arduino ESP32-kjerne 3.x. WiFi, WebServer, HTTPClient og esp_camera følger kjernen.
- Ingen motorer, LoRa, microSD eller opptak i denne versjonen.
- Én aktiv videovisning. Status betyr nylig kontakt fra kamerafirmwaren, ikke garanti for hvert videobilde.
- Et lokalt, betrodd Wi-Fi-nettverk. Alle på dette nettverket kan bruke kamera og lys;
  ingen separat brukerinnlogging eller TLS. Kopier `secrets.h.example` til `secrets.h` i begge sketch-mappene og sett samme WIFI_PASSWORD.

## Last opp

1. Åpne `Hovedstyrer/Hovedstyrer.ino` i Arduino IDE.
2. Velg korrekt ESP32-kort; for et vanlig generisk ESP32-kort: **ESP32 Dev Module**.
3. Velg porten til hovedstyreren og bruk **Upload / Ctrl+U**.
4. Åpne `Kamera/Kamera.ino` i et annet IDE-vindu.
5. Velg **AI Thinker ESP32-CAM**. Bruk kortets standard partisjon og PSRAM-innstillinger.
6. Velg porten til kameraets USB-adapter og **Upload / Ctrl+U**.
   Begynn gjerne med Upload Speed 115200.
7. Bruk Serial Monitor på 115200 for oppstartsstatus på begge kortene.

OpenOCD/Start Debugging trengs ikke. COM3 er bare riktig dersom det aktuelle kortets
adapter faktisk bruker COM3. To kort kan ha forskjellige porter.

### Kamera med separat USB–UART-adapter

| Adapter / forsyning | ESP32-CAM |
| --- | --- |
| TX, 3,3 V logikknivå | U0R / GPIO3 |
| RX, 3,3 V logikknivå | U0T / GPIO1 |
| GND | GND |
| Stabil regulert 5 V forsyning | 5V |

Bruk en forsyning med tilstrekkelig kapasitet, for eksempel 5 V / 1 A til kameraet.
5 V gjelder strømforsyningen; UART-signalene må ha 3,3 V logikknivå.
Ved separat strømforsyning kobles jord felles med adapteren. Ikke koble sammen
utgangene fra to separate 5 V-forsyninger. Koble om med strømmen avslått.

For manuell opplastingsmodus: koble GPIO0 til GND, tilfør strøm eller trykk RST,
og last opp. Hvis IDE blir stående på Connecting, trykk RST mens GPIO0 fortsatt
er koblet til GND. Etter opplastingen: fjern forbindelsen GPIO0–GND og trykk RST.
GPIO0 brukes som kameraklokke under normal drift og må være fri.
Med ESP32-CAM-MB brukes basens USB og dens knapp-/opplastingsprosedyre.

Kortene kommuniserer trådløst; ingen signalkabler mellom hovedstyrer og kamera
er nødvendige. Begge må ha egen egnet strømtilførsel, eventuelt fra samme
dimensjonerte forsyning. Ikke driv kameraet fra hovedkortets 3V3-pin.

## Bruk

1. Start hovedstyreren og kameraet.
2. Koble mobil eller PC til Wi-Fi-nettverket med `WIFI_NAME` og `WIFI_PASSWORD` fra `secrets.h`.
3. Bli på nettverket selv om telefonen melder «ingen internett».
4. Åpne **http://192.168.4.1** (HTTP).
5. Vent på «Kamera tilkoblet». Video starter automatisk.
6. Bruk «Lys i 10 sekunder» og «Slå av lys». Lyset slås også av ved Wi-Fi-brudd.
   Tidsgrensen sjekkes i løkken og kan forsinkes noe av nettverkskall.

Kameraet sender registrering hvert 5. sekund. Etter 15 sekunder uten registrering
viser hovedstyreren kameraet som frakoblet. Kameraet forsøker å koble til igjen.
Med PSRAM brukes VGA (640×480), ellers QVGA (320×240). Bildefrekvens avhenger av
lys og Wi-Fi; den er ikke garantert. Wi-Fi-rekkevidde må prøves i faktisk rørmiljø.

## Kontroll på fysisk utstyr (må utføres etter opplasting)

- Bekreft bilde og lyskommando mens video går.
- Stopp og start video på siden.
- Koble fra kameraets strøm: status skal bli frakoblet innen ca. 15–18 sekunder.
- Koble til igjen: kamera og bilde skal komme tilbake.
- Start hovedstyreren på nytt: kameraet skal koble til på nytt.
- Bekreft at lyset slukkes automatisk etter omtrent 10 sekunder.

## Utført verifikasjon 7. september 2026

Begge sketchene kompilerte uten feil med Arduino ESP32-kjerne 3.3.11:

| Sketch / kort-ID | Programplass | Globale variabler |
| --- | --- | --- |
| Hovedstyrer / esp32:esp32:esp32 | 956 464 byte (72 %) | 48 448 byte (14 %) |
| Kamera / esp32:esp32:esp32cam | 1 084 889 byte (34 %) | 60 376 byte (18 %) |

Nettsidens JavaScript bestod syntakskontroll med Node.js. Tester med simulert
HTTP-API bestod for start/stopp av videovisning, frakoblet kamera, gjenoppkobling,
tap av hovedstyrer og feilmelding ved mislykket lyskommando. Dette tester sidens
tilstandshåndtering, ikke ekte video eller radiokommunikasjon.
Ingen firmware ble lastet opp, og fysisk kamera, lys og strømforsyning er ikke testet.

## Kilder

- [Espressifs kamerakonfigurasjon og eksempel](https://github.com/espressif/arduino-esp32/tree/master/libraries/ESP32/examples/Camera/CameraWebServer)
- [Espressifs Wi-Fi-API](https://docs.espressif.com/projects/arduino-esp32/en/latest/api/wifi.html)
- [ESP32 bootloader-modus](https://docs.espressif.com/projects/esptool/en/latest/esp32/advanced-topics/boot-mode-selection.html)
