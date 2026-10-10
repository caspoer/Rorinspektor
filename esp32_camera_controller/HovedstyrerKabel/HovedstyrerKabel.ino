#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h>
#include "CameraLink.h"

// Generic classic ESP32 Dev Module (WROOM). Short cable, 3.3 V logic.
constexpr int CAMERA_RX = 16; // Camera GPIO14 (TX) -> Dev GPIO16 (RX).
constexpr int CAMERA_TX = 17; // Dev GPIO17 (TX) -> camera GPIO13 (RX).
#include "secrets.h"  // WIFI_NAME / WIFI_PASSWORD, ikke i git (se secrets.h.example)
WebServer server(80);
uint8_t *frameBuffer = nullptr;
uint16_t sequence = 0;
bool cameraConnected = false;
uint32_t lastGood = 0, lastAttempt = 0;
uint32_t framesReceived = 0, transferErrors = 0;

bool transact(uint8_t command,const uint8_t *payload,uint32_t length,uint8_t expected,CameraLink::Packet &reply) {
  lastAttempt=millis();
  while(Serial2.available()) Serial2.read();
  uint16_t current=++sequence;
  bool ok=CameraLink::send(Serial2,command,current,payload,length) &&
          CameraLink::receive(Serial2,reply,frameBuffer,CameraLink::MAX_FRAME,3500) &&
          reply.sequence==current && reply.type==expected;
  if(ok && expected!=CameraLink::JPEG) ok=reply.length==1 && frameBuffer[0]==1;
  if(ok){cameraConnected=true;lastGood=millis();}
  else {cameraConnected=false;++transferErrors;}
  return ok;
}

const char PAGE[] PROGMEM=R"HTML(
<!doctype html><html lang="no"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Rørinspektør – kablet kamera</title>
<style>
body{font:18px system-ui;background:#101820;color:#eef5f8;max-width:850px;margin:24px auto;padding:16px}
img{display:block;width:100%;min-height:180px;background:#060a0d;border-radius:12px;margin:20px 0}
button{font:inherit;padding:12px 18px;margin:4px;border:0;border-radius:8px;cursor:pointer}
#status{color:#9dd8ef}small{color:#bac6cf}
</style>
<h1>Rørinspektør</h1><p id="status">Venter på kamerabilde …</p>
<img id="video" alt="Venter på kamera">
<button id="toggle">Stopp video</button>
<button id="on">Lys i 10 sekunder</button><button id="off">Slå av lys</button>
<p id="message" role="status"></p>
<small>Kamera via kabel · 320 × 240 · én visning om gangen · ingen opptak</small>
<script>
const video=document.getElementById('video'),statusText=document.getElementById('status');
let paused=false,generation=0,objectURL=null;
function clearImage(){video.removeAttribute('src');if(objectURL)URL.revokeObjectURL(objectURL);objectURL=null;}
document.getElementById('toggle').onclick=()=>{
 paused=!paused;generation++;document.getElementById('toggle').textContent=paused?'Start video':'Stopp video';
 if(paused){clearImage();statusText.textContent='Video stoppet';}
};
async function frames(){
 const requestedGeneration=generation;
 if(!paused){
  try{
   const r=await fetch('/frame?t='+Date.now(),{cache:'no-store',signal:AbortSignal.timeout(6500)});
   if(!r.ok)throw Error(await r.text());
   const blob=await r.blob();
   if(!paused && requestedGeneration===generation){
    const next=URL.createObjectURL(blob),previous=objectURL;
    video.src=next;objectURL=next;if(previous)URL.revokeObjectURL(previous);
    statusText.textContent='Kamerabilde mottatt gjennom hovedstyreren';
   }
  }catch(e){if(!paused && requestedGeneration===generation){clearImage();statusText.textContent='Ingen nye bilder – kontroller kamera og kabel';}}
 }
 setTimeout(frames,paused?300:150);
}
async function light(on){
 const message=document.getElementById('message');
 try{const r=await fetch('/light?on='+on,{method:'POST',signal:AbortSignal.timeout(10000)});
 if(!r.ok)throw Error(await r.text());
 message.textContent=on?'Lys slått på i opptil omtrent 10 sekunder.':'Lys slått av.';
 }catch(e){message.textContent='Lyskommando feilet: '+e.message;}
}
document.getElementById('on').onclick=()=>light(1);
document.getElementById('off').onclick=()=>light(0);
frames();
</script></html>
)HTML";

void setup() {
  Serial.begin(115200);
  frameBuffer=static_cast<uint8_t *>(malloc(CameraLink::MAX_FRAME));
  if(!frameBuffer){Serial.println("For lite RAM til kamerabuffer");while(true)delay(1000);}
  Serial2.setRxBufferSize(4096);
  Serial2.begin(CameraLink::BAUD,SERIAL_8N1,CAMERA_RX,CAMERA_TX);
  WiFi.mode(WIFI_AP);
  IPAddress address(192,168,4,1);
  if(!WiFi.softAPConfig(address,address,IPAddress(255,255,255,0)) ||
     !WiFi.softAP(WIFI_NAME,WIFI_PASSWORD,6,false,4)) {
    Serial.println("Kunne ikke starte Wi-Fi");while(true)delay(1000);
  }
  server.on("/",HTTP_GET,[](){server.send_P(200,"text/html; charset=utf-8",PAGE);});
  server.on("/frame",HTTP_GET,[](){
    CameraLink::Packet reply={};
    server.sendHeader("Cache-Control","no-store");
    if(!transact(CameraLink::FRAME,nullptr,0,CameraLink::JPEG,reply)) {
      server.send(503,"text/plain","Kamera svarte ikke med et gyldig bilde");return;
    }
    if(reply.length<4 || frameBuffer[0]!=0xff || frameBuffer[1]!=0xd8 ||
       frameBuffer[reply.length-2]!=0xff || frameBuffer[reply.length-1]!=0xd9) {
      ++transferErrors;cameraConnected=false;
      server.send(502,"text/plain","Ugyldig JPEG-bilde");return;
    }
    ++framesReceived;
    server.setContentLength(reply.length);
    server.send(200,"image/jpeg","");
    WiFiClient client=server.client();
    uint32_t sent=0,started=millis();
    while(sent<reply.length && client.connected() && uint32_t(millis()-started)<4000) {
      size_t chunk=reply.length-sent;if(chunk>1024)chunk=1024;
      size_t written=client.write(frameBuffer+sent,chunk);
      if(!written)break;sent+=written;delay(0);
    }
    if(sent!=reply.length)client.stop();
  });
  server.on("/light",HTTP_POST,[](){
    if(!server.hasArg("on") || (server.arg("on")!="0" && server.arg("on")!="1")) {
      server.send(400,"text/plain","Ugyldig lyskommando");return;
    }
    uint8_t value=server.arg("on")=="1"?1:0;CameraLink::Packet reply={};
    bool ok=transact(CameraLink::LIGHT,&value,1,CameraLink::ACK,reply);
    server.send(ok?200:503,"text/plain",ok?"OK":"Kamera svarte ikke");
  });
  server.on("/status",HTTP_GET,[](){
    bool online=cameraConnected && uint32_t(millis()-lastGood)<10000;
    String body=String("{\"online\":")+(online?"true":"false")+
      ",\"transport\":\"uart\",\"frames\":"+String(framesReceived)+
      ",\"errors\":"+String(transferErrors)+"}";
    server.sendHeader("Cache-Control","no-store");server.send(200,"application/json",body);
  });
  server.onNotFound([](){server.send(404,"text/plain","Not found");});
  server.begin();
  Serial.println("KABLET kamera: RX16, TX17, 460800 baud. Åpne http://192.168.4.1");
}

void loop() {
  server.handleClient();
  if(uint32_t(millis()-lastAttempt)>5000) {
    CameraLink::Packet reply={};transact(CameraLink::PING,nullptr,0,CameraLink::READY,reply);
  }
  delay(2);
}
