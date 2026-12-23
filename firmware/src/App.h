// Declarations shared by the modules of the bridge.
#pragma once
#include <Arduino.h>
#include <LeproBulb.h>

#include <vector>

#define APP_VERSION "0.3.0"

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
  lepro::Setup setup = lepro::Setup::Unknown;  // from its advertisements
  bool mayBond = false;    // new when the user added it: to be set up once
  bool setUpHere = false;  // set up by this bridge: reset it when removed
  uint8_t blinkSteps = 0;  // > 0 while "Blink" runs
  bool blinkRestore = false;
  uint32_t blinkAt = 0;
};

struct Found {  // bulb nearby, not added yet
  String mac;
  uint8_t addrType;
  int rssi;
  uint32_t lastSeen;
  lepro::Setup setup;
};

void begin();
void loop();

int count();
Slot& at(int i);
int find(const String& mac);  // -1 if absent

bool add(const String& mac, const String& name);
// needsReset: the bridge had set this bulb up but could not reset it.
bool remove(const String& mac, bool* needsReset = nullptr);
bool rename(const String& mac, const String& name);
void identify(int i);

void startDiscovery(uint32_t ms = 20000);
bool discovering();
std::vector<Found> nearby();  // recent advertisements, not added

void toggleAll();
void nextColourAll();
const char* linkName(const Slot& s);  
                                      // | "reset": to be added again

}  // namespace bridge

// -------------------------------------------------------------------- lock
// The web server answers in its own task. The main loop holds this lock
// while it runs; a web request takes it before touching the bulbs or the
// network, so the two never run at the same time.
namespace lock {
void begin();
bool take(uint32_t ms = portMAX_DELAY);
void give();
}  // namespace lock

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
// Tries a Wi-Fi from the setup network, which stays open meanwhile. Saved
// (then restart) only once the bridge has joined it.
bool tryWifi(const String& ssid, const String& pass);
void appendTestJson(String& js);  // ,"test":...,"tssid":...,"why":...,"tip":...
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
