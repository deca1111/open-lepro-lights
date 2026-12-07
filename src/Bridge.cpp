// Les ampoules du pont : liste mémorisée, recherche, connexions.
//
// Règle d'or : on ne pilote QUE les ampoules ajoutées par l'utilisateur.
// Dans un immeuble, le C3 voit aussi les ampoules Lepro des voisins.

#include <Preferences.h>

#include "App.h"

namespace bridge {

static const NimBLEUUID SVC_UUID("1e2aa501-7292-4263-a8f1-be907f039a1f");
static constexpr uint32_t SEEN_FRESH_MS = 10000;   // annonce récente
static constexpr uint32_t NEARBY_KEEP_MS = 60000;  // liste « à proximité »
static constexpr uint32_t RETRY_MS = 5000;
static constexpr uint32_t BLINK_MS = 400;

static Slot slots[MAX_BULBS];
static int nSlots = 0;
static std::vector<Found> found;
static uint32_t discoverUntil = 0;
static Preferences prefs;

// Les résultats de scan arrivent dans la tâche Bluetooth : on les copie dans
// une file et on les traite dans loop().
struct Seen {
  char mac[18];
  uint8_t type;
  int8_t rssi;
};
static QueueHandle_t seenQueue;

class ScanCallbacks : public NimBLEScanCallbacks {
  void onResult(const NimBLEAdvertisedDevice* d) override {
    if (d->getName() != "LP" && !d->isAdvertisingService(SVC_UUID)) return;
    Seen s;
    strncpy(s.mac, d->getAddress().toString().c_str(), sizeof s.mac);
    s.mac[17] = 0;
    s.type = d->getAddress().getType();
    s.rssi = d->getRSSI();
    xQueueSend(seenQueue, &s, 0);
  }
};
static ScanCallbacks scanCallbacks;

// ------------------------------------------------------------ mémorisation
static void save() {
  prefs.begin("bridge", false);
  prefs.clear();
  prefs.putUChar("n", nSlots);
  for (int i = 0; i < nSlots; i++) {
    prefs.putString(("m" + String(i)).c_str(), slots[i].bulb->mac());
    prefs.putString(("n" + String(i)).c_str(), slots[i].name);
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
      slots[nSlots].name = name.length() ? name : "Ampoule " + String(i + 1);
      nSlots++;
    }
  }
  prefs.end();
}

// --------------------------------------------------------------- accès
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
  s.name = name.length() ? cleanName(name) : "Ampoule " + String(nSlots + 1);
  // Si on vient de la voir au scan, on connaît déjà son adresse.
  for (auto& f : found)
    if (f.mac == mac) {
      s.addr = NimBLEAddress(std::string(mac.c_str()), f.addrType);
      s.addrKnown = true;
      s.lastSeen = f.lastSeen;
      s.rssi = f.rssi;
    }
  nSlots++;
  save();
  return true;
}

bool remove(const String& mac) {
  int i = find(mac);
  if (i < 0) return false;
  delete slots[i].bulb;  // ferme la connexion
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
  s.blinkSteps = 6;  // éteint / allumé trois fois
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
  static const int hues[] = {0, 120, 240, -1};  // rouge, vert, bleu, blanc
  static int idx = 0;
  idx = (idx + 1) % 4;
  for (int i = 0; i < nSlots; i++) {
    LeproBulb* b = slots[i].bulb;
    if (!b->ready()) continue;
    if (hues[idx] < 0) b->setWhite(1000, 300);
    else b->setColour(hues[idx], 1000, 1000);
  }
}

// ----------------------------------------------------------------- boucle
void begin() {
  seenQueue = xQueueCreate(16, sizeof(Seen));
  load();
  NimBLEScan* scan = NimBLEDevice::getScan();
  scan->setScanCallbacks(&scanCallbacks, true);  // true : chaque annonce
  scan->setActiveScan(true);
  scan->setInterval(100);
  scan->setWindow(60);  // laisse du temps radio au Wi-Fi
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
      continue;
    }
    bool known = false;
    for (auto& f : found)
      if (f.mac == mac) {
        f.rssi = s.rssi;
        f.lastSeen = millis();
        known = true;
      }
    if (!known && found.size() < 12)
      found.push_back({mac, s.type, s.rssi, millis()});
  }
}

static void runBlink(Slot& s) {
  if (!s.blinkSteps || millis() - s.blinkAt < BLINK_MS) return;
  s.blinkAt = millis();
  s.blinkSteps--;
  // Pas pair = éteint, impair = allumé ; à la fin on remet l'état d'avant.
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
    if (s.bulb->link() != LeproBulb::Link::Offline) continue;
    needScan = true;  // il manque quelqu'un : on écoute les annonces
    if (!toConnect && s.addrKnown && millis() - s.lastSeen < SEEN_FRESH_MS &&
        (int32_t)(millis() - s.nextTry) >= 0)
      toConnect = &s;
  }

  NimBLEScan* scan = NimBLEDevice::getScan();
  if (toConnect) {
    // Le contrôleur Bluetooth du C3 ne sait pas scanner et se connecter en
    // même temps : on coupe le scan le temps de la connexion.
    if (scan->isScanning()) scan->stop();
    if (!toConnect->bulb->connect(toConnect->addr))
      toConnect->nextTry = millis() + RETRY_MS;
    return;
  }
  if (needScan && !scan->isScanning()) scan->start(4000, false, true);
  if (!needScan && scan->isScanning()) scan->stop();
}

}  // namespace bridge

String cleanName(const String& in) {
  // 32 octets max, sans couper un caractère accentué (UTF-8) en deux.
  String out;
  for (size_t i = 0; i < in.length(); i++) {
    uint8_t c = in[i];
    if (c == '"' || c == '\\' || c < 0x20) continue;
    if ((c & 0xC0) == 0x80) continue;  // octet de suite orphelin
    size_t seqLen = c < 0x80 ? 1 : c >= 0xF0 ? 4 : c >= 0xE0 ? 3 : 2;
    if (out.length() + seqLen > 32 || i + seqLen > in.length()) break;
    out += in.substring(i, i + seqLen);
    i += seqLen - 1;
  }
  out.trim();
  return out;
}
