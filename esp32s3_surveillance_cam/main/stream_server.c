/*
 * stream_server.c — MJPEG-video, stillbilde og status over HTTP.
 */
#include "stream_server.h"
#include "camera.h"
#include "wifi_sta.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "esp_camera.h"
#include "esp_http_server.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static const char *TAG = "httpd";

#define STREAM_PORT 81

#define PART_BOUNDARY "rorcamframe"
static const char *STREAM_CONTENT_TYPE = "multipart/x-mixed-replace;boundary=" PART_BOUNDARY;
static const char *STREAM_BOUNDARY     = "\r\n--" PART_BOUNDARY "\r\n";
static const char *STREAM_PART_HEADER  = "Content-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n";

static httpd_handle_t s_control_httpd = NULL;
static httpd_handle_t s_stream_httpd  = NULL;

/* Minimal kontrollside. Streamen hentes fra samme vert på port 81, slik at
 * siden fungerer uansett hvilken IP DHCP tildeler. */
static const char INDEX_HTML[] =
    "<!DOCTYPE html><html lang=\"no\"><head><meta charset=\"utf-8\">"
    "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
    "<title>ESP32-S3 overvakingskamera</title>"
    "<style>"
    "body{margin:0;background:#111;color:#eee;font-family:system-ui,sans-serif;text-align:center}"
    "header{padding:12px;font-size:1.1rem;background:#1b1b1b}"
    "#view{max-width:100%;height:auto;background:#000;display:block;margin:0 auto}"
    "button{margin:10px 6px;padding:10px 16px;font-size:1rem;border:0;border-radius:6px;"
    "background:#2d6cdf;color:#fff;cursor:pointer}button:active{background:#1f4fa8}"
    "#status{font-size:.85rem;color:#9ab;min-height:1.2em;padding:4px}"
    "</style></head><body>"
    "<header>ESP32-S3 overvakingskamera</header>"
    "<img id=\"view\" alt=\"Venter pa video ...\">"
    "<div>"
    "<button onclick=\"startStream()\">Start video</button>"
    "<button onclick=\"stopStream()\">Stopp video</button>"
    "<button onclick=\"capture()\">Ta stillbilde</button>"
    "</div><div id=\"status\"></div>"
    "<script>"
    "var host=location.hostname;"
    "var streamUrl='http://'+host+':81/stream';"
    "var img=document.getElementById('view');"
    "var st=document.getElementById('status');"
    "function startStream(){img.src=streamUrl+'?t='+Date.now();}"
    "function stopStream(){img.src='';st.textContent='Video stoppet.';}"
    "function capture(){window.open('/capture?t='+Date.now(),'_blank');}"
    "img.onerror=function(){st.textContent='Ingen video. Trykk Start video.';};"
    "function poll(){fetch('/status').then(r=>r.json()).then(d=>{"
    "st.textContent='IP '+d.ip+' | '+d.framesize+' | PSRAM '+(d.psram?'ja':'nei')+' | oppe '+d.uptime_s+' s';"
    "}).catch(()=>{});}"
    "setInterval(poll,5000);poll();startStream();"
    "</script></body></html>";

/* ---- Handlere -------------------------------------------------------- */

static esp_err_t index_handler(httpd_req_t *req)
{
    httpd_resp_set_type(req, "text/html; charset=utf-8");
    return httpd_resp_send(req, INDEX_HTML, HTTPD_RESP_USE_STRLEN);
}

static esp_err_t capture_handler(httpd_req_t *req)
{
    camera_fb_t *fb = esp_camera_fb_get();
    if (fb == NULL) {
        ESP_LOGE(TAG, "esp_camera_fb_get() ga NULL i capture");
        httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Kamera ga ingen ramme");
        return ESP_FAIL;
    }

    esp_err_t res = httpd_resp_set_type(req, "image/jpeg");
    if (res == ESP_OK) {
        res = httpd_resp_set_hdr(req, "Content-Disposition", "inline; filename=capture.jpg");
    }

    if (res == ESP_OK && fb->format == PIXFORMAT_JPEG) {
        res = httpd_resp_send(req, (const char *)fb->buf, fb->len);
    } else if (res == ESP_OK) {
        /* Skulle sensoren uventet levere et ikke-JPEG-format, konverter. */
        uint8_t *jpg_buf = NULL;
        size_t   jpg_len = 0;
        if (frame2jpg(fb, 80, &jpg_buf, &jpg_len)) {
            res = httpd_resp_send(req, (const char *)jpg_buf, jpg_len);
            free(jpg_buf);
        } else {
            ESP_LOGE(TAG, "frame2jpg() feilet i capture");
            httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "JPEG-konvertering feilet");
            res = ESP_FAIL;
        }
    }

    esp_camera_fb_return(fb);
    return res;
}

static esp_err_t status_handler(httpd_req_t *req)
{
    char ip[16];
    wifi_sta_get_ip(ip, sizeof(ip));

    char body[160];
    int n = snprintf(body, sizeof(body),
                     "{\"ip\":\"%s\",\"psram\":%s,\"framesize\":\"%s\",\"uptime_s\":%lld}",
                     ip,
                     camera_has_psram() ? "true" : "false",
                     camera_framesize_name(),
                     (long long)(esp_timer_get_time() / 1000000));

    httpd_resp_set_type(req, "application/json");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    return httpd_resp_send(req, body, n);
}

static esp_err_t stream_handler(httpd_req_t *req)
{
    esp_err_t res = httpd_resp_set_type(req, STREAM_CONTENT_TYPE);
    if (res != ESP_OK) {
        return res;
    }
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");

    char part_header[64];

    while (true) {
        camera_fb_t *fb = esp_camera_fb_get();
        if (fb == NULL) {
            ESP_LOGE(TAG, "esp_camera_fb_get() ga NULL i stream");
            res = ESP_FAIL;
            break;
        }

        uint8_t *jpg_buf = NULL;
        size_t   jpg_len = 0;
        bool     converted = false;

        if (fb->format == PIXFORMAT_JPEG) {
            jpg_buf = fb->buf;
            jpg_len = fb->len;
        } else if (frame2jpg(fb, 80, &jpg_buf, &jpg_len)) {
            converted = true;
        } else {
            ESP_LOGE(TAG, "frame2jpg() feilet i stream");
            esp_camera_fb_return(fb);
            res = ESP_FAIL;
            break;
        }

        res = httpd_resp_send_chunk(req, STREAM_BOUNDARY, strlen(STREAM_BOUNDARY));
        if (res == ESP_OK) {
            int hlen = snprintf(part_header, sizeof(part_header), STREAM_PART_HEADER, (unsigned)jpg_len);
            res = httpd_resp_send_chunk(req, part_header, hlen);
        }
        if (res == ESP_OK) {
            res = httpd_resp_send_chunk(req, (const char *)jpg_buf, jpg_len);
        }

        if (converted) {
            free(jpg_buf);
        }
        esp_camera_fb_return(fb);

        if (res != ESP_OK) {
            /* Klienten koblet fra – normal avslutning av streamen. */
            break;
        }

        /* Gi andre oppgaver tid; bildefrekvensen begrenses også av sensor/Wi-Fi. */
        vTaskDelay(pdMS_TO_TICKS(33));
    }

    return res;
}

/* ---- Oppstart -------------------------------------------------------- */

esp_err_t stream_server_start(void)
{
    /* Kontrollserver på port 80. */
    httpd_config_t ctrl_cfg = HTTPD_DEFAULT_CONFIG();
    ctrl_cfg.server_port      = 80;
    ctrl_cfg.ctrl_port        = 32768;
    ctrl_cfg.lru_purge_enable = true;
    ctrl_cfg.max_open_sockets = 4;   /* hold total socketbruk under LWIP-grensen */

    esp_err_t res = httpd_start(&s_control_httpd, &ctrl_cfg);
    if (res != ESP_OK) {
        ESP_LOGE(TAG, "Kontrollserver startet ikke: 0x%x (%s)", res, esp_err_to_name(res));
        return res;
    }

    const httpd_uri_t index_uri   = { .uri = "/",        .method = HTTP_GET, .handler = index_handler };
    const httpd_uri_t capture_uri = { .uri = "/capture", .method = HTTP_GET, .handler = capture_handler };
    const httpd_uri_t status_uri  = { .uri = "/status",  .method = HTTP_GET, .handler = status_handler };

    res = httpd_register_uri_handler(s_control_httpd, &index_uri);
    if (res == ESP_OK) res = httpd_register_uri_handler(s_control_httpd, &capture_uri);
    if (res == ESP_OK) res = httpd_register_uri_handler(s_control_httpd, &status_uri);
    if (res != ESP_OK) {
        ESP_LOGE(TAG, "Kunne ikke registrere kontroll-URI: 0x%x", res);
        goto fail;
    }

    /* Streamserver på egen port og egen kontrollsocket. */
    httpd_config_t stream_cfg = HTTPD_DEFAULT_CONFIG();
    stream_cfg.server_port      = STREAM_PORT;
    stream_cfg.ctrl_port        = 32769;
    stream_cfg.lru_purge_enable = true;
    stream_cfg.send_wait_timeout = 3;   /* sekunder; frigjør socket raskt ved frakobling */
    stream_cfg.stack_size        = 8192;
    stream_cfg.max_open_sockets  = 4;   /* hold total socketbruk under LWIP-grensen */

    res = httpd_start(&s_stream_httpd, &stream_cfg);
    if (res != ESP_OK) {
        ESP_LOGE(TAG, "Streamserver startet ikke: 0x%x (%s)", res, esp_err_to_name(res));
        goto fail;
    }

    const httpd_uri_t stream_uri = { .uri = "/stream", .method = HTTP_GET, .handler = stream_handler };
    res = httpd_register_uri_handler(s_stream_httpd, &stream_uri);
    if (res != ESP_OK) {
        ESP_LOGE(TAG, "Kunne ikke registrere /stream: 0x%x", res);
        goto fail;
    }

    ESP_LOGI(TAG, "HTTP-servere oppe: kontroll port 80, stream port %d", STREAM_PORT);
    return ESP_OK;

fail:
    if (s_stream_httpd != NULL)  { httpd_stop(s_stream_httpd);  s_stream_httpd  = NULL; }
    if (s_control_httpd != NULL) { httpd_stop(s_control_httpd); s_control_httpd = NULL; }
    return res;
}
