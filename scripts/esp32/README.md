# ESP32 Åpent WiFi-AP med Lagring

## Hva det gjør

- Starter ESP32 som et **åpent WiFi-aksesspunkt** (`ESP32-AP`, ingen passord)
- Tilbyr et **webgrensesnitt** på `http://192.168.4.1`
- Lagrer **nøkkel/verdi-par** i NVS-flash (overlever omstart)
- Viser **tilkoblede WiFi-klienter** (MAC-adresse)

## Krav

### Hardware
- ESP32 WROOM (eller annen ESP32-variant)
- USB-kabel til PC

### Software (Arduino IDE)
1. Legg til ESP32 board support:
   - `File → Preferences → Additional Board URLs`:
     `https://raw.githubusercontent.com/espressif/arduino-esp32/gh-pages/package_esp32_index.json`
2. `Tools → Board → Boards Manager` → søk `esp32` → installer

### Biblioteker (Library Manager)
| Bibliotek | Forfatter |
|---|---|
| ESPAsyncWebServer | me-no-dev |
| AsyncTCP | me-no-dev |
| ArduinoJson | Benoit Blanchon |

> `ESPAsyncWebServer` og `AsyncTCP` må lastes ned manuelt fra GitHub
> og legges i Arduino/libraries-mappen siden de ikke er i Library Manager.

## Oppsett

```
Tools → Board       → ESP32 Dev Module
Tools → Port        → (velg riktig COM-port)
Tools → Upload Speed→ 921600
```

Last opp og åpne Serial Monitor (115200 baud) for å se IP-adressen.

## API-endepunkter

| Metode | URL | Beskrivelse |
|---|---|---|
| GET | `/` | Webgrensesnitt |
| GET | `/api/get?key=xxx` | Les én verdi |
| GET | `/api/get-all` | Alle lagrede verdier (JSON) |
| POST | `/api/set` | Lagre `{"key":"x","value":"y"}` |
| POST | `/api/delete` | Slett `{"key":"x"}` |
| GET | `/api/clients` | Tilkoblede WiFi-klienter |

## Tilpasninger

Endre disse linjene øverst i `.ino`-filen:

```cpp
const char* AP_SSID     = "ESP32-AP";   // Bytt navn på nettverket
const char* AP_PASSWORD = "";           // Tom = åpent. Legg til passord om ønsket
const int   MAX_CLIENTS = 10;           // Maks antall tilkoblede
```
