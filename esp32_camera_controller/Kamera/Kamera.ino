#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h>
#include <HTTPClient.h>
#include "esp_camera.h"
#include "esp_http_server.h"

// AI-Thinker ESP32-CAM with OV2640. No microSD use: GPIO4 drives flash LED.
#include "secrets.h"  // WIFI_NAME / WIFI_PASSWORD, ikke i git (se secrets.h.example)
const char *REGISTER_URL = "http://192.168.4.1/register";
constexpr int LIGHT_PIN = 4;
WebServer control(80);
httpd_handle_t streamServer = nullptr;
bool lightOn = false;
uint32_t lightStarted = 0;
uint32_t lastHeartbeat = 0;
uint32_t lastReconnect = 0;
bool wasConnected = false;

void switchLight(bool on) {
  lightOn = on;
  lightStarted = millis();
  digitalWrite(LIGHT_PIN, on ? HIGH : LOW);
}

esp_err_t streamHandler(httpd_req_t *request) {
  esp_err_t result = httpd_resp_set_type(request, "multipart/x-mixed-replace;boundary=frame");
  if (result != ESP_OK) return result;
  httpd_resp_set_hdr(request,"Cache-Control","no-store");
  while (WiFi.status() == WL_CONNECTED) {
    camera_fb_t *frame = esp_camera_fb_get();
    if (!frame) return ESP_FAIL;
    if (frame->format != PIXFORMAT_JPEG) {
      esp_camera_fb_return(frame);
      return ESP_FAIL;
    }
    char header[100];
    int n = snprintf(header,sizeof(header),
      "\r\n--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n",unsigned(frame->len));
    result = httpd_resp_send_chunk(request,header,n);
    if (result == ESP_OK)
      result = httpd_resp_send_chunk(request,reinterpret_cast<const char *>(frame->buf),frame->len);
    esp_camera_fb_return(frame);
    if (result != ESP_OK) return result;
    vTaskDelay(pdMS_TO_TICKS(50));
  }
  return ESP_FAIL;
}

bool initCamera() {
  camera_config_t c = {};
  c.ledc_channel = LEDC_CHANNEL_0;
  c.ledc_timer = LEDC_TIMER_0;
  c.pin_d0 = 5; c.pin_d1 = 18; c.pin_d2 = 19; c.pin_d3 = 21;
  c.pin_d4 = 36; c.pin_d5 = 39; c.pin_d6 = 34; c.pin_d7 = 35;
  c.pin_xclk = 0; c.pin_pclk = 22;
  c.pin_vsync = 25; c.pin_href = 23;
  c.pin_sccb_sda = 26; c.pin_sccb_scl = 27;
  c.pin_pwdn = 32; c.pin_reset = -1;
  c.xclk_freq_hz = 20000000;
  c.pixel_format = PIXFORMAT_JPEG;
  bool hasPSRAM = psramFound();
  c.frame_size = hasPSRAM ? FRAMESIZE_VGA : FRAMESIZE_QVGA;
  c.jpeg_quality = 12;
  c.fb_count = hasPSRAM ? 2 : 1;
  c.fb_location = hasPSRAM ? CAMERA_FB_IN_PSRAM : CAMERA_FB_IN_DRAM;
  c.grab_mode = hasPSRAM ? CAMERA_GRAB_LATEST : CAMERA_GRAB_WHEN_EMPTY;
  esp_err_t err = esp_camera_init(&c);
  if (err != ESP_OK) {
    Serial.printf("Kamerafeil 0x%x. Sjekk kamerakabel, kortvalg og strøm.\n", err);
    return false;
  }
  Serial.printf("Kamera klart. PSRAM: %s\n", hasPSRAM?"ja, VGA":"nei, QVGA");
  return true;
}

void heartbeat() {
  WiFiClient client;
  HTTPClient http;
  http.setConnectTimeout(1000);
  http.setTimeout(1000);
  if (!http.begin(client,REGISTER_URL)) return;
  int code = http.POST("");
  http.end();
  if (code != 200) Serial.printf("Hovedstyrer svarte ikke på registrering: %d\n",code);
}

void setup() {
  Serial.begin(115200);
  pinMode(LIGHT_PIN,OUTPUT);
  switchLight(false);
  if (!initCamera()) while (true) delay(1000);

  control.on("/light",HTTP_POST,[](){
    if (!control.hasArg("on") || (control.arg("on")!="0" && control.arg("on")!="1")) {
      control.send(400,"application/json","{\"error\":\"Invalid on value\"}"); return;
    }
    switchLight(control.arg("on")=="1");
    control.send(200,"application/json","{\"ok\":true}");
  });
  control.on("/",HTTP_GET,[](){
    control.send(200,"text/plain","AI-Thinker ESP32-CAM. Kontrollside: http://192.168.4.1");
  });
  control.onNotFound([](){control.send(404,"text/plain","Not found");});

  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_NAME,WIFI_PASSWORD);
  WiFi.setSleep(false);
  control.begin();

  // Independent server/task: streaming must not block light commands or heartbeats.
  httpd_config_t cfg = HTTPD_DEFAULT_CONFIG();
  cfg.server_port = 81;
  cfg.ctrl_port = 32769;
  cfg.send_wait_timeout = 3;
  cfg.lru_purge_enable = true;
  esp_err_t err = httpd_start(&streamServer,&cfg);
  if (err == ESP_OK) {
    httpd_uri_t uri = {};
    uri.uri = "/stream"; uri.method = HTTP_GET; uri.handler = streamHandler;
    err = httpd_register_uri_handler(streamServer,&uri);
  }
  if (err != ESP_OK) {
    Serial.printf("Kunne ikke starte video: 0x%x\n",err);
    while (true) delay(1000);
  }
  Serial.println("Venter på Wi-Fi fra hovedstyrer …");
}

void loop() {
  control.handleClient();
  bool connected = WiFi.status() == WL_CONNECTED;
  if (lightOn && (!connected || uint32_t(millis()-lightStarted)>=10000)) switchLight(false);
  if (connected) {
    if (!wasConnected) Serial.printf("Tilkoblet. Kamera-IP: %s\n",WiFi.localIP().toString().c_str());
    if (!wasConnected || uint32_t(millis()-lastHeartbeat)>=5000) {
      lastHeartbeat = millis();
      heartbeat();
    }
  } else if (uint32_t(millis()-lastReconnect)>=10000) {
    lastReconnect = millis();
    WiFi.reconnect();
  }
  wasConnected = connected;
  delay(2);
}
