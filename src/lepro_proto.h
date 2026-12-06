// Protocole Bluetooth de l'ampoule Lepro B1, retrouvé dans libiot-core.so
// (app Android com.lepro.home) et vérifié sur des captures nRF Connect.
//
// Trame :  [CRC16 BE][5A][flags][seq BE][cmd BE][len BE][payload]
//          le CRC (CRC-16/ARC) couvre tout ce qui suit lui-même.
// Payload : toujours AES-128-CBC + padding PKCS7 (ACK et journal compris).
#pragma once
#include <stddef.h>
#include <stdint.h>

namespace lepro {

constexpr uint16_t CMD_SEARCH = 0x1000;     // poignée de main (app -> ampoule)
constexpr uint16_t CMD_DEVINFO = 0x1001;    // réponse : infos de l'ampoule
constexpr uint16_t CMD_BOND = 0x1002;       // demande d'appairage logique
constexpr uint16_t CMD_BOND_REPLY = 0x1003; // réponse au bond (u32 statut)
constexpr uint16_t CMD_DEVINFO_ALT = 0x1005;
constexpr uint16_t CMD_LOG = 0x2000;        // journal interne de l'ampoule (texte)
constexpr uint16_t CMD_DP_SET = 0x1100;     // commande JSON (app -> ampoule)
constexpr uint16_t CMD_ACK = 0x1101;        // accusé de réception (u32 chiffré, 0 = OK)
constexpr uint16_t CMD_DP_REPORT = 0x1103;  // état JSON (ampoule -> app)

constexpr size_t HEADER_LEN = 10;  // CRC(2) + 5A + flags + seq(2) + cmd(2) + len(2)
constexpr uint8_t MAGIC = 0x5A;
constexpr uint8_t FLAGS_SINGLE = 0x50;

extern const uint8_t IV_HANDSHAKE[16];
extern const uint8_t IV_DATA[16];

uint16_t crc16Arc(const uint8_t* data, size_t len);

// Clé de la poignée de main : MAC[3..5] + BASE[3..15].
void staticKey(const uint8_t mac[6], uint8_t key[16]);
// Clé de session : MAC[3..5] + R (u32 big-endian) + BASE[7..15].
void sessionKey(const uint8_t mac[6], uint32_t r, uint8_t key[16]);

// AES-128-CBC avec PKCS7. `out` doit pouvoir contenir len + 16 octets.
size_t encrypt(const uint8_t key[16], const uint8_t iv[16], const uint8_t* in,
               size_t len, uint8_t* out);
// Renvoie la longueur du clair, ou -1 si la taille ou le padding est invalide.
int decrypt(const uint8_t key[16], const uint8_t iv[16], const uint8_t* in,
            size_t len, uint8_t* out);

// Construit une trame complète dans `out` (HEADER_LEN + len octets).
size_t buildFrame(uint16_t seq, uint16_t cmd, const uint8_t* payload,
                  size_t len, uint8_t* out, uint8_t flags = FLAGS_SINGLE);

struct Frame {
  uint8_t flags;
  uint16_t seq;
  uint16_t cmd;
  uint16_t len;
  const uint8_t* payload;
  bool crcOk;
};

// Cherche une trame au début de `buf`.
// Renvoie le nombre d'octets consommés (trame remplie), 0 s'il manque des
// octets, ou -1 si le début ne ressemble pas à une trame (jeter 1 octet).
int parseFrame(const uint8_t* buf, size_t len, Frame& f);

void putU32BE(uint8_t* p, uint32_t v);
uint32_t getU32BE(const uint8_t* p);

}  // namespace lepro
