// Declarations shared by the modules of the bridge.
#pragma once
#include <Arduino.h>
#include <LeproBulb.h>

#include <vector>

#define APP_VERSION "0.2.0"

// ------------------------------------------------------------------- bulbs
namespace bridge {

// The C3 keeps one connection open per bulb: its Bluetooth stack accepts 3
// (CONFIG_BT_NIMBLE_MAX_CONNECTIONS).
constexpr int MAX_BULBS = 3;

struct Slot {
  LeproBulb* bulb;
  String name;
  NimBLEAddress addr;      // seen in the last scan
  bool addrKnown = false;
  int rssi = 0;
  uint32_t lastSeen = 0;   // millis() of the last advertisement received
  uint32_t nextTry = 0;    // next connection attempt
  uint8_t blinkSteps = 0;  // > 0 while "Blink" runs
  bool blinkRestore = false;
  uint32_t blinkAt = 0;
};

struct Found {  // bulb nearby, not added yet
  String mac;
  uint8_t addrType;
  int rssi;
  uint32_t lastSeen;
};

void begin();
void loop();

int count();
Slot& at(int i);
int find(const String& mac);  // -1 if absent

bool add(const String& mac, const String& name);
bool remove(const String& mac);
bool rename(const String& mac, const String& name);
void identify(int i);

void startDiscovery(uint32_t ms = 20000);
bool discovering();
std::vector<Found> nearby();  // recent advertisements, not added

void toggleAll();
void nextColourAll();
const char* linkName(const Slot& s);  // "offline" | "connecting" | "ready"

}  // namespace bridge

// ----------------------------------------------------------------- network
namespace net {
void begin();
void loop();
bool isAP();             // true: setup network open
bool connected();        // true: connected to the home Wi-Fi
String ssid();           // network joined (or created)
String ip();
const char* hostname();  // "lepro": http://lepro.local
String setupPassword();  // password of the setup network
void startSetup();       // open the setup network
bool saveWifi(const String& ssid, const String& pass);  // then restarts
void forgetWifi();
}  // namespace net

// ------------------------------------------------------------ page and API
namespace web {
void begin();
void loop();
}  // namespace web

// ---------------------------------------------------------- serial console
namespace console {
void loop();
}  // namespace console

// Cleans a name typed by the user (no quotes, 32 bytes max, UTF-8 kept whole).
String cleanName(const String& in);
