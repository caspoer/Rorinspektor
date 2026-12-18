/*
 * camera.h — initiering og statusoppslag for OV2640-kameraet.
 */
#pragma once

#include "esp_err.h"
#include <stdbool.h>

/**
 * Initier kameraet med kompilert pinneoppsett og konfig fra Kconfig.
 * Velger rammestørrelse og antall rammebuffere ut fra om PSRAM er tilgjengelig.
 *
 * @return ESP_OK ved suksess, ellers feilkoden fra esp_camera_init().
 *         Kall ikke stream-/capture-funksjoner før dette returnerer ESP_OK.
 */
esp_err_t camera_start(void);

/** @return true hvis PSRAM ble funnet og brukes til rammebuffere. */
bool camera_has_psram(void);

/** @return menneskelesbart navn på aktiv rammestørrelse, f.eks. "VGA 640x480". */
const char *camera_framesize_name(void);
