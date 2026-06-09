/*
 * ESP32 Åpent WiFi-AP med lagring
 * Bruker KUN innebygde ESP32-biblioteker — ingen ekstra installasjon nødvendig.
 *
 * Koble til WiFi "ESP32-AP" (åpent, ingen passord)
 * Åpne nettleser: http://192.168.4.1
 *
 * Board: ESP32 Dev Module
 */

#include <WiFi.h>
#include <WebServer.h>
#include <Preferences.h>
#include <esp_wifi.h>

// ── Konfigurasjon ──────────────────────────────────────────────────────────────
const char* AP_SSID     = "ESP32-AP";
const char* AP_PASSWORD = "";           // Tom = åpent nettverk
const int   MAX_CLIENTS = 10;
// ──────────────────────────────────────────────────────────────────────────────

WebServer   server(80);
Preferences prefs;

// ── Lagringsfunksjoner ─────────────────────────────────────────────────────────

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

void addKeyToList(const String& key) {
    prefs.begin("storage", false);
    String existing = prefs.getString("__keys__", "");
    if (existing.indexOf("|" + key + "|") == -1) {
        existing += "|" + key + "|";
        prefs.putString("__keys__", existing.c_str());
    }
    prefs.end();
}

void removeKeyFromList(const String& key) {
    prefs.begin("storage", false);
    String existing = prefs.getString("__keys__", "");
    existing.replace("|" + key + "|", "");
    prefs.putString("__keys__", existing.c_str());
    prefs.end();
}

String getAllKeysJson() {
    prefs.begin("storage", true);
    String keyList = prefs.getString("__keys__", "");
    prefs.end();

    String json = "[";
    bool first = true;
    int start = 0;
    while (start < (int)keyList.length()) {
        int s = keyList.indexOf('|', start);
        if (s == -1) break;
        int e = keyList.indexOf('|', s + 1);
        if (e == -1) break;
        String k = keyList.substring(s + 1, e);
        if (k.length() > 0) {
            String v = readPref(k);
            if (!first) json += ",";
            json += "{\"key\":\"" + k + "\",\"value\":\"" + v + "\"}";
            first = false;
        }
        start = e + 1;
    }
    json += "]";
    return json;
}

// ── HTML ───────────────────────────────────────────────────────────────────────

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
    input {
      background: #222; color: #0f0; border: 1px solid #0f0;
      padding: 8px; width: 100%; margin-bottom: 8px; font-family: monospace;
    }
    button {
      background: #0f0; color: #000; border: none; padding: 8px 16px;
      cursor: pointer; font-family: monospace; font-weight: bold; margin-right: 4px;
    }
    button.red  { background: #f00; color: #fff; }
    button.blue { background: #0cf; color: #000; }
    .entry {
      background: #1a1a1a; border: 1px solid #333; padding: 10px;
      margin-bottom: 6px; display: flex; justify-content: space-between; align-items: center;
    }
    .entry-text { flex: 1; word-break: break-all; }
    .k { color: #0cf; }
    .v { color: #fff; margin-left: 8px; }
    #status { color: #ff0; margin-top: 10px; min-height: 20px; }
    .client { background: #1a1a1a; border: 1px solid #333; padding: 8px; margin-bottom: 4px; }
  </style>
</head>
<body>
  <h1>ESP32 Aksesspunkt &amp; Lagring</h1>

  <h2>Lagre data</h2>
  <input id="iKey" type="text" placeholder="Nøkkel (f.eks. 'ssid')" />
  <input id="iVal" type="text" placeholder="Verdi" />
  <button onclick="save()">Lagre</button>

  <h2>Lagrede oppføringer</h2>
  <button class="blue" onclick="load()">Oppdater</button>
  <div id="entries" style="margin-top:10px">Laster...</div>
  <div id="status"></div>

  <h2>Tilkoblede enheter</h2>
  <button class="blue" onclick="loadClients()">Oppdater</button>
  <div id="clients" style="margin-top:10px">Laster...</div>

<script>
  async function save() {
    const k = document.getElementById('iKey').value.trim();
    const v = document.getElementById('iVal').value.trim();
    if (!k) { setStatus('Nøkkel kan ikke være tom'); return; }
    const r = await fetch('/api/set?key=' + encodeURIComponent(k) + '&value=' + encodeURIComponent(v));
    const t = await r.text();
    setStatus(t === 'ok' ? 'Lagret: ' + k : 'Feil');
    load();
  }

  async function del(key) {
    await fetch('/api/delete?key=' + encodeURIComponent(key));
    setStatus('Slettet: ' + key);
    load();
  }

  async function load() {
    const r = await fetch('/api/get-all');
    const arr = await r.json();
    const div = document.getElementById('entries');
    if (!arr.length) { div.innerHTML = '<em style="color:#555">Ingen oppføringer</em>'; return; }
    div.innerHTML = arr.map(e =>
      `<div class="entry">
         <div class="entry-text"><span class="k">${esc(e.key)}</span><span class="v">${esc(e.value)}</span></div>
         <button class="red" onclick="del('${esc(e.key)}')">Slett</button>
       </div>`
    ).join('');
  }

  async function loadClients() {
    const r = await fetch('/api/clients');
    const arr = await r.json();
    const div = document.getElementById('clients');
    if (!arr.length) { div.innerHTML = '<em style="color:#555">Ingen tilkoblede enheter</em>'; return; }
    div.innerHTML = arr.map(c => `<div class="client">MAC: ${c.mac}</div>`).join('');
  }

  function setStatus(m) { document.getElementById('status').textContent = m; }
  function esc(s) { return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;'); }

  load();
  loadClients();
</script>
</body>
</html>
)rawliteral";

// ── Ruter ──────────────────────────────────────────────────────────────────────

void handleRoot() {
    server.send_P(200, "text/html", INDEX_HTML);
}

void handleSet() {
    if (!server.hasArg("key") || !server.hasArg("value")) {
        server.send(400, "text/plain", "mangler key eller value");
        return;
    }
    String key = server.arg("key");
    String val = server.arg("value");
    addKeyToList(key);
    writePref(key, val);
    server.send(200, "text/plain", "ok");
}

void handleGetAll() {
    server.send(200, "application/json", getAllKeysJson());
}

void handleGet() {
    if (!server.hasArg("key")) {
        server.send(400, "text/plain", "mangler key");
        return;
    }
    String key = server.arg("key");
    String val = readPref(key);
    server.send(200, "application/json",
        "{\"key\":\"" + key + "\",\"value\":\"" + val + "\"}");
}

void handleDelete() {
    if (!server.hasArg("key")) {
        server.send(400, "text/plain", "mangler key");
        return;
    }
    String key = server.arg("key");
    removeKeyFromList(key);
    deletePref(key);
    server.send(200, "text/plain", "ok");
}

void handleClients() {
    wifi_sta_list_t stationList;
    esp_wifi_ap_get_sta_list(&stationList);

    String json = "[";
    for (int i = 0; i < stationList.num; i++) {
        char mac[18];
        snprintf(mac, sizeof(mac), "%02X:%02X:%02X:%02X:%02X:%02X",
            stationList.sta[i].mac[0], stationList.sta[i].mac[1],
            stationList.sta[i].mac[2], stationList.sta[i].mac[3],
            stationList.sta[i].mac[4], stationList.sta[i].mac[5]);
        if (i > 0) json += ",";
        json += "{\"mac\":\"";
        json += mac;
        json += "\"}";
    }
    json += "]";
    server.send(200, "application/json", json);
}

// ── Setup & Loop ───────────────────────────────────────────────────────────────

void setup() {
    Serial.begin(115200);
    delay(500);

    WiFi.mode(WIFI_AP);
    WiFi.softAP(AP_SSID, AP_PASSWORD, 1, false, MAX_CLIENTS);

    Serial.println("\n=== ESP32 Åpent AP ===");
    Serial.print("SSID : "); Serial.println(AP_SSID);
    Serial.print("IP   : "); Serial.println(WiFi.softAPIP());
    Serial.println("Åpne http://192.168.4.1 i nettleser");

    server.on("/",            handleRoot);
    server.on("/api/set",     handleSet);
    server.on("/api/get",     handleGet);
    server.on("/api/get-all", handleGetAll);
    server.on("/api/delete",  handleDelete);
    server.on("/api/clients", handleClients);
    server.onNotFound([]() { server.send(404, "text/plain", "Ikke funnet"); });

    server.begin();
    Serial.println("Webserver startet på port 80");
}

void loop() {
    server.handleClient();

    static unsigned long last = 0;
    if (millis() - last > 60000) {
        last = millis();
        Serial.printf("[AP] Tilkoblede klienter: %d\n", WiFi.softAPgetStationNum());
    }
}
