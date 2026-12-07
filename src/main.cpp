// Pont Lepro : pilote des ampoules Lepro en Bluetooth depuis un ESP32-C3,
// sans l'app ni le cloud Lepro. Page web sur http://lepro.local
//
//   Bouton BOOT, appui court : tout allumer / tout éteindre
//   Bouton BOOT, appui long  : couleur suivante sur toutes les ampoules
//   Bouton BOOT, 5 secondes  : ouvrir le réseau de configuration Wi-Fi
//   LED bleue : fixe = toutes les ampoules connectées, clignote = recherche,
//               clignote vite = réseau de configuration ouvert

#include "App.h"

static constexpr int PIN_LED = 8;  // LED de la carte, allumée à l'état BAS
static constexpr int PIN_BTN = 9;  // bouton BOOT, BAS quand on appuie
static constexpr uint32_t LONG_PRESS_MS = 600;
static constexpr uint32_t SETUP_PRESS_MS = 5000;

static void pollButton() {
  static bool wasDown = false, setupDone = false;
  static uint32_t downAt = 0;
  bool down = digitalRead(PIN_BTN) == LOW;
  uint32_t now = millis();
  if (down && !wasDown) {
    downAt = now;
    setupDone = false;
  }
  if (down && !setupDone && now - downAt >= SETUP_PRESS_MS) {
    setupDone = true;  // pas d'autre action au relâchement
    net::startSetup();
  }
  if (!down && wasDown && !setupDone && now - downAt > 30) {  // anti-rebond
    if (now - downAt >= LONG_PRESS_MS) bridge::nextColourAll();
    else bridge::toggleAll();
  }
  wasDown = down;
}

static void updateLed() {
  int ready = 0;
  for (int i = 0; i < bridge::count(); i++)
    if (bridge::at(i).bulb->ready()) ready++;
  bool allReady = bridge::count() > 0 && ready == bridge::count();
  bool on = net::isAP() ? (millis() / 100) % 2
                        : allReady || (millis() / 500) % 2;
  digitalWrite(PIN_LED, on ? LOW : HIGH);
}

void setup() {
  pinMode(PIN_LED, OUTPUT);
  digitalWrite(PIN_LED, HIGH);
  pinMode(PIN_BTN, INPUT_PULLUP);
  Serial.begin(115200);
  for (uint32_t t0 = millis(); !Serial && millis() - t0 < 2000;) delay(10);

  Serial.printf("\n=== Pont Lepro v%s ===\n", APP_VERSION);
  Serial.printf("Auto-test du chiffrement : %s\n",
                lepro::selfTest() ? "OK" : "ÉCHEC");

  net::begin();
  NimBLEDevice::init("");
  NimBLEDevice::setMTU(247);
  LeproBulb::log = &Serial;
  bridge::begin();
  web::begin();
  Serial.println("Prêt. Tape help pour les commandes.");
}

void loop() {
  net::loop();
  web::loop();
  console::loop();
  bridge::loop();
  pollButton();
  updateLed();
  delay(2);
}
