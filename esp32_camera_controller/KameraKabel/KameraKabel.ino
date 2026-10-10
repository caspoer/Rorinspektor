#include <Arduino.h>
#include "esp_camera.h"
#include "CameraLink.h"

// AI-Thinker ESP32-CAM / OV2640. No microSD; GPIO13/14 belong to UART.
constexpr int LINK_RX=13,LINK_TX=14,LIGHT_PIN=4;
bool cameraReady=false,lightOn=false;
uint32_t lightStarted=0;

void switchLight(bool on) {
  lightOn=on;lightStarted=millis();digitalWrite(LIGHT_PIN,on?HIGH:LOW);
}

bool initCamera() {
  camera_config_t c={};
  c.ledc_channel=LEDC_CHANNEL_0;c.ledc_timer=LEDC_TIMER_0;
  c.pin_d0=5;c.pin_d1=18;c.pin_d2=19;c.pin_d3=21;
  c.pin_d4=36;c.pin_d5=39;c.pin_d6=34;c.pin_d7=35;
  c.pin_xclk=0;c.pin_pclk=22;c.pin_vsync=25;c.pin_href=23;
  c.pin_sccb_sda=26;c.pin_sccb_scl=27;c.pin_pwdn=32;c.pin_reset=-1;
  c.xclk_freq_hz=20000000;c.pixel_format=PIXFORMAT_JPEG;
  c.frame_size=FRAMESIZE_QVGA;c.jpeg_quality=18;c.fb_count=1;
  c.fb_location=psramFound()?CAMERA_FB_IN_PSRAM:CAMERA_FB_IN_DRAM;
  c.grab_mode=CAMERA_GRAB_WHEN_EMPTY;
  esp_err_t result=esp_camera_init(&c);
  if(result!=ESP_OK){Serial.printf("Kamerafeil: 0x%x\n",result);return false;}
  return true;
}

void respondError(uint16_t sequence,uint8_t code) {
  CameraLink::send(Serial1,CameraLink::ERROR,sequence,&code,1);
}

void handleRequest(const CameraLink::Packet &request,const uint8_t *payload) {
  if(!cameraReady){respondError(request.sequence,1);return;}
  uint8_t ok=1;
  if(request.type==CameraLink::PING && request.length==0) {
    CameraLink::send(Serial1,CameraLink::READY,request.sequence,&ok,1);
  } else if(request.type==CameraLink::LIGHT && request.length==1 && payload[0]<=1) {
    switchLight(payload[0]==1);
    CameraLink::send(Serial1,CameraLink::ACK,request.sequence,&ok,1);
  } else if(request.type==CameraLink::FRAME && request.length==0) {
    // Discard the pending single-buffer frame so the next capture is fresh.
    camera_fb_t *old=esp_camera_fb_get();
    if(old)esp_camera_fb_return(old);
    camera_fb_t *frame=esp_camera_fb_get();
    if(!frame){respondError(request.sequence,2);return;}
    if(frame->format!=PIXFORMAT_JPEG || frame->len>CameraLink::MAX_FRAME) {
      esp_camera_fb_return(frame);respondError(request.sequence,3);return;
    }
    CameraLink::send(Serial1,CameraLink::JPEG,request.sequence,frame->buf,frame->len);
    esp_camera_fb_return(frame);
  } else respondError(request.sequence,4);
}

void setup() {
  Serial.begin(115200);
  pinMode(LIGHT_PIN,OUTPUT);switchLight(false);
  Serial1.setRxBufferSize(256);
  Serial1.begin(CameraLink::BAUD,SERIAL_8N1,LINK_RX,LINK_TX);
  cameraReady=initCamera();
  Serial.println("KABLET kamera: RX13, TX14, 460800 baud. Wi-Fi brukes ikke på kameraet.");
}

void loop() {
  if(lightOn && uint32_t(millis()-lightStarted)>=10000)switchLight(false);
  if(Serial1.available()) {
    CameraLink::Packet request={};uint8_t payload[8];
    if(CameraLink::receive(Serial1,request,payload,sizeof(payload),250))handleRequest(request,payload);
  }
  delay(1);
}
