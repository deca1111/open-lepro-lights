// Déclarations partagées entre les modules du pont.
#pragma once
#include <Arduino.h>
#include <LeproBulb.h>

#include <vector>

#define APP_VERSION "0.2.0"

// ---------------------------------------------------------------- ampoules
namespace bridge {

// Le C3 garde une connexion ouverte par ampoule : sa pile Bluetooth en
// accepte 3 (CONFIG_BT_NIMBLE_MAX_CONNECTIONS).
constexpr int MAX_BULBS = 3;

struct Slot {
  LeproBulb* bulb;
  String name;
  NimBLEAddress addr;      // vue au dernier scan
  bool addrKnown = false;
  int rssi = 0;
  uint32_t lastSeen = 0;   // millis() de la dernière annonce reçue
  uint32_t nextTry = 0;    // prochaine tentative de connexion
  uint8_t blinkSteps = 0;  // > 0 pendant « Identifier »
  bool blinkRestore = false;
  uint32_t blinkAt = 0;
};

struct Found {  // ampoule à proximité, pas encore ajoutée
  String mac;
  uint8_t addrType;
  int rssi;
  uint32_t lastSeen;
};

void begin();
void loop();

int count();
Slot& at(int i);
int find(const String& mac);  // -1 si absente

bool add(const String& mac, const String& name);
bool remove(const String& mac);
bool rename(const String& mac, const String& name);
void identify(int i);

void startDiscovery(uint32_t ms = 20000);
bool discovering();
std::vector<Found> nearby();  // annonces récentes, non ajoutées

void toggleAll();
void nextColourAll();
const char* linkName(const Slot& s);  // "offline" | "connecting" | "ready"

}  // namespace bridge

// ------------------------------------------------------------------ réseau
namespace net {
void begin();
void loop();
bool isAP();             // true : réseau de configuration ouvert
bool connected();        // true : connecté au Wi-Fi de la maison
String ssid();           // réseau rejoint (ou créé)
String ip();
const char* hostname();  // « lepro » : http://lepro.local
String setupPassword();  // mot de passe du réseau de configuration
void startSetup();       // ouvrir le réseau de configuration
bool saveWifi(const String& ssid, const String& pass);  // puis redémarre
void forgetWifi();
}  // namespace net

// ------------------------------------------------------------- page et API
namespace web {
void begin();
void loop();
}  // namespace web

// ---------------------------------------------------------- console série
namespace console {
void loop();
}  // namespace console

// Nettoie un nom saisi par l'utilisateur (pas de guillemets, 32 octets max, UTF-8 préservé).
String cleanName(const String& in);
