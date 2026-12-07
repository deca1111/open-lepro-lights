// LeproProtocol : format des trames Bluetooth des ampoules Lepro (B1...).
//
// Indépendant de la pile Bluetooth : construit et lit des trames, chiffre et
// déchiffre. Voir docs/PROTOCOL.md pour la description complète.
//
// Trame :  [CRC16 BE][5A][flags][seq BE][cmd BE][len BE][payload]
//          le CRC (CRC-16/ARC) couvre tout ce qui suit lui-même.
// Payload : toujours AES-128-CBC + padding PKCS7.
#pragma once
#include <stddef.h>
#include <stdint.h>

namespace lepro {

// Commandes (app -> ampoule, puis la réponse de l'ampoule)
constexpr uint16_t CMD_SEARCH = 0x1000;      // poignée de main
constexpr uint16_t CMD_DEVINFO = 0x1001;     //   réponse : infos de l'ampoule
constexpr uint16_t CMD_BOND = 0x1002;        // appairage logique (inutile)
constexpr uint16_t CMD_BOND_REPLY = 0x1003;  //   réponse : u32 statut
constexpr uint16_t CMD_DEVINFO_ALT = 0x1005; // vue sur d'anciennes captures
constexpr uint16_t CMD_DP_SET = 0x1100;      // écrire des points de données (JSON)
constexpr uint16_t CMD_ACK = 0x1101;         //   réponse : u32 statut, 0 = OK
constexpr uint16_t CMD_DP_QUERY = 0x1102;    // lire des points de données
constexpr uint16_t CMD_DP_REPORT = 0x1103;   //   réponse : JSON des valeurs
constexpr uint16_t CMD_LOG = 0x2000;         // journal interne de l'ampoule

constexpr size_t HEADER_LEN = 10;
constexpr uint8_t MAGIC = 0x5A;
constexpr uint8_t FLAGS_SINGLE = 0x50;

extern const uint8_t IV_HANDSHAKE[16];
extern const uint8_t IV_DATA[16];

uint16_t crc16Arc(const uint8_t* data, size_t len);

// Clé de la poignée de main : MAC[3..5] + constante.
void staticKey(const uint8_t mac[6], uint8_t key[16]);
// Clé de session : MAC[3..5] + R (u32 big-endian, choisi par nous) + constante.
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

// Contenu en clair de la poignée de main (16 octets).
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

// Cherche une trame au début de `buf`.
// Renvoie le nombre d'octets consommés (trame remplie), 0 s'il manque des
// octets, ou -1 si le début ne ressemble pas à une trame (jeter 1 octet).
int parseFrame(const uint8_t* buf, size_t len, Frame& f);

void putU32BE(uint8_t* p, uint32_t v);
uint32_t getU32BE(const uint8_t* p);

// "fc:e8:c0:11:6d:16" -> 6 octets. Renvoie false si le format est invalide.
bool parseMac(const char* text, uint8_t out[6]);

// Vérifie la crypto sur une vraie trame capturée. true = tout est bon.
bool selfTest();

}  // namespace lepro
