/*
 * camera_pins.h
 *
 * Pinneoppsett for Freenove ESP32-S3-WROOM CAM (OV2640).
 *
 * ANTAKELSE: Verdiene gjelder Freenove ESP32-S3-WROOM CAM-kortet slik det
 * dokumenteres i Freenoves offisielle eksempelkode (CameraWebServer for
 * ESP32-S3). Kameraets databuss (D0..D7), SCCB (SDA/SCL), XCLK, PCLK, VSYNC
 * og HREF er fast rutet på kortet. Hvis du bruker et annet ESP32-S3-kort
 * (f.eks. XIAO ESP32S3 Sense eller ESP32-S3-EYE), MÅ disse endres mot
 * kortets datablad – ikke anta at de stemmer.
 *
 * PWDN og RESET er ikke ført ut på Freenove-kortet og settes til -1.
 */
#pragma once

#define CAM_PIN_PWDN   (-1)
#define CAM_PIN_RESET  (-1)
#define CAM_PIN_XCLK   15
#define CAM_PIN_SIOD    4   /* SCCB SDA */
#define CAM_PIN_SIOC    5   /* SCCB SCL */

#define CAM_PIN_D7     16   /* Y9 */
#define CAM_PIN_D6     17   /* Y8 */
#define CAM_PIN_D5     18   /* Y7 */
#define CAM_PIN_D4     12   /* Y6 */
#define CAM_PIN_D3     10   /* Y5 */
#define CAM_PIN_D2      8   /* Y4 */
#define CAM_PIN_D1      9   /* Y3 */
#define CAM_PIN_D0     11   /* Y2 */

#define CAM_PIN_VSYNC   6
#define CAM_PIN_HREF    7
#define CAM_PIN_PCLK   13
