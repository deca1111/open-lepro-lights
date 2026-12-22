// The bulbs of the bridge: saved list, discovery, connections.
//
// Golden rule: only control the bulbs the user added. In a block of flats,
// the C3 also sees the neighbours' Lepro bulbs. In the same way, a new bulb is
// only set up right after the user added it: one that is reset later (to use it
// with something else) is left alone until it is removed and added again.

#include <Preferences.h>

#include "App.h"

namespace bridge {

static constexpr uint32_t SEEN_FRESH_MS = 10000;   // recent advertisement
static constexpr uint32_t NEARBY_KEEP_MS = 60000;  // "nearby" list
static constexpr uint32_t RETRY_MS = 5000;
static constexpr uint32_t BLINK_MS = 400;

static Slot slots[MAX_BULBS];
static int nSlots = 0;
static std::vector<Found> found;
static uint32_t discoverUntil = 0;
static Preferences prefs;

// Scan results arrive in the Bluetooth task: copy them into a queue and
// handle them in loop().
struct Seen {
  char mac[18];
  uint8_t type;
  int8_t rssi;
  lepro::Setup setup;
};
static QueueHandle_t seenQueue;

class ScanCallbacks : public NimBLEScanCallbacks {
  void onResult(const NimBLEAdvertisedDevice* d) override {
    if (d->getName() != "LP") return;
    Seen s;
    strncpy(s.mac, d->getAddress().toString().c_str(), sizeof s.mac);
    s.mac[17] = 0;
    s.type = d->getAddress().getType();
    s.rssi = d->getRSSI();
    std::string m = d->getManufacturerData();
    s.setup = lepro::setupState((const uint8_t*)m.data(), m.size());
    xQueueSend(seenQueue, &s, 0);
  }
};
static ScanCallbacks scanCallbacks;

// ------------------------------------------------------------------ storage
static void save() {
  prefs.begin("bridge", false);
  prefs.clear();
  prefs.putUChar("n", nSlots);
  for (int i = 0; i < nSlots; i++) {
    prefs.putString(("m" + String(i)).c_str(), slots[i].bulb->mac());
    prefs.putString(("n" + String(i)).c_str(), slots[i].name);
    prefs.putBool(("b" + String(i)).c_str(), slots[i].setUpHere);
  }
  prefs.end();
}

static void load() {
  prefs.begin("bridge", true);
  int n = prefs.getUChar("n", 0);
  for (int i = 0; i < n && i < MAX_BULBS; i++) {
    String mac = prefs.getString(("m" + String(i)).c_str(), "");
    String name = prefs.getString(("n" + String(i)).c_str(), "");
    if (mac.length() == 17) {
      slots[nSlots].bulb = new LeproBulb(mac.c_str());
      slots[nSlots].name = name.length() ? name : "Bulb " + String(i + 1);
      slots[nSlots].setUpHere = prefs.getBool(("b" + String(i)).c_str(), false);
      nSlots++;
    }
  }
  prefs.end();
}

// ------------------------------------------------------------------- access
int count() { return nSlots; }
Slot& at(int i) { return slots[i]; }

int find(const String& mac) {
  for (int i = 0; i < nSlots; i++)
    if (mac.equalsIgnoreCase(slots[i].bulb->mac())) return i;
  return -1;
}

bool add(const String& macIn, const String& name) {
  String mac = macIn;
  mac.toLowerCase();
  uint8_t tmp[6];
  if (nSlots >= MAX_BULBS || find(mac) >= 0 ||
      !lepro::parseMac(mac.c_str(), tmp))
    return false;
  Slot& s = slots[nSlots];
  s = Slot();
  s.bulb = new LeproBulb(mac.c_str());
  s.name = name.length() ? cleanName(name) : "Bulb " + String(nSlots + 1);
  s.justAdded = true;
  // If the scan just saw it, its address is already known.
  for (auto& f : found)
    if (f.mac == mac) {
      s.addr = NimBLEAddress(std::string(mac.c_str()), f.addrType);
      s.addrKnown = true;
      s.lastSeen = f.lastSeen;
      s.rssi = f.rssi;
      s.setup = f.setup;
    }
  nSlots++;
  save();
  return true;
}

bool remove(const String& mac) {
  int i = find(mac);
  if (i < 0) return false;
  // A bulb set up with the Lepro app is left as it is. One that is out of range
  // cannot be reset: the user does it with the wall switch.
  if (slots[i].setUpHere) slots[i].bulb->unbond();
  delete slots[i].bulb;  // closes the connection
  for (int j = i; j < nSlots - 1; j++) slots[j] = slots[j + 1];
  nSlots--;
  slots[nSlots] = Slot();
  save();
  return true;
}

bool rename(const String& mac, const String& name) {
  int i = find(mac);
  String clean = cleanName(name);
  if (i < 0 || !clean.length()) return false;
  slots[i].name = clean;
  save();
  return true;
}

void identify(int i) {
  if (i < 0 || i >= nSlots || !slots[i].bulb->ready()) return;
  Slot& s = slots[i];
  s.blinkRestore = s.bulb->state().on;
  s.blinkSteps = 6;  // off / on three times
  s.blinkAt = 0;
}

void startDiscovery(uint32_t ms) { discoverUntil = millis() + ms; }
bool discovering() { return (int32_t)(discoverUntil - millis()) > 0; }

std::vector<Found> nearby() {
  std::vector<Found> out;
  for (auto& f : found)
    if (millis() - f.lastSeen < NEARBY_KEEP_MS && find(f.mac) < 0)
      out.push_back(f);
  return out;
}

const char* linkName(const Slot& s) {
  switch (s.bulb->link()) {
    case LeproBulb::Link::Ready: return "ready";
    case LeproBulb::Link::Handshake: return "connecting";
    default:
      return s.lastSeen && millis() - s.lastSeen < SEEN_FRESH_MS
                 ? "connecting"
                 : "offline";
  }
}

void toggleAll() {
  bool anyOn = false;
  for (int i = 0; i < nSlots; i++)
    if (slots[i].bulb->ready() && slots[i].bulb->state().on) anyOn = true;
  for (int i = 0; i < nSlots; i++)
    if (slots[i].bulb->ready()) slots[i].bulb->setPower(!anyOn);
}

void nextColourAll() {
  static const int hues[] = {0, 120, 240, -1};  // red, green, blue, white
  static int idx = 0;
  idx = (idx + 1) % 4;
  for (int i = 0; i < nSlots; i++) {
    LeproBulb* b = slots[i].bulb;
    if (!b->ready()) continue;
    if (hues[idx] < 0) b->setWhite(1000, 300);
    else b->setColour(hues[idx], 1000, 1000);
  }
}

// --------------------------------------------------------------------- loop
void begin() {
  seenQueue = xQueueCreate(16, sizeof(Seen));
  load();
  NimBLEScan* scan = NimBLEDevice::getScan();
  scan->setScanCallbacks(&scanCallbacks, true);  // true: every advertisement
  scan->setActiveScan(true);
  scan->setInterval(100);
  scan->setWindow(60);  // leaves radio time for the Wi-Fi
  if (nSlots == 0) startDiscovery(60000);
}

static void handleSeen() {
  Seen s;
  while (xQueueReceive(seenQueue, &s, 0) == pdTRUE) {
    String mac(s.mac);
    int i = find(mac);
    if (i >= 0) {
      slots[i].addr = NimBLEAddress(std::string(s.mac), s.type);
      slots[i].addrKnown = true;
      slots[i].lastSeen = millis();
      slots[i].rssi = s.rssi;
      if (s.setup != lepro::Setup::Unknown) slots[i].setup = s.setup;
      continue;
    }
    bool known = false;
    for (auto& f : found)
      if (f.mac == mac) {
        f.rssi = s.rssi;
        if (s.setup != lepro::Setup::Unknown) f.setup = s.setup;
        f.lastSeen = millis();
        known = true;
      }
    if (!known && found.size() < 12)
      found.push_back({mac, s.type, s.rssi, millis(), s.setup});
  }
}

static void runBlink(Slot& s) {
  if (!s.blinkSteps || millis() - s.blinkAt < BLINK_MS) return;
  s.blinkAt = millis();
  s.blinkSteps--;
  // Even step = off, odd = on; at the end, restore the previous state.
  bool on = s.blinkSteps == 0 ? s.blinkRestore : (s.blinkSteps % 2 == 1);
  s.bulb->setPower(on);
}

void loop() {
  handleSeen();

  bool needScan = discovering();
  Slot* toConnect = nullptr;
  for (int i = 0; i < nSlots; i++) {
    Slot& s = slots[i];
    s.bulb->poll();
    runBlink(s);
    if (s.justAdded && s.bulb->ready()) {
      s.justAdded = false;
      if (s.bulb->wasBonded()) {
        s.setUpHere = true;
        save();
      }
    }
    if (s.bulb->link() != LeproBulb::Link::Offline) continue;
    needScan = true;  // a bulb is missing: listen to advertisements
    if (!toConnect && s.addrKnown && millis() - s.lastSeen < SEEN_FRESH_MS &&
        (int32_t)(millis() - s.nextTry) >= 0)
      toConnect = &s;
  }

  NimBLEScan* scan = NimBLEDevice::getScan();
  if (toConnect) {
    // The C3 Bluetooth controller cannot scan and connect at the same time:
    // stop the scan while connecting.
    if (scan->isScanning()) scan->stop();
    bool bond = toConnect->justAdded && toConnect->setup == lepro::Setup::New;
    if (!toConnect->bulb->connect(toConnect->addr, bond))
      toConnect->nextTry = millis() + RETRY_MS;
    return;
  }
  if (needScan && !scan->isScanning()) scan->start(4000, false, true);
  if (!needScan && scan->isScanning()) scan->stop();
}

}  // namespace bridge

String cleanName(const String& in) {
  // 32 bytes max, without cutting a multi-byte (UTF-8) character in half.
  String out;
  for (size_t i = 0; i < in.length(); i++) {
    uint8_t c = in[i];
    if (c == '"' || c == '\\' || c < 0x20) continue;
    if ((c & 0xC0) == 0x80) continue;  // stray continuation byte
    size_t seqLen = c < 0x80 ? 1 : c >= 0xF0 ? 4 : c >= 0xE0 ? 3 : 2;
    if (out.length() + seqLen > 32 || i + seqLen > in.length()) break;
    out += in.substring(i, i + seqLen);
    i += seqLen - 1;
  }
  out.trim();
  return out;
}
