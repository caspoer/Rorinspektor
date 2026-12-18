/*
 * status_led.h — onboard WS2812 RGB-statuslys.
 *
 * Viser systemtilstand med én adresserbar RGB-LED:
 *   RUN   : grønt (lyser) når Wi-Fi er tilkoblet, blinker blått mens den kobler
 *   ERROR : rødt (lyser) ved uopprettelig feil
 *   OFF   : av
 *
 * Driver WS2812 via RMT (led_strip-komponenten). En bakgrunnsoppgave oppdaterer
 * fargen ~3 ganger i sekundet og leser Wi-Fi-status selv, slik at lyset følger
 * frakobling/gjenoppkobling uten at andre moduler trenger å si fra.
 */
#pragma once

#include "esp_err.h"

typedef enum {
    STATUS_LED_OFF = 0,
    STATUS_LED_RUN,     /* normal drift: grønt tilkoblet, blått-blink ellers */
    STATUS_LED_ERROR,   /* rødt */
} status_led_state_t;

/**
 * Initier statuslyset og start bakgrunnsoppgaven.
 * Er lyset slått av i konfigurasjonen (CONFIG_STATUS_LED_ENABLE=n), gjør denne
 * ingenting og returnerer ESP_OK.
 *
 * @return ESP_OK ved suksess (eller når lyset er deaktivert), ellers feilkode.
 */
esp_err_t status_led_init(void);

/**
 * Sett ønsket tilstand. Trådsikker (enkelt atomært skriv). No-op hvis lyset
 * er deaktivert eller ikke initiert.
 */
void status_led_set(status_led_state_t state);
