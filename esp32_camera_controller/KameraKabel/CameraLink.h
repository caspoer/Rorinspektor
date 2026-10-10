#pragma once
#include <Arduino.h>

// Identical in both sketches. Little-endian header:
// "RCAM", version, type, sequence(2), payload length(4), CRC32(4).
namespace CameraLink {
constexpr uint32_t BAUD = 460800;
constexpr uint32_t MAX_FRAME = 48 * 1024;
constexpr uint8_t FRAME = 1, LIGHT = 2, PING = 3;
constexpr uint8_t JPEG = 0x81, ACK = 0x82, READY = 0x83, ERROR = 0xff;
struct Packet { uint8_t type; uint16_t sequence; uint32_t length; };
inline void put32(uint8_t *p, uint32_t n) {
  for (unsigned i=0;i<4;++i) p[i]=uint8_t(n>>(8*i));
}
inline uint32_t get32(const uint8_t *p) {
  return uint32_t(p[0]) | (uint32_t(p[1])<<8) | (uint32_t(p[2])<<16) | (uint32_t(p[3])<<24);
}
inline uint32_t crcUpdate(uint32_t crc,const uint8_t *data,size_t size) {
  while(size--) {
    crc ^= *data++;
    for(unsigned i=0;i<8;++i) crc=(crc>>1) ^ (0xedb88320u & (0u-(crc&1u)));
  }
  return crc;
}
inline uint32_t checksum(const uint8_t *header,const uint8_t *data,size_t size) {
  return ~crcUpdate(crcUpdate(0xffffffffu,header+4,8),data,size);
}
inline void encode(uint8_t *header,uint8_t type,uint16_t sequence,const uint8_t *data,uint32_t size) {
  memcpy(header,"RCAM",4);header[4]=1;header[5]=type;
  header[6]=uint8_t(sequence);header[7]=uint8_t(sequence>>8);
  put32(header+8,size);put32(header+12,checksum(header,data,size));
}
inline bool send(HardwareSerial &port,uint8_t type,uint16_t sequence,const uint8_t *data,uint32_t size) {
  uint8_t header[16];encode(header,type,sequence,data,size);
  if(port.write(header,sizeof(header))!=sizeof(header))return false;
  if(size && port.write(data,size)!=size)return false;
  port.flush(true); // Finish TX without clearing RX.
  return true;
}
inline bool readExact(HardwareSerial &port,uint8_t *data,uint32_t size,uint32_t started,uint32_t timeout) {
  uint32_t received=0;
  while(received<size && uint32_t(millis()-started)<timeout) {
    int available=port.available();
    if(available>0) {
      size_t count=size-received;
      if(count>size_t(available)) count=size_t(available);
      received+=port.read(data+received,count);
    } else delay(1);
  }
  return received==size;
}
inline bool receive(HardwareSerial &port,Packet &packet,uint8_t *data,uint32_t capacity,uint32_t timeout) {
  uint32_t started=millis();uint8_t header[16];unsigned matched=0;
  const char *magic="RCAM";
  while(matched<4 && uint32_t(millis()-started)<timeout) {
    if(port.available()) {
      uint8_t value=uint8_t(port.read());
      matched=value==uint8_t(magic[matched])?matched+1:(value=='R'?1:0);
    } else delay(1);
  }
  if(matched!=4)return false;
  memcpy(header,magic,4);
  if(!readExact(port,header+4,12,started,timeout) || header[4]!=1)return false;
  uint32_t length=get32(header+8);
  if(length>capacity)return false; // Never allocate from an untrusted wire length.
  if(!readExact(port,data,length,started,timeout))return false;
  if(get32(header+12)!=checksum(header,data,length))return false;
  packet={header[5],uint16_t(header[6]|(uint16_t(header[7])<<8)),length};
  return true;
}
}

