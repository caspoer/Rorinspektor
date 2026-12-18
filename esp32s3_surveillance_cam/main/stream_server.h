/*
 * stream_server.h — HTTP-servere for video og kontroll.
 *
 * To separate httpd-instanser, som i det eksisterende kamerakontrolleroppsettet:
 *   - kontrollserver (port 80): "/", "/capture", "/status"
 *   - streamserver  (port 81): "/stream" (MJPEG)
 *
 * Streamen holder sin tråd opptatt mens klienten er tilkoblet. Å skille den
 * fra kontrollserveren sikrer at stillbilde og status fortsatt svarer mens
 * video kjører.
 */
#pragma once

#include "esp_err.h"

/**
 * Start begge HTTP-serverne.
 *
 * @return ESP_OK hvis begge startet og alle URI-handlere ble registrert.
 *         Ved feil stoppes en eventuelt startet server før retur.
 */
esp_err_t stream_server_start(void);
