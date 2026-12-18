# ESP32-S3-WROOM overvåkingskamera (ESP-IDF 5.x)

Enkel overvåkingskameramodul for **Freenove ESP32-S3-WROOM CAM** (OV2640).
Kameraet kobler seg til et eksisterende Wi-Fi-nett i station-modus og serverer:

- en liten kontrollside på `http://<kamera-ip>/`
- live MJPEG-video på `http://<kamera-ip>:81/stream`
- stillbilde på `http://<kamera-ip>/capture`
- status som JSON på `http://<kamera-ip>/status`

Video og kontroll kjører på **to separate HTTP-servere** (port 81 og 80), slik
at stillbilde og status fortsatt svarer mens videostrømmen går.

## Maskinvare

| Funksjon | Antakelse |
| --- | --- |
| Kort | Freenove ESP32-S3-WROOM CAM |
| Modul | ESP32-S3-WROOM-1 N8R8 (8 MB flash, 8 MB octal PSRAM) |
| Kamera | OV2640 |
| Pinneoppsett | Se `main/camera_pins.h` |

> **Verifiser mot ditt kort.** Pinneoppsettet (`main/camera_pins.h`) og
> flash-/PSRAM-valgene (`sdkconfig.defaults`) er antakelser basert på
> Freenoves dokumentasjon for ESP32-S3-WROOM CAM. Et annet kort
> (XIAO ESP32S3 Sense, ESP32-S3-EYE, generisk) har andre pinner og må endres.
> Har modulen quad PSRAM eller annen flash-størrelse, juster via `menuconfig`.

Kameraet krever stabil 5 V-forsyning med nok strøm (minst ~500 mA, gjerne mer
ved hvitt lys). Ikke driv OV2640 fra en svak 3V3-kilde.

## Bygg og flash

Forutsetter installert **ESP-IDF 5.x** (`get_idf` / `. ./export.sh` kjørt).

```bash
cd esp32s3_surveillance_cam
idf.py set-target esp32s3
idf.py menuconfig          # sett Wi-Fi SSID/passord under "Overvåkingskamera-konfigurasjon"
idf.py build
idf.py -p /dev/ttyACM0 flash monitor
```

Erstatt `/dev/ttyACM0` med riktig port (Linux: `/dev/ttyACM0` eller
`/dev/ttyUSB0`, macOS: `/dev/cu.usbmodem*`, Windows: `COMx`).
Monitor kjører på 115200 baud (ESP-IDF standard).

Wi-Fi-credentials settes i `menuconfig` og lagres i `sdkconfig` (git-ignorert),
**ikke** i kildekoden.

## Bruk

1. Flash firmwaren og åpne `idf.py monitor`.
2. Noter IP-adressen fra loggen (`Tilkoblet. IP: …`).
3. Åpne `http://<ip>/` på en enhet på samme nett.
4. Video starter automatisk. Knappene styrer start/stopp av video og stillbilde.

Med PSRAM brukes VGA (640×480) og dobbel rammebuffer; uten PSRAM faller
firmwaren tilbake til QVGA (320×240). Bildefrekvensen avhenger av lys, JPEG-
kvalitet og Wi-Fi og er ikke garantert.

### Statuslys (onboard WS2812)

Den innebygde RGB-LED-en viser tilstand:

| Farge | Betydning |
| --- | --- |
| Blått blink | Kobler til / mistet Wi-Fi |
| Grønt (lyser) | Tilkoblet, servere oppe |
| Rødt (lyser) | Uopprettelig feil (kamera, Wi-Fi eller HTTP) |

> **ANTAKELSE:** GPIO48 er onboard WS2812 på Freenove ESP32-S3-WROOM CAM.
> Kloner og andre kort varierer – sjekk silketrykk/skjema. Endre GPIO, lysstyrke
> eller slå av lyset under «Overvåkingskamera-konfigurasjon» i `menuconfig`.

## Filer

| Fil | Ansvar |
| --- | --- |
| `main/main.c` | Oppstartssekvens: NVS → kamera → Wi-Fi → HTTP |
| `main/camera.c` / `.h` | OV2640-init, PSRAM-deteksjon, rammestørrelse |
| `main/camera_pins.h` | Pinneoppsett (Freenove ESP32-S3-WROOM) |
| `main/wifi_sta.c` / `.h` | Wi-Fi station med gjenoppkobling |
| `main/stream_server.c` / `.h` | MJPEG-stream, stillbilde, status, kontrollside |
| `main/status_led.c` / `.h` | Onboard WS2812 RGB-statuslys (RMT/led_strip) |
| `main/Kconfig.projbuild` | Wi-Fi-, JPEG- og statuslys-innstillinger (menuconfig) |
| `sdkconfig.defaults` | Mål, flash, PSRAM, CPU, partisjoner |
| `partitions.csv` | Partisjonstabell (3 MB factory-app) |

## Status / verifikasjon

- **Ikke bygget eller flashet** i dette miljøet — ESP-IDF-verktøykjeden er ikke
  tilgjengelig her. Koden er skrevet mot ESP-IDF 5.x og esp32-camera v2.x.
- Pinneoppsett, PSRAM-variant og strømforsyning må bekreftes på fysisk kort.
- Mangler ennå kontroll på fysisk utstyr: faktisk bilde, bildefrekvens og
  Wi-Fi-rekkevidde i tiltenkt miljø.

## Mulige utvidelser

- microSD-opptak (kortet har SD-spor).
- Enkel tilgangskontroll (token) hvis nettet ikke er fullt betrodd.

## Kilder

- [Espressif esp32-camera](https://github.com/espressif/esp32-camera)
- [ESP-IDF esp_http_server](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/protocols/esp_http_server.html)
- [Freenove ESP32-S3-WROOM eksempler](https://github.com/Freenove/Freenove_ESP32_S3_WROOM_Board)
