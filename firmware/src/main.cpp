// Open Lepro Lights bridge: controls Lepro bulbs over Bluetooth from an ESP32-C3,
// without the Lepro app or cloud. Web page at http://lepro.local
//
//   BOOT button, short press: all on / all off
//   BOOT button, long press:  next colour on all bulbs
//   BOOT button, 5 seconds:   open the Wi-Fi setup network
//   Blue LED: steady = all bulbs connected, blinking = connecting,
//             fast blinking = setup network open

#include "App.h"

static constexpr int PIN_LED = 8;  // board LED, lit when LOW
static constexpr int PIN_BTN = 9;  // BOOT button, LOW when pressed
static constexpr uint32_t LONG_PRESS_MS = 600;
static constexpr uint32_t SETUP_PRESS_MS = 5000;

static SemaphoreHandle_t mutex;
void lock::begin() { mutex = xSemaphoreCreateMutex(); }
bool lock::take(uint32_t ms) {
  return xSemaphoreTake(mutex, ms == portMAX_DELAY ? portMAX_DELAY
                                                   : pdMS_TO_TICKS(ms)) == pdTRUE;
}
void lock::give() { xSemaphoreGive(mutex); }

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
    setupDone = true;  // no other action on release
    net::startSetup();
  }
  if (!down && wasDown && !setupDone && now - downAt > 30) {  // debounce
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
  lock::begin();
  lock::take();  // the web server starts below: it waits for loop()
  pinMode(PIN_LED, OUTPUT);
  digitalWrite(PIN_LED, HIGH);
  pinMode(PIN_BTN, INPUT_PULLUP);
  Serial.begin(115200);
  for (uint32_t t0 = millis(); !Serial && millis() - t0 < 2000;) delay(10);

  Serial.printf("\n=== Open Lepro Lights v%s ===\n", APP_VERSION);
  Serial.printf("Crypto self-test: %s\n", lepro::selfTest() ? "OK" : "FAILED");

  net::begin();
  NimBLEDevice::init("");
  NimBLEDevice::setMTU(247);
  LeproBulb::log = &Serial;
  bridge::begin();
  web::begin();
  Serial.println("Ready. Type help for the commands.");
  lock::give();
}

void loop() {
  lock::take();
  net::loop();
  console::loop();
  bridge::loop();
  pollButton();
  updateLed();
  web::loop();  // last: publishes the state after this round
  lock::give();
  delay(2);  // lets waiting web requests run
}
