/*
 * wifi_sta.h — Wi-Fi i station-modus med automatisk gjenoppkobling.
 */
#pragma once

#include "esp_err.h"
#include <stdbool.h>

/**
 * Start Wi-Fi i station-modus og koble til nettet fra Kconfig
 * (CONFIG_WIFI_SSID / CONFIG_WIFI_PASSWORD).
 *
 * Blokkerer inntil første tilkobling lykkes eller maks antall forsøk er nådd.
 * Etter oppstart håndteres frakobling/gjenoppkobling automatisk i bakgrunnen.
 *
 * @return ESP_OK hvis tilkoblet (IP mottatt), ESP_FAIL hvis alle forsøk feilet.
 */
esp_err_t wifi_sta_start(void);

/** @return true hvis stasjonen for øyeblikket har IP-adresse. */
bool wifi_sta_is_connected(void);

/**
 * Skriv gjeldende IPv4-adresse som nullterminert streng til buf.
 * Ved ingen forbindelse skrives "0.0.0.0".
 *
 * @param buf     målbuffer
 * @param buf_len størrelse på buf (minst 16 byte anbefalt)
 */
void wifi_sta_get_ip(char *buf, size_t buf_len);
