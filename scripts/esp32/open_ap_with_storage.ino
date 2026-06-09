/*
 * ESP32 - Åpent AP + WiFi-klient + Bluetooth (BLE)
 *
 * Funksjoner:
 *   - Åpent WiFi-aksesspunkt (ESP32-AP) alltid aktivt
 *   - Koble ESP32 til eksisterende WiFi via webgrensesnitt
 *   - BLE UART (Nordic UART Service) for Bluetooth-kommunikasjon
 *   - Nøkkel/verdi-lagring i flash (overlever omstart)
 *
 * Tilgang:
 *   - Koble til WiFi "ESP32-AP" → åpne http://192.168.4.1
 *   - Eller koble til via BLE-app (f.eks. "Serial Bluetooth Terminal")
 *     og send kommandoer som: SET:navn:verdi  GET:navn  LIST  STATUS
 *
 * Ingen eksterne biblioteker nødvendig — alt følger med ESP32-pakken.
 * Board: ESP32 Dev Module
 */

#include <WiFi.h>
#include <WebServer.h>
#include <Preferences.h>
#include <esp_wifi.h>
#include <BLEDevice.h>
#include <BLEServer.h>
#include <BLEUtils.h>
#include <BLE2902.h>

// ── Konfigurasjon ──────────────────────────────────────────────────────────────
const char* AP_SSID    = "ESP32-AP";
const char* AP_PASS    = "";            // Tom = åpent nettverk
const int   MAX_AP_CLI = 10;
const char* BLE_NAME   = "ESP32-BLE";
// ──────────────────────────────────────────────────────────────────────────────

// Nordic UART Service UUIDs
#define NUS_SERVICE_UUID        "6E400001-B5A3-F393-E0A9-E50E24DCCA9E"
#define NUS_CHARACTERISTIC_RX   "6E400002-B5A3-F393-E0A9-E50E24DCCA9E"  // Mottar fra telefon
#define NUS_CHARACTERISTIC_TX   "6E400003-B5A3-F393-E0A9-E50E24DCCA9E"  // Sender til telefon

WebServer   server(80);
Preferences prefs;

BLEServer*         bleServer   = nullptr;
BLECharacteristic* bleTxChar   = nullptr;
bool               bleConnected = false;

// ── Lagring ────────────────────────────────────────────────────────────────────

String readPref(const String& key) {
    prefs.begin("storage", true);
    String v = prefs.getString(key.c_str(), "");
    prefs.end();
    return v;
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
        if (k.length() > 0 && k != "__keys__") {
            if (!first) json += ",";
            String v = readPref(k);
            json += "{\"key\":\"" + k + "\",\"value\":\"" + v + "\"}";
            first = false;
        }
        start = e + 1;
    }
    json += "]";
    return json;
}

// ── WiFi-klient (STA) ──────────────────────────────────────────────────────────

bool staConnected = false;

void connectToWiFi(const String& ssid, const String& password) {
    Serial.printf("[STA] Kobler til: %s\n", ssid.c_str());
    WiFi.begin(ssid.c_str(), password.c_str());

    int tries = 0;
    while (WiFi.status() != WL_CONNECTED && tries < 20) {
        delay(500);
        Serial.print(".");
        tries++;
    }

    if (WiFi.status() == WL_CONNECTED) {
        staConnected = true;
        Serial.printf("\n[STA] Tilkoblet! IP: %s\n", WiFi.localIP().toString().c_str());
        // Lagre vellykkede credentials
        writePref("sta_ssid", ssid);
        writePref("sta_pass", password);
    } else {
        staConnected = false;
        Serial.println("\n[STA] Tilkobling feilet");
        WiFi.disconnect();
    }
}

void autoConnectSavedWiFi() {
    String ssid = readPref("sta_ssid");
    String pass = readPref("sta_pass");
    if (ssid.length() > 0) {
        Serial.printf("[STA] Lagret nettverk funnet: %s — prøver tilkobling\n", ssid.c_str());
        connectToWiFi(ssid, pass);
    }
}

// ── BLE-svar til telefon ───────────────────────────────────────────────────────

void bleSend(const String& msg) {
    if (!bleConnected || bleTxChar == nullptr) return;
    bleTxChar->setValue(msg.c_str());
    bleTxChar->notify();
}

// BLE-kommandoer: SET:nøkkel:verdi | GET:nøkkel | LIST | STATUS | WIFI:ssid:passord
void handleBleCommand(const String& cmd) {
    Serial.printf("[BLE] Mottok: %s\n", cmd.c_str());

    if (cmd.startsWith("SET:")) {
        int c1 = cmd.indexOf(':', 4);
        if (c1 == -1) { bleSend("FEIL: Bruk SET:nøkkel:verdi"); return; }
        String key = cmd.substring(4, c1);
        String val = cmd.substring(c1 + 1);
        addKeyToList(key);
        writePref(key, val);
        bleSend("OK: Lagret " + key);

    } else if (cmd.startsWith("GET:")) {
        String key = cmd.substring(4);
        String val = readPref(key);
        bleSend(val.length() > 0 ? key + "=" + val : "FEIL: Nøkkel ikke funnet");

    } else if (cmd == "LIST") {
        prefs.begin("storage", true);
        String keyList = prefs.getString("__keys__", "");
        prefs.end();
        if (keyList.length() == 0) { bleSend("Ingen oppføringer"); return; }
        String resp = "Lagrede nøkler:\n";
        int start = 0;
        while (start < (int)keyList.length()) {
            int s = keyList.indexOf('|', start);
            if (s == -1) break;
            int e = keyList.indexOf('|', s + 1);
            if (e == -1) break;
            String k = keyList.substring(s + 1, e);
            if (k.length() > 0) resp += "- " + k + "\n";
            start = e + 1;
        }
        bleSend(resp);

    } else if (cmd == "STATUS") {
        String s = "AP: ESP32-AP (192.168.4.1)\n";
        s += "WiFi: " + String(staConnected ? WiFi.localIP().toString() : "ikke tilkoblet") + "\n";
        s += "AP-klienter: " + String(WiFi.softAPgetStationNum());
        bleSend(s);

    } else if (cmd.startsWith("WIFI:")) {
        int c1 = cmd.indexOf(':', 5);
        String ssid = (c1 == -1) ? cmd.substring(5) : cmd.substring(5, c1);
        String pass = (c1 == -1) ? "" : cmd.substring(c1 + 1);
        bleSend("Kobler til " + ssid + "...");
        connectToWiFi(ssid, pass);
        bleSend(staConnected ? "Tilkoblet! IP: " + WiFi.localIP().toString() : "Tilkobling feilet");

    } else {
        bleSend("Ukjent kommando.\nTilgjengelig: SET:k:v  GET:k  LIST  STATUS  WIFI:ssid:pass");
    }
}

// ── BLE-callbacks ──────────────────────────────────────────────────────────────

class BleServerCallbacks : public BLEServerCallbacks {
    void onConnect(BLEServer* s) override {
        bleConnected = true;
        Serial.println("[BLE] Enhet tilkoblet");
    }
    void onDisconnect(BLEServer* s) override {
        bleConnected = false;
        Serial.println("[BLE] Enhet koblet fra — starter annonsering på nytt");
        s->startAdvertising();
    }
};

class BleRxCallbacks : public BLECharacteristicCallbacks {
    void onWrite(BLECharacteristic* c) override {
        String val = c->getValue().c_str();
        val.trim();
        if (val.length() > 0) handleBleCommand(val);
    }
};

void setupBLE() {
    BLEDevice::init(BLE_NAME);
    bleServer = BLEDevice::createServer();
    bleServer->setCallbacks(new BleServerCallbacks());

    BLEService* service = bleServer->createService(NUS_SERVICE_UUID);

    bleTxChar = service->createCharacteristic(
        NUS_CHARACTERISTIC_TX,
        BLECharacteristic::PROPERTY_NOTIFY
    );
    bleTxChar->addDescriptor(new BLE2902());

    BLECharacteristic* rxChar = service->createCharacteristic(
        NUS_CHARACTERISTIC_RX,
        BLECharacteristic::PROPERTY_WRITE | BLECharacteristic::PROPERTY_WRITE_NR
    );
    rxChar->setCallbacks(new BleRxCallbacks());

    service->start();
    bleServer->getAdvertising()->addServiceUUID(NUS_SERVICE_UUID);
    bleServer->getAdvertising()->start();
    Serial.printf("[BLE] Annonserer som \"%s\"\n", BLE_NAME);
}

// ── HTML ───────────────────────────────────────────────────────────────────────

const char INDEX_HTML[] PROGMEM = R"rawliteral(
<!DOCTYPE html>
<html lang="no">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>ESP32</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body { font-family: monospace; background: #111; color: #0f0; padding: 20px; max-width: 600px; }
    h1 { color: #0ff; margin-bottom: 20px; font-size: 1.4em; }
    h2 { color: #0cf; margin: 22px 0 10px; font-size: 1em; border-bottom: 1px solid #333; padding-bottom: 4px; }
    input, select {
      background: #222; color: #0f0; border: 1px solid #0f0;
      padding: 8px; width: 100%; margin-bottom: 8px; font-family: monospace;
    }
    button {
      background: #0f0; color: #000; border: none; padding: 8px 16px;
      cursor: pointer; font-family: monospace; font-weight: bold; margin-right: 4px; margin-bottom: 4px;
    }
    button.red  { background: #f00; color: #fff; }
    button.blue { background: #0cf; color: #000; }
    button.grey { background: #555; color: #fff; }
    .entry {
      background: #1a1a1a; border: 1px solid #333; padding: 10px;
      margin-bottom: 6px; display: flex; justify-content: space-between; align-items: center;
    }
    .entry-text { flex: 1; word-break: break-all; }
    .k { color: #0cf; } .v { color: #fff; margin-left: 8px; }
    .net { background: #1a1a1a; border: 1px solid #333; padding: 8px; margin-bottom: 4px; cursor: pointer; }
    .net:hover { border-color: #0f0; }
    .client { background: #1a1a1a; border: 1px solid #333; padding: 8px; margin-bottom: 4px; }
    #status { color: #ff0; margin-top: 10px; min-height: 20px; }
    #staStatus { padding: 8px; background: #1a1a1a; border: 1px solid #333; margin-bottom: 8px; }
    .connected { color: #0f0; } .disconnected { color: #f55; }
    .signal { color: #888; font-size: 0.85em; margin-left: 8px; }
  </style>
</head>
<body>
  <h1>ESP32 Kontrollpanel</h1>

  <h2>Status</h2>
  <div id="staStatus">Laster...</div>

  <h2>Koble til WiFi-nettverk</h2>
  <button class="blue" onclick="scanWifi()">Skann etter nettverk</button>
  <div id="networks" style="margin:8px 0"></div>
  <input id="wifiSsid" type="text" placeholder="SSID" />
  <input id="wifiPass" type="password" placeholder="Passord (tom hvis åpent)" />
  <button onclick="connectWifi()">Koble til</button>
  <button class="grey" onclick="disconnectWifi()">Koble fra</button>

  <h2>Lagre data</h2>
  <input id="iKey" type="text" placeholder="Nøkkel" />
  <input id="iVal" type="text" placeholder="Verdi" />
  <button onclick="save()">Lagre</button>

  <h2>Lagrede oppføringer</h2>
  <button class="blue" onclick="load()">Oppdater</button>
  <div id="entries" style="margin-top:10px">Laster...</div>
  <div id="status"></div>

  <h2>WiFi AP-klienter</h2>
  <button class="blue" onclick="loadClients()">Oppdater</button>
  <div id="clients" style="margin-top:10px">Laster...</div>

<script>
  async function loadStatus() {
    const r = await fetch('/api/status');
    const d = await r.json();
    const div = document.getElementById('staStatus');
    const staHtml = d.sta_connected
      ? `<span class="connected">WiFi tilkoblet</span> — IP: ${d.sta_ip} (${d.sta_ssid})`
      : `<span class="disconnected">WiFi ikke tilkoblet</span>`;
    div.innerHTML = `AP: <b>ESP32-AP</b> (192.168.4.1) &nbsp;|&nbsp; ${staHtml}<br>BLE: <span class="connected">${d.ble_name}</span>`;
  }

  async function scanWifi() {
    document.getElementById('networks').innerHTML = '<em style="color:#888">Skanner...</em>';
    const r = await fetch('/api/wifi-scan');
    const arr = await r.json();
    if (!arr.length) { document.getElementById('networks').innerHTML = '<em style="color:#555">Ingen nettverk funnet</em>'; return; }
    document.getElementById('networks').innerHTML = arr.map(n =>
      `<div class="net" onclick="document.getElementById('wifiSsid').value='${esc(n.ssid)}'">
        ${esc(n.ssid)} <span class="signal">${n.rssi} dBm ${n.open ? '🔓' : '🔒'}</span>
       </div>`
    ).join('');
  }

  async function connectWifi() {
    const ssid = document.getElementById('wifiSsid').value.trim();
    const pass = document.getElementById('wifiPass').value;
    if (!ssid) { setStatus('Skriv inn SSID'); return; }
    setStatus('Kobler til ' + ssid + '...');
    const r = await fetch('/api/wifi-connect?ssid=' + encodeURIComponent(ssid) + '&pass=' + encodeURIComponent(pass));
    const d = await r.json();
    setStatus(d.connected ? 'Tilkoblet! IP: ' + d.ip : 'Tilkobling feilet');
    loadStatus();
  }

  async function disconnectWifi() {
    await fetch('/api/wifi-disconnect');
    setStatus('Koblet fra WiFi');
    loadStatus();
  }

  async function save() {
    const k = document.getElementById('iKey').value.trim();
    const v = document.getElementById('iVal').value.trim();
    if (!k) { setStatus('Nøkkel kan ikke være tom'); return; }
    const r = await fetch('/api/set?key=' + encodeURIComponent(k) + '&value=' + encodeURIComponent(v));
    setStatus((await r.text()) === 'ok' ? 'Lagret: ' + k : 'Feil');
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
  function esc(s) { return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/'/g,'&#39;'); }

  loadStatus();
  load();
  loadClients();
</script>
</body>
</html>
)rawliteral";

// ── Web-ruter ──────────────────────────────────────────────────────────────────

void handleRoot()   { server.send_P(200, "text/html", INDEX_HTML); }

void handleStatus() {
    String json = "{";
    json += "\"sta_connected\":" + String(staConnected ? "true" : "false") + ",";
    json += "\"sta_ip\":\"" + (staConnected ? WiFi.localIP().toString() : "") + "\",";
    json += "\"sta_ssid\":\"" + readPref("sta_ssid") + "\",";
    json += "\"ble_name\":\"" + String(BLE_NAME) + "\"";
    json += "}";
    server.send(200, "application/json", json);
}

void handleWifiScan() {
    int n = WiFi.scanNetworks();
    String json = "[";
    for (int i = 0; i < n; i++) {
        if (i > 0) json += ",";
        json += "{\"ssid\":\"" + WiFi.SSID(i) + "\",";
        json += "\"rssi\":" + String(WiFi.RSSI(i)) + ",";
        json += "\"open\":" + String(WiFi.encryptionType(i) == WIFI_AUTH_OPEN ? "true" : "false") + "}";
    }
    json += "]";
    WiFi.scanDelete();
    server.send(200, "application/json", json);
}

void handleWifiConnect() {
    String ssid = server.hasArg("ssid") ? server.arg("ssid") : "";
    String pass = server.hasArg("pass") ? server.arg("pass") : "";
    if (ssid.length() == 0) { server.send(400, "application/json", "{\"connected\":false}"); return; }
    connectToWiFi(ssid, pass);
    String json = "{\"connected\":" + String(staConnected ? "true" : "false");
    if (staConnected) json += ",\"ip\":\"" + WiFi.localIP().toString() + "\"";
    json += "}";
    server.send(200, "application/json", json);
}

void handleWifiDisconnect() {
    WiFi.disconnect();
    staConnected = false;
    server.send(200, "application/json", "{\"ok\":true}");
}

void handleSet() {
    if (!server.hasArg("key")) { server.send(400, "text/plain", "mangler key"); return; }
    String key = server.arg("key");
    String val = server.hasArg("value") ? server.arg("value") : "";
    addKeyToList(key);
    writePref(key, val);
    server.send(200, "text/plain", "ok");
}

void handleGet() {
    if (!server.hasArg("key")) { server.send(400, "text/plain", "mangler key"); return; }
    String key = server.arg("key");
    server.send(200, "application/json",
        "{\"key\":\"" + key + "\",\"value\":\"" + readPref(key) + "\"}");
}

void handleGetAll()  { server.send(200, "application/json", getAllKeysJson()); }

void handleDelete() {
    if (!server.hasArg("key")) { server.send(400, "text/plain", "mangler key"); return; }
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
        json += "{\"mac\":\"" + String(mac) + "\"}";
    }
    json += "]";
    server.send(200, "application/json", json);
}

// ── Setup & Loop ───────────────────────────────────────────────────────────────

void setup() {
    Serial.begin(115200);
    delay(500);
    Serial.println("\n=== ESP32 AP + STA + BLE ===");

    // Start i AP+STA-modus slik at begge kan kjøre samtidig
    WiFi.mode(WIFI_AP_STA);
    WiFi.softAP(AP_SSID, AP_PASS, 1, false, MAX_AP_CLI);
    Serial.printf("[AP]  SSID: %s  IP: %s\n", AP_SSID, WiFi.softAPIP().toString().c_str());

    // Koble til lagret WiFi-nettverk automatisk ved oppstart
    autoConnectSavedWiFi();

    // BLE
    setupBLE();

    // Web-ruter
    server.on("/",                  handleRoot);
    server.on("/api/status",        handleStatus);
    server.on("/api/wifi-scan",     handleWifiScan);
    server.on("/api/wifi-connect",  handleWifiConnect);
    server.on("/api/wifi-disconnect", handleWifiDisconnect);
    server.on("/api/set",           handleSet);
    server.on("/api/get",           handleGet);
    server.on("/api/get-all",       handleGetAll);
    server.on("/api/delete",        handleDelete);
    server.on("/api/clients",       handleClients);
    server.onNotFound([]() { server.send(404, "text/plain", "Ikke funnet"); });

    server.begin();
    Serial.println("[WEB] Webserver startet på port 80");
    Serial.println("\nÅpne http://192.168.4.1 i nettleser");
    Serial.printf("Bluetooth: Koble til \"%s\" via BLE-app\n", BLE_NAME);
}

void loop() {
    server.handleClient();

    static unsigned long last = 0;
    if (millis() - last > 30000) {
        last = millis();
        Serial.printf("[Status] AP-klienter: %d | WiFi: %s | BLE: %s\n",
            WiFi.softAPgetStationNum(),
            staConnected ? WiFi.localIP().toString().c_str() : "ikke tilkoblet",
            bleConnected ? "tilkoblet" : "venter");
    }
}
