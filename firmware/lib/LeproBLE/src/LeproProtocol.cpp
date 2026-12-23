#include "LeproProtocol.h"

#include <stdio.h>
#include <string.h>

// mbedtls 4 made its AES API private: use Espressif's hardware AES driver,
// which does exactly the same thing.
#include "aes/esp_aes.h"

namespace lepro {

static const uint8_t BASE[16] = {0x34, 0xae, 0xb4, 0x35, 0x22, 0x13,
                                 0x0e, 0xcf, 0xf4, 0xd2, 0x52, 0x5e,
                                 0x6c, 0x29, 0x0b, 0xf9};
const uint8_t IV_HANDSHAKE[16] = {0x2c, 0x7e, 0xef, 0xe2, 0x94, 0x7e,
                                  0x63, 0x5d, 0xe0, 0x9c, 0x73, 0xbd,
                                  0x32, 0xed, 0xf3, 0xe3};
const uint8_t IV_DATA[16] = {0x50, 0xe2, 0x3b, 0x11, 0x1c, 0xc0, 0xae, 0x87,
                             0x31, 0xf5, 0xf3, 0xe7, 0x73, 0xab, 0xc4, 0x76};

void putU32BE(uint8_t* p, uint32_t v) {
  p[0] = v >> 24;
  p[1] = v >> 16;
  p[2] = v >> 8;
  p[3] = v;
}

uint32_t getU32BE(const uint8_t* p) {
  return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 |
         p[3];
}

static uint16_t getU16BE(const uint8_t* p) { return (uint16_t)(p[0] << 8 | p[1]); }

uint16_t crc16Arc(const uint8_t* data, size_t len) {
  uint16_t c = 0;
  for (size_t i = 0; i < len; i++) {
    c ^= data[i];
    for (int b = 0; b < 8; b++) c = (c & 1) ? (c >> 1) ^ 0xA001 : c >> 1;
  }
  return c;
}

void staticKey(const uint8_t mac[6], uint8_t key[16]) {
  memcpy(key, BASE, 16);
  memcpy(key, mac + 3, 3);
}

void sessionKey(const uint8_t mac[6], uint32_t r, uint8_t key[16]) {
  memcpy(key, BASE, 16);
  memcpy(key, mac + 3, 3);
  putU32BE(key + 3, r);
}

size_t encrypt(const uint8_t key[16], const uint8_t iv[16], const uint8_t* in,
               size_t len, uint8_t* out) {
  // PKCS#7: always adds between 1 and 16 bytes.
  size_t padded = (len & ~(size_t)15) + 16;
  uint8_t pad = padded - len;
  memcpy(out, in, len);
  memset(out + len, pad, pad);

  uint8_t ivCopy[16];  // the driver updates the IV: work on a copy
  memcpy(ivCopy, iv, 16);
  esp_aes_context ctx;
  esp_aes_init(&ctx);
  esp_aes_setkey(&ctx, key, 128);
  esp_aes_crypt_cbc(&ctx, ESP_AES_ENCRYPT, padded, ivCopy, out, out);
  esp_aes_free(&ctx);
  return padded;
}

int decrypt(const uint8_t key[16], const uint8_t iv[16], const uint8_t* in,
            size_t len, uint8_t* out) {
  if (len == 0 || len % 16) return -1;
  uint8_t ivCopy[16];
  memcpy(ivCopy, iv, 16);
  esp_aes_context ctx;
  esp_aes_init(&ctx);
  esp_aes_setkey(&ctx, key, 128);
  esp_aes_crypt_cbc(&ctx, ESP_AES_DECRYPT, len, ivCopy, in, out);
  esp_aes_free(&ctx);

  uint8_t pad = out[len - 1];
  if (pad == 0 || pad > 16) return -1;
  for (size_t i = len - pad; i < len; i++)
    if (out[i] != pad) return -1;
  return (int)(len - pad);
}

size_t buildFrame(uint16_t seq, uint16_t cmd, const uint8_t* payload,
                  size_t len, uint8_t* out, uint8_t flags) {
  out[2] = MAGIC;
  out[3] = flags;
  out[4] = seq >> 8;
  out[5] = seq;
  out[6] = cmd >> 8;
  out[7] = cmd;
  out[8] = len >> 8;
  out[9] = len;
  memcpy(out + HEADER_LEN, payload, len);
  uint16_t crc = crc16Arc(out + 2, HEADER_LEN - 2 + len);
  out[0] = crc >> 8;
  out[1] = crc;
  return HEADER_LEN + len;
}

void handshakePlain(uint16_t mtu, uint32_t r, uint32_t epoch,
                    uint8_t out[16]) {
  putU32BE(out + 0, 0x5A5AA5A5);
  putU32BE(out + 4, mtu - 3);  // max payload of one write
  putU32BE(out + 8, r);        // random value that goes into the session key
  putU32BE(out + 12, epoch);   // Unix time (the bulb has no clock)
}

Setup setupState(const uint8_t* data, size_t len) {
  // Company 0x504C (little-endian), flags, 2 bytes, MAC address...
  if (len < 11 || data[0] != 0x4C || data[1] != 0x50) return Setup::Unknown;
  if (data[2] == 0x20) return Setup::New;
  if (data[2] == 0xA0) return Setup::Done;
  return Setup::Unknown;
}

bool parseMac(const char* text, uint8_t out[6]) {
  unsigned v[6];
  if (sscanf(text, "%x:%x:%x:%x:%x:%x", &v[0], &v[1], &v[2], &v[3], &v[4],
             &v[5]) != 6)
    return false;
  for (int i = 0; i < 6; i++) {
    if (v[i] > 0xFF) return false;
    out[i] = v[i];
  }
  return true;
}

bool selfTest() {
  // Real frame captured between the iPhone app and a bulb:
  // {"d1":0}, R = 0x6B8B4567, seq 0x30, MAC fc:e8:c0:11:6d:16.
  static const uint8_t mac[6] = {0xfc, 0xe8, 0xc0, 0x11, 0x6d, 0x16};
  static const uint8_t expected[] = {
      0x2b, 0xdb, 0x5a, 0x50, 0x00, 0x30, 0x11, 0x00, 0x00, 0x10, 0x17, 0xc9, 0xc3,
      0x7c, 0xe6, 0x0b, 0x78, 0xbf, 0x31, 0x76, 0xc9, 0x50, 0x18, 0xf8, 0xb2, 0x99};
  const char* json = "{\"d1\":0}";
  const size_t n = strlen(json) + 1;
  uint8_t key[16], enc[32], frame[64], back[32];
  sessionKey(mac, 0x6B8B4567, key);
  size_t encLen = encrypt(key, IV_DATA, (const uint8_t*)json, n, enc);
  size_t fl = buildFrame(0x30, CMD_DP_SET, enc, encLen, frame);
  if (fl != sizeof(expected) || memcmp(frame, expected, fl) != 0) return false;
  int m = decrypt(key, IV_DATA, enc, encLen, back);
  return m == (int)n && memcmp(back, json, n) == 0;
}

int parseFrame(const uint8_t* buf, size_t len, Frame& f) {
  if (len < 3) return 0;
  if (buf[2] != MAGIC) return -1;
  if (len < HEADER_LEN) return 0;
  uint16_t plen = getU16BE(buf + 8);
  if (plen > 1024) return -1;
  if (len < HEADER_LEN + plen) return 0;
  f.flags = buf[3];
  f.seq = getU16BE(buf + 4);
  f.cmd = getU16BE(buf + 6);
  f.len = plen;
  f.payload = buf + HEADER_LEN;
  f.crcOk = crc16Arc(buf + 2, HEADER_LEN - 2 + plen) == getU16BE(buf);
  return HEADER_LEN + plen;
}

}  // namespace lepro
