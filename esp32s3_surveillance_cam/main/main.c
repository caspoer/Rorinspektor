/*
 * main.c — oppstart for ESP32-S3-WROOM overvåkingskamera.
 *
 * Sekvens: NVS → kamera → Wi-Fi (station) → HTTP-servere.
 * Kameraet initieres før Wi-Fi slik at en kamerafeil oppdages tidlig og
 * ikke maskeres av nettverksventing.
 */
#include "camera.h"
#include "wifi_sta.h"
#include "stream_server.h"
#include "status_led.h"

#include "esp_log.h"
#include "esp_system.h"
#include "nvs_flash.h"

static const char *TAG = "app";

void app_main(void)
{
    /* NVS trengs av Wi-Fi-stacken. Reinitier ved versjons-/plassfeil. */
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }
    ESP_ERROR_CHECK(err);

    /* Statuslys først, slik at feil senere i sekvensen kan vises som rødt. */
    status_led_init();
    status_led_set(STATUS_LED_RUN);  /* blått-blink til Wi-Fi er oppe */

    if (camera_start() != ESP_OK) {
        ESP_LOGE(TAG, "Kamera startet ikke. Stopper oppstart.");
        status_led_set(STATUS_LED_ERROR);
        return;  /* Ingen vits i å fortsette uten kamera. */
    }

    if (wifi_sta_start() != ESP_OK) {
        ESP_LOGE(TAG, "Wi-Fi koblet ikke til. Sjekk SSID/passord (menuconfig). Stopper.");
        status_led_set(STATUS_LED_ERROR);
        return;
    }

    if (stream_server_start() != ESP_OK) {
        ESP_LOGE(TAG, "HTTP-servere startet ikke. Stopper.");
        status_led_set(STATUS_LED_ERROR);
        return;
    }

    char ip[16];
    wifi_sta_get_ip(ip, sizeof(ip));
    ESP_LOGI(TAG, "Klar. Åpne http://%s/ i nettleser på samme nett.", ip);
}
