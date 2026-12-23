// LeproProtocol: frame format of the Lepro Bluetooth bulbs (B1...).
//
// Independent of the Bluetooth stack: builds and parses frames, encrypts and
// decrypts. See docs/PROTOCOL.md for the full description.
//
// Frame:   [CRC16 BE][5A][flags][seq BE][cmd BE][len BE][payload]
//          the CRC (CRC-16/ARC) covers everything after itself.
// Payload: always AES-128-CBC with PKCS#7 padding.
#pragma once
#include <stddef.h>
#include <stdint.h>

namespace lepro {

// Commands (central -> bulb, then the bulb's reply)
constexpr uint16_t CMD_SEARCH = 0x1000;      // handshake
constexpr uint16_t CMD_DEVINFO = 0x1001;     //   reply: device information
constexpr uint16_t CMD_BOND = 0x1002;        // sets up a new bulb, once
constexpr uint16_t CMD_BOND_REPLY = 0x1003;  //   reply: u32 status
constexpr uint32_t STATUS_ALREADY_BONDED = 7;
constexpr uint16_t CMD_UNBOND = 0x1004;      // back to a new bulb
constexpr uint16_t CMD_UNBOND_REPLY = 0x1005;  //   reply: u32 status
constexpr uint16_t CMD_DP_SET = 0x1100;      // write data points (JSON)
constexpr uint16_t CMD_ACK = 0x1101;         //   reply: u32 status, 0 = OK
constexpr uint16_t CMD_DP_QUERY = 0x1102;    // read data points
constexpr uint16_t CMD_DP_REPORT = 0x1103;   //   reply: JSON of the values
constexpr uint16_t CMD_LOG = 0x2000;         // bulb's internal debug log

constexpr size_t HEADER_LEN = 10;
constexpr uint8_t MAGIC = 0x5A;
constexpr uint8_t FLAGS_SINGLE = 0x50;

extern const uint8_t IV_HANDSHAKE[16];
extern const uint8_t IV_DATA[16];

uint16_t crc16Arc(const uint8_t* data, size_t len);

// Handshake key: MAC[3..5] + constant.
void staticKey(const uint8_t mac[6], uint8_t key[16]);
// Session key: MAC[3..5] + R (u32 big-endian, chosen by us) + constant.
void sessionKey(const uint8_t mac[6], uint32_t r, uint8_t key[16]);

// AES-128-CBC with PKCS#7. `out` must hold len + 16 bytes.
size_t encrypt(const uint8_t key[16], const uint8_t iv[16], const uint8_t* in,
               size_t len, uint8_t* out);
// Returns the plaintext length, or -1 if the size or padding is invalid.
int decrypt(const uint8_t key[16], const uint8_t iv[16], const uint8_t* in,
            size_t len, uint8_t* out);

// Builds a complete frame in `out` (HEADER_LEN + len bytes).
size_t buildFrame(uint16_t seq, uint16_t cmd, const uint8_t* payload,
                  size_t len, uint8_t* out, uint8_t flags = FLAGS_SINGLE);

// Plaintext of the handshake (16 bytes).
void handshakePlain(uint16_t mtu, uint32_t r, uint32_t epoch,
                    uint8_t out[16]);

struct Frame {
  uint8_t flags;
  uint16_t seq;
  uint16_t cmd;
  uint16_t len;
  const uint8_t* payload;
  bool crcOk;
};

// Looks for a frame at the start of `buf`.
// Returns the number of bytes used (frame filled in), 0 if bytes are missing,
// or -1 if the start does not look like a frame (drop 1 byte and retry).
int parseFrame(const uint8_t* buf, size_t len, Frame& f);

void putU32BE(uint8_t* p, uint32_t v);
uint32_t getU32BE(const uint8_t* p);

// What an advertising bulb says about itself. New = new or reset, blinking
// blue: it must receive CMD_BOND once before it works.
enum class Setup : uint8_t { Unknown, New, Done };
// `data`: the advertised manufacturer data, company id included.
Setup setupState(const uint8_t* data, size_t len);

// "fc:e8:c0:11:6d:16" -> 6 bytes. Returns false if the format is invalid.
bool parseMac(const char* text, uint8_t out[6]);

// Checks the crypto against a real captured frame. true = all good.
bool selfTest();

}  // namespace lepro
