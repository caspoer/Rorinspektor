/*
 * camera.c — OV2640-initiering for Freenove ESP32-S3-WROOM CAM.
 */
#include "camera.h"
#include "camera_pins.h"
#include "sdkconfig.h"

#include "esp_camera.h"
#include "esp_heap_caps.h"
#include "esp_log.h"

static const char *TAG = "camera";

static bool s_has_psram = false;
static framesize_t s_framesize = FRAMESIZE_QVGA;

bool camera_has_psram(void)
{
    return s_has_psram;
}

const char *camera_framesize_name(void)
{
    switch (s_framesize) {
    case FRAMESIZE_QVGA: return "QVGA 320x240";
    case FRAMESIZE_VGA:  return "VGA 640x480";
    case FRAMESIZE_SVGA: return "SVGA 800x600";
    case FRAMESIZE_XGA:  return "XGA 1024x768";
    case FRAMESIZE_HD:   return "HD 1280x720";
    case FRAMESIZE_SXGA: return "SXGA 1280x1024";
    case FRAMESIZE_UXGA: return "UXGA 1600x1200";
    default:             return "ukjent";
    }
}

esp_err_t camera_start(void)
{
    /* PSRAM kreves for større rammer og dobbel buffer. Uten PSRAM faller vi
     * tilbake til QVGA i intern RAM slik at firmwaren fortsatt fungerer.
     * heap_caps_get_total_size(MALLOC_CAP_SPIRAM) > 0 betyr at PSRAM er funnet
     * og lagt til heapen; fungerer uavhengig av esp_psram-komponenten. */
    s_has_psram = (heap_caps_get_total_size(MALLOC_CAP_SPIRAM) > 0);

    const camera_config_t config = {
        .pin_pwdn     = CAM_PIN_PWDN,
        .pin_reset    = CAM_PIN_RESET,
        .pin_xclk     = CAM_PIN_XCLK,
        .pin_sccb_sda = CAM_PIN_SIOD,
        .pin_sccb_scl = CAM_PIN_SIOC,
        .pin_d7       = CAM_PIN_D7,
        .pin_d6       = CAM_PIN_D6,
        .pin_d5       = CAM_PIN_D5,
        .pin_d4       = CAM_PIN_D4,
        .pin_d3       = CAM_PIN_D3,
        .pin_d2       = CAM_PIN_D2,
        .pin_d1       = CAM_PIN_D1,
        .pin_d0       = CAM_PIN_D0,
        .pin_vsync    = CAM_PIN_VSYNC,
        .pin_href     = CAM_PIN_HREF,
        .pin_pclk     = CAM_PIN_PCLK,

        .xclk_freq_hz = 20000000,              /* 20 MHz XCLK, standard for OV2640 */
        .ledc_timer   = LEDC_TIMER_0,
        .ledc_channel = LEDC_CHANNEL_0,

        .pixel_format = PIXFORMAT_JPEG,        /* JPEG direkte fra sensor → ingen konvertering */
        .frame_size   = s_has_psram ? FRAMESIZE_VGA : FRAMESIZE_QVGA,
        .jpeg_quality = CONFIG_CAM_JPEG_QUALITY,
        .fb_count     = s_has_psram ? 2 : 1,
        .fb_location  = s_has_psram ? CAMERA_FB_IN_PSRAM : CAMERA_FB_IN_DRAM,
        .grab_mode    = s_has_psram ? CAMERA_GRAB_LATEST : CAMERA_GRAB_WHEN_EMPTY,
    };

    esp_err_t err = esp_camera_init(&config);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "esp_camera_init feilet: 0x%x (%s). "
                      "Sjekk flexkabel, kortvalg og 5 V-forsyning.",
                 err, esp_err_to_name(err));
        return err;
    }

    s_framesize = config.frame_size;

    /* Sensoren kan justeres etter init. Speil/roter settes konservativt;
     * juster ved behov mot faktisk montering i røret. */
    sensor_t *sensor = esp_camera_sensor_get();
    if (sensor != NULL) {
        sensor->set_vflip(sensor, 0);
        sensor->set_hmirror(sensor, 0);
    } else {
        ESP_LOGW(TAG, "esp_camera_sensor_get() ga NULL; hopper over sensorjustering.");
    }

    ESP_LOGI(TAG, "Kamera klart. PSRAM: %s, rammestørrelse: %s, JPEG-kvalitet: %d",
             s_has_psram ? "ja" : "nei", camera_framesize_name(), CONFIG_CAM_JPEG_QUALITY);
    return ESP_OK;
}
