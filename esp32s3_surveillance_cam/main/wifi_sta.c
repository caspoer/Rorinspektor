/*
 * wifi_sta.c — Wi-Fi station med event-basert tilstandshåndtering.
 *
 * Credentials kommer fra Kconfig (menuconfig), ikke fra kildekoden, slik at
 * passord ikke havner i git. Se README for oppsett.
 */
#include "wifi_sta.h"
#include "sdkconfig.h"

#include <stdio.h>
#include <string.h>

#include "esp_wifi.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"

static const char *TAG = "wifi";

#define WIFI_CONNECTED_BIT BIT0
#define WIFI_FAIL_BIT      BIT1
#define WIFI_MAX_RETRY     CONFIG_WIFI_MAX_RETRY

static EventGroupHandle_t s_wifi_events;
static esp_netif_t       *s_netif        = NULL;
static int                s_retry_count  = 0;
static volatile bool      s_connected    = false;

static void on_wifi_event(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        esp_err_t err = esp_wifi_connect();
        if (err != ESP_OK) {
            ESP_LOGW(TAG, "esp_wifi_connect() ved START: 0x%x", err);
        }
        return;
    }

    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        s_connected = false;
        if (s_retry_count < WIFI_MAX_RETRY) {
            s_retry_count++;
            ESP_LOGW(TAG, "Frakoblet, forsøker på nytt (%d/%d)", s_retry_count, WIFI_MAX_RETRY);
            esp_wifi_connect();
        } else {
            /* Oppstartsfasen gir opp slik at app_main ikke blokkerer evig.
             * Etter at forbindelsen én gang er oppnådd nullstilles telleren og
             * gjenoppkobling fortsetter uendelig (se IP_EVENT nedenfor). */
            xEventGroupSetBits(s_wifi_events, WIFI_FAIL_BIT);
        }
        return;
    }

    if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        const ip_event_got_ip_t *event = (const ip_event_got_ip_t *)data;
        ESP_LOGI(TAG, "Tilkoblet. IP: " IPSTR, IP2STR(&event->ip_info.ip));
        s_retry_count = 0;
        s_connected   = true;
        xEventGroupSetBits(s_wifi_events, WIFI_CONNECTED_BIT);
    }
}

bool wifi_sta_is_connected(void)
{
    return s_connected;
}

void wifi_sta_get_ip(char *buf, size_t buf_len)
{
    esp_netif_ip_info_t ip_info;
    if (s_netif != NULL && esp_netif_get_ip_info(s_netif, &ip_info) == ESP_OK) {
        snprintf(buf, buf_len, IPSTR, IP2STR(&ip_info.ip));
    } else {
        snprintf(buf, buf_len, "0.0.0.0");
    }
}

esp_err_t wifi_sta_start(void)
{
    s_wifi_events = xEventGroupCreate();
    if (s_wifi_events == NULL) {
        ESP_LOGE(TAG, "Kunne ikke opprette event group");
        return ESP_ERR_NO_MEM;
    }

    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    s_netif = esp_netif_create_default_wifi_sta();

    wifi_init_config_t init_cfg = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&init_cfg));

    ESP_ERROR_CHECK(esp_event_handler_instance_register(
        WIFI_EVENT, ESP_EVENT_ANY_ID, &on_wifi_event, NULL, NULL));
    ESP_ERROR_CHECK(esp_event_handler_instance_register(
        IP_EVENT, IP_EVENT_STA_GOT_IP, &on_wifi_event, NULL, NULL));

    wifi_config_t wifi_cfg = {
        .sta = {
            .threshold.authmode = WIFI_AUTH_WPA2_PSK,
            .pmf_cfg = { .capable = true, .required = false },
        },
    };
    /* strncpy uten manuell nullterminering: feltene er nullstilt over og
     * kildene er kortere enn feltene for gyldige SSID/passord. */
    strncpy((char *)wifi_cfg.sta.ssid, CONFIG_WIFI_SSID, sizeof(wifi_cfg.sta.ssid) - 1);
    strncpy((char *)wifi_cfg.sta.password, CONFIG_WIFI_PASSWORD, sizeof(wifi_cfg.sta.password) - 1);

    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &wifi_cfg));
    ESP_ERROR_CHECK(esp_wifi_set_ps(WIFI_PS_NONE));  /* lavere latens for video */
    ESP_ERROR_CHECK(esp_wifi_start());

    ESP_LOGI(TAG, "Kobler til SSID \"%s\" …", CONFIG_WIFI_SSID);

    EventBits_t bits = xEventGroupWaitBits(
        s_wifi_events, WIFI_CONNECTED_BIT | WIFI_FAIL_BIT,
        pdFALSE, pdFALSE, portMAX_DELAY);

    if (bits & WIFI_CONNECTED_BIT) {
        return ESP_OK;
    }
    ESP_LOGE(TAG, "Kunne ikke koble til \"%s\" etter %d forsøk.", CONFIG_WIFI_SSID, WIFI_MAX_RETRY);
    return ESP_FAIL;
}
