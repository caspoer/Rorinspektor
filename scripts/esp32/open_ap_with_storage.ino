/*
 * ESP32 Åpent WiFi-aksesspunkt med lagring (SPIFFS + Preferences)
 *
 * Kobling:
 *   - Ingen ekstern hardware nødvendig
 *   - Koble til via WiFi: "ESP32-AP" (åpent, ingen passord)
 *   - Åpne nettleser: http://192.168.4.1
 *
 * Biblioteker som kreves (Arduino Library Manager):
 *   - ESPAsyncWebServer  (me-no-dev)
 *   - AsyncTCP           (me-no-dev)
 *   Begge finnes på GitHub: https://github.com/me-no-dev/
 *
 * Board: "ESP32 Dev Module" i Arduino IDE
 */

#include <WiFi.h>
#include <ESPAsyncWebServer.h>
#include <Preferences.h>
#include <SPIFFS.h>
#include <ArduinoJson.h>   // Installer via Library Manager: "ArduinoJson" av Benoit Blanchon

// ── Konfigurasjon ──────────────────────────────────────────────────────────────
const char* AP_SSID     = "ESP32-AP";   // Navn på WiFi-nettverket
const char* AP_PASSWORD = "";           // Tom streng = åpent nettverk (ingen passord)
const IPAddress AP_IP(192, 168, 4, 1);
const IPAddress AP_GATEWAY(192, 168, 4, 1);
const IPAddress AP_SUBNET(255, 255, 255, 0);
const int       MAX_CLIENTS = 10;       // Maks antall tilkoblede enheter
// ──────────────────────────────────────────────────────────────────────────────

AsyncWebServer server(80);
Preferences    prefs;

// ── Hjelpefunksjoner: Preferences (nøkkel/verdi-lagring i NVS-flash) ──────────

String readPref(const String& key) {
    prefs.begin("storage", true);
    String val = prefs.getString(key.c_str(), "");
    prefs.end();
    return val;
}

void writePref(const String& key, const String& value) {
    prefs.begin("storage", false);
    prefs.putString(key.c_str(), value.c_str());
    prefs.end();
}

void deletePref(const String& key) {
    prefs.begin("storage", false);
    prefs.remove(key.c_str());
    prefs.end();
}

// Returnerer alle lagrede nøkler som JSON-array
String getAllPrefsJson() {
    prefs.begin("storage", true);
    JsonDocument doc;
    JsonArray arr = doc.to<JsonArray>();

    // Preferences har ikke innebygd iterasjon — vi lagrer en egen nøkkelliste
    String keyList = prefs.getString("__keys__", "");
    prefs.end();

    if (keyList.length() > 0) {
        int start = 0;
        while (start < (int)keyList.length()) {
            int end = keyList.indexOf(',', start);
            if (end == -1) end = keyList.length();
            String k = keyList.substring(start, end);
            if (k.length() > 0) {
                JsonObject obj = arr.add<JsonObject>();
                obj["key"]   = k;
                obj["value"] = readPref(k);
            }
            start = end + 1;
        }
    }

    String out;
    serializeJson(doc, out);
    return out;
}

void addKeyToList(const String& key) {
    prefs.begin("storage", false);
    String existing = prefs.getString("__keys__", "");
    if (existing.indexOf(key) == -1) {
        if (existing.length() > 0) existing += ",";
        existing += key;
        prefs.putString("__keys__", existing.c_str());
    }
    prefs.end();
}

void removeKeyFromList(const String& key) {
    prefs.begin("storage", false);
    String existing = prefs.getString("__keys__", "");
    String updated  = "";
    int start = 0;
    while (start < (int)existing.length()) {
        int end = existing.indexOf(',', start);
        if (end == -1) end = existing.length();
        String k = existing.substring(start, end);
        if (k != key && k.length() > 0) {
            if (updated.length() > 0) updated += ",";
            updated += k;
        }
        start = end + 1;
    }
    prefs.putString("__keys__", updated.c_str());
    prefs.end();
}

// ── HTML-grensesnitt ───────────────────────────────────────────────────────────

const char INDEX_HTML[] PROGMEM = R"rawliteral(
<!DOCTYPE html>
<html lang="no">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>ESP32 Lagring</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body { font-family: monospace; background: #111; color: #0f0; padding: 20px; }
    h1 { color: #0ff; margin-bottom: 20px; font-size: 1.4em; }
    h2 { color: #0cf; margin: 20px 0 10px; font-size: 1em; }
    input, textarea {
      background: #222; color: #0f0; border: 1px solid #0f0;
      padding: 8px; width: 100%; margin-bottom: 8px; font-family: monospace;
    }
    button {
      background: #0f0; color: #000; border: none; padding: 8px 16px;
      cursor: pointer; font-family: monospace; font-weight: bold; margin-right: 4px;
    }
    button.red  { background: #f00; color: #fff; }
    button.blue { background: #0cf; color: #000; }
    #entries { margin-top: 16px; }
    .entry {
      background: #1a1a1a; border: 1px solid #333; padding: 10px;
      margin-bottom: 6px; display: flex; justify-content: space-between; align-items: center;
    }
    .entry-text { word-break: break-all; flex: 1; }
    .key-label  { color: #0cf; }
    .val-label  { color: #fff; margin-left: 8px; }
    #status     { color: #ff0; margin-top: 10px; min-height: 20px; }
    #clients    { margin-top: 6px; }
    .client     { background: #1a1a1a; border: 1px solid #333; padding: 8px; margin-bottom: 4px; }
  </style>
</head>
<body>
  <h1>ESP32 Aksesspunkt &amp; Lagring</h1>

  <h2>Lagre data (Nøkkel / Verdi)</h2>
  <input id="iKey"   type="text"     placeholder="Nøkkel (f.eks. 'ssid')" />
  <input id="iVal"   type="text"     placeholder="Verdi" />
  <button onclick="saveEntry()">Lagre</button>

  <h2>Lagrede oppføringer</h2>
  <button class="blue" onclick="loadEntries()">Oppdater liste</button>
  <div id="entries">Laster...</div>
  <div id="status"></div>

  <h2>Tilkoblede enheter</h2>
  <button class="blue" onclick="loadClients()">Oppdater</button>
  <div id="clients">Laster...</div>

<script>
  async function saveEntry() {
    const k = document.getElementById('iKey').value.trim();
    const v = document.getElementById('iVal').value.trim();
    if (!k) { setStatus('Nøkkel kan ikke være tom'); return; }
    const r = await fetch('/api/set', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ key: k, value: v })
    });
    const j = await r.json();
    setStatus(j.ok ? 'Lagret: ' + k : 'Feil: ' + j.error);
    loadEntries();
  }

  async function deleteEntry(key) {
    const r = await fetch('/api/delete', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ key })
    });
    const j = await r.json();
    setStatus(j.ok ? 'Slettet: ' + key : 'Feil: ' + j.error);
    loadEntries();
  }

  async function loadEntries() {
    const r = await fetch('/api/get-all');
    const arr = await r.json();
    const div = document.getElementById('entries');
    if (!arr.length) { div.innerHTML = '<em style="color:#555">Ingen oppføringer</em>'; return; }
    div.innerHTML = arr.map(e =>
      `<div class="entry">
         <div class="entry-text">
           <span class="key-label">${esc(e.key)}</span>
           <span class="val-label">${esc(e.value)}</span>
         </div>
         <button class="red" onclick="deleteEntry('${esc(e.key)}')">Slett</button>
       </div>`
    ).join('');
  }

  async function loadClients() {
    const r = await fetch('/api/clients');
    const arr = await r.json();
    const div = document.getElementById('clients');
    if (!arr.length) { div.innerHTML = '<em style="color:#555">Ingen tilkoblede enheter</em>'; return; }
    div.innerHTML = arr.map(c =>
      `<div class="client">MAC: ${c.mac} &nbsp; IP: ${c.ip}</div>`
    ).join('');
  }

  function setStatus(msg) { document.getElementById('status').textContent = msg; }
  function esc(s) { return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;'); }

  loadEntries();
  loadClients();
</script>
</body>
</html>
)rawliteral";

// ── Ruter ──────────────────────────────────────────────────────────────────────

void setupRoutes() {
    // Forside
    server.on("/", HTTP_GET, [](AsyncWebServerRequest* req) {
        req->send_P(200, "text/html", INDEX_HTML);
    });

    // GET /api/get?key=xxx
    server.on("/api/get", HTTP_GET, [](AsyncWebServerRequest* req) {
        if (!req->hasParam("key")) {
            req->send(400, "application/json", "{\"error\":\"mangler key\"}");
            return;
        }
        String key = req->getParam("key")->value();
        String val = readPref(key);
        req->send(200, "application/json",
            "{\"key\":\"" + key + "\",\"value\":\"" + val + "\"}");
    });

    // GET /api/get-all
    server.on("/api/get-all", HTTP_GET, [](AsyncWebServerRequest* req) {
        req->send(200, "application/json", getAllPrefsJson());
    });

    // POST /api/set  { "key": "...", "value": "..." }
    server.on("/api/set", HTTP_POST,
        [](AsyncWebServerRequest* req) {},
        nullptr,
        [](AsyncWebServerRequest* req, uint8_t* data, size_t len, size_t, size_t) {
            JsonDocument doc;
            DeserializationError err = deserializeJson(doc, data, len);
            if (err || !doc["key"].is<String>()) {
                req->send(400, "application/json", "{\"ok\":false,\"error\":\"ugyldig JSON\"}");
                return;
            }
            String key = doc["key"].as<String>();
            String val = doc["value"].as<String>();
            addKeyToList(key);
            writePref(key, val);
            req->send(200, "application/json", "{\"ok\":true}");
        }
    );

    // POST /api/delete  { "key": "..." }
    server.on("/api/delete", HTTP_POST,
        [](AsyncWebServerRequest* req) {},
        nullptr,
        [](AsyncWebServerRequest* req, uint8_t* data, size_t len, size_t, size_t) {
            JsonDocument doc;
            DeserializationError err = deserializeJson(doc, data, len);
            if (err || !doc["key"].is<String>()) {
                req->send(400, "application/json", "{\"ok\":false,\"error\":\"ugyldig JSON\"}");
                return;
            }
            String key = doc["key"].as<String>();
            removeKeyFromList(key);
            deletePref(key);
            req->send(200, "application/json", "{\"ok\":true}");
        }
    );

    // GET /api/clients — liste tilkoblede WiFi-klienter
    server.on("/api/clients", HTTP_GET, [](AsyncWebServerRequest* req) {
        wifi_sta_list_t stationList;
        esp_wifi_ap_get_sta_list(&stationList);

        JsonDocument doc;
        JsonArray arr = doc.to<JsonArray>();
        for (int i = 0; i < stationList.num; i++) {
            char mac[18];
            snprintf(mac, sizeof(mac), "%02X:%02X:%02X:%02X:%02X:%02X",
                stationList.sta[i].mac[0], stationList.sta[i].mac[1],
                stationList.sta[i].mac[2], stationList.sta[i].mac[3],
                stationList.sta[i].mac[4], stationList.sta[i].mac[5]);
            JsonObject obj = arr.add<JsonObject>();
            obj["mac"] = mac;
            obj["ip"]  = "—";  // IP krever DHCP-tabell-oppslag (tcpip_adapter)
        }

        String out;
        serializeJson(doc, out);
        req->send(200, "application/json", out);
    });

    server.onNotFound([](AsyncWebServerRequest* req) {
        req->send(404, "text/plain", "Ikke funnet");
    });
}

// ── Setup & Loop ───────────────────────────────────────────────────────────────

void setup() {
    Serial.begin(115200);
    delay(500);

    // Start SPIFFS (valgfritt — brukes ikke aktivt her, men klar for fillagring)
    if (!SPIFFS.begin(true)) {
        Serial.println("[SPIFFS] Formatering feilet, fortsetter uten");
    }

    // Konfigurer aksesspunkt
    WiFi.mode(WIFI_AP);
    WiFi.softAPConfig(AP_IP, AP_GATEWAY, AP_SUBNET);
    WiFi.softAP(AP_SSID, AP_PASSWORD, 1, false, MAX_CLIENTS);

    Serial.println("\n=== ESP32 Åpent AP ===");
    Serial.print("SSID : "); Serial.println(AP_SSID);
    Serial.print("IP   : "); Serial.println(WiFi.softAPIP());
    Serial.println("Åpne http://192.168.4.1 i nettleser");

    setupRoutes();
    server.begin();
    Serial.println("Webserver startet på port 80");
}

void loop() {
    // Alt håndteres asynkront av ESPAsyncWebServer
    delay(1000);

    // Skriv antall tilkoblede klienter til Serial hvert minutt
    static unsigned long last = 0;
    if (millis() - last > 60000) {
        last = millis();
        Serial.printf("[AP] Tilkoblede klienter: %d\n", WiFi.softAPgetStationNum());
    }
}
