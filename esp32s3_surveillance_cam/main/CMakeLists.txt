idf_component_register(
    SRCS
        "main.c"
        "camera.c"
        "wifi_sta.c"
        "stream_server.c"
        "status_led.c"
    INCLUDE_DIRS "."
    REQUIRES
        esp_wifi
        esp_netif
        esp_event
        esp_http_server
        esp_timer
        nvs_flash
        esp32-camera
        led_strip
)
