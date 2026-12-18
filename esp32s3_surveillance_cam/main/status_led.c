/*
 * status_led.c — WS2812 RGB-statuslys via RMT (led_strip).
 */
#include "status_led.h"
#include "sdkconfig.h"

#if CONFIG_STATUS_LED_ENABLE

#include "wifi_sta.h"

#include "led_strip.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static const char *TAG = "statusled";

#define LED_GPIO       CONFIG_STATUS_LED_GPIO
#define LED_BRIGHTNESS CONFIG_STATUS_LED_BRIGHTNESS  /* 1..255, holdt lavt for å unngå blending */

static led_strip_handle_t    s_strip = NULL;
static volatile status_led_state_t s_state = STATUS_LED_OFF;

static void led_set_rgb(uint8_t r, uint8_t g, uint8_t b)
{
    if (s_strip == NULL) {
        return;
    }
    /* Feil her er ikke kritisk for driften; logg lavt og fortsett. */
    esp_err_t err = led_strip_set_pixel(s_strip, 0, r, g, b);
    if (err == ESP_OK) {
        err = led_strip_refresh(s_strip);
    }
    if (err != ESP_OK) {
        ESP_LOGD(TAG, "LED-oppdatering feilet: 0x%x", err);
    }
}

static void led_task(void *arg)
{
    bool blink = false;
    while (true) {
        switch (s_state) {
        case STATUS_LED_OFF:
            led_set_rgb(0, 0, 0);
            break;
        case STATUS_LED_ERROR:
            led_set_rgb(LED_BRIGHTNESS, 0, 0);   /* rødt */
            break;
        case STATUS_LED_RUN:
        default:
            if (wifi_sta_is_connected()) {
                led_set_rgb(0, LED_BRIGHTNESS, 0);        /* grønt, lyser */
            } else {
                blink = !blink;
                led_set_rgb(0, 0, blink ? LED_BRIGHTNESS : 0);  /* blått-blink */
            }
            break;
        }
        vTaskDelay(pdMS_TO_TICKS(300));
    }
}

esp_err_t status_led_init(void)
{
    const led_strip_config_t strip_config = {
        .strip_gpio_num   = LED_GPIO,
        .max_leds         = 1,
        .led_pixel_format = LED_PIXEL_FORMAT_GRB,  /* WS2812 */
        .led_model        = LED_MODEL_WS2812,
        .flags.invert_out = false,
    };

    const led_strip_rmt_config_t rmt_config = {
        .clk_src       = RMT_CLK_SRC_DEFAULT,
        .resolution_hz = 10 * 1000 * 1000,   /* 10 MHz */
        .flags.with_dma = false,
    };

    esp_err_t err = led_strip_new_rmt_device(&strip_config, &rmt_config, &s_strip);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "led_strip-init på GPIO%d feilet: 0x%x (%s)",
                 LED_GPIO, err, esp_err_to_name(err));
        s_strip = NULL;
        return err;
    }

    led_strip_clear(s_strip);

    BaseType_t ok = xTaskCreate(led_task, "status_led", 2560, NULL, 2, NULL);
    if (ok != pdPASS) {
        ESP_LOGE(TAG, "Kunne ikke starte LED-oppgave");
        led_strip_del(s_strip);
        s_strip = NULL;
        return ESP_ERR_NO_MEM;
    }

    ESP_LOGI(TAG, "Statuslys aktivt på GPIO%d", LED_GPIO);
    return ESP_OK;
}

void status_led_set(status_led_state_t state)
{
    s_state = state;
}

#else  /* CONFIG_STATUS_LED_ENABLE */

esp_err_t status_led_init(void) { return ESP_OK; }
void status_led_set(status_led_state_t state) { (void)state; }

#endif /* CONFIG_STATUS_LED_ENABLE */
