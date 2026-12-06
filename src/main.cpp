// lepro-c3 : piloter une ampoule Lepro B1 en Bluetooth depuis un ESP32-C3.
//
// Au démarrage : auto-test de la crypto, puis recherche de l'ampoule « LP »,
// connexion, poignée de main, et on attend les ordres :
//   - bouton BOOT, appui court : allumer / éteindre
//   - bouton BOOT, appui long  : couleur suivante
//   - moniteur série (115200)  : tape « help » pour la liste des commandes
//
// Tout ce que l'ampoule répond est affiché déchiffré sur le port série.

#include <Arduino.h>
#include <ESPmDNS.h>
#include <NimBLEDevice.h>
#include <WebServer.h>
#include <WiFi.h>

#include "lepro_proto.h"

// Wi-Fi : si src/wifi_secrets.h existe (voir wifi_secrets.example.h), le C3
// rejoint ton réseau. Sinon il crée son propre réseau « lepro-c3 ».
#if __has_include("wifi_secrets.h")
#include "wifi_secrets.h"
#endif
static const char* AP_SSID = "lepro-c3";
static const char* AP_PASS = "lepro1234";  // 8 caractères minimum

// ---------------------------------------------------------------- réglages
static const char* TARGET_NAME = "LP";
static const NimBLEUUID SVC_UUID("1e2aa501-7292-4263-a8f1-be907f039a1f");
static const NimBLEUUID WRITE_UUID("1e2aa502-7292-4263-a8f1-be907f039a1f");
static const NimBLEUUID NOTIFY_UUID("1e2aa503-7292-4263-a8f1-be907f039a1f");

constexpr int PIN_LED = 8;  // LED bleue de la carte, allumée à l'état BAS
constexpr int PIN_BTN = 9;  // bouton BOOT, BAS quand on appuie
constexpr uint32_t LONG_PRESS_MS = 600;
constexpr uint32_t HANDSHAKE_TIMEOUT_MS = 3000;
// Le C3 n'a pas d'horloge : on envoie une date fixe (6 déc. 2026) + uptime.
constexpr uint32_t BASE_EPOCH = 1796515200;

// --------------------------------------------------------------- état global
enum class State { Scan, Connect, WaitHandshake, Ready };
static State state = State::Scan;

static NimBLEClient* client = nullptr;
static NimBLERemoteCharacteristic* chWrite = nullptr;
static NimBLEAddress targetAddr;
static volatile bool targetFound = false;
static volatile bool disconnected = false;

static uint8_t mac[6];
static uint32_t sessionR = 0;
static uint8_t keyStatic[16], keySession[16];
static uint16_t txSeq = 1;
static uint16_t mtu = 23;
static bool handshakeOk = false;
static uint32_t handshakeSentAt = 0;
static bool lightOn = false;
static int colourIndex = 0;

// Notifications reçues : copiées dans une file par la pile BLE, traitées
// dans loop() pour ne pas bloquer la pile Bluetooth.
struct RxChunk {
  uint16_t len;
  uint8_t data[250];
};
static QueueHandle_t rxQueue;
static uint8_t rxBuf[1024];
static size_t rxLen = 0;

// ------------------------------------------------------------------ outils
static void printHex(const uint8_t* d, size_t n) {
  for (size_t i = 0; i < n; i++) Serial.printf("%02x", d[i]);
}

static void printPayload(const uint8_t* d, size_t n) {
  bool text = n > 0;
  for (size_t i = 0; i < n; i++)
    if (!(isprint(d[i]) || (d[i] == 0 && i == n - 1))) text = false;
  if (text)
    Serial.printf("\"%.*s\"", (int)(d[n - 1] == 0 ? n - 1 : n), d);
  else
    printHex(d, n);
}

static bool parseMac(const std::string& s, uint8_t out[6]) {
  unsigned v[6];
  if (sscanf(s.c_str(), "%x:%x:%x:%x:%x:%x", &v[0], &v[1], &v[2], &v[3], &v[4],
             &v[5]) != 6)
    return false;
  for (int i = 0; i < 6; i++) out[i] = v[i];
  return true;
}

// ------------------------------------------------------------- auto-test
// Vecteur tiré d'une vraie capture : {"d1":0}, R = 0x6B8B4567, seq 0x30.
static bool selfTest() {
  const uint8_t testMac[6] = {0xfc, 0xe8, 0xc0, 0x11, 0x6d, 0x16};
  const uint8_t expected[] = {0x2b, 0xdb, 0x5a, 0x50, 0x00, 0x30, 0x11,
                              0x00, 0x00, 0x10, 0x17, 0xc9, 0xc3, 0x7c,
                              0xe6, 0x0b, 0x78, 0xbf, 0x31, 0x76, 0xc9,
                              0x50, 0x18, 0xf8, 0xb2, 0x99};
  uint8_t key[16], enc[32], frame[64], back[32];
  lepro::sessionKey(testMac, 0x6B8B4567, key);
  const char* json = "{\"d1\":0}";
  size_t n = lepro::encrypt(key, lepro::IV_DATA, (const uint8_t*)json,
                            strlen(json) + 1, enc);
  size_t fl = lepro::buildFrame(0x30, lepro::CMD_DP_SET, enc, n, frame);
  bool okEnc = fl == sizeof(expected) && memcmp(frame, expected, fl) == 0;
  int m = lepro::decrypt(key, lepro::IV_DATA, enc, n, back);
  bool okDec = m == (int)strlen(json) + 1 && memcmp(back, json, m) == 0;
  Serial.printf("Auto-test crypto : chiffrement %s, déchiffrement %s\n",
                okEnc ? "OK" : "ÉCHEC", okDec ? "OK" : "ÉCHEC");
  return okEnc && okDec;
}

// ------------------------------------------------------------------ envoi
static bool sendFrame(uint16_t cmd, const uint8_t* payload, size_t len) {
  if (!client || !client->isConnected() || !chWrite) {
    Serial.println("!! pas connecté à l'ampoule");
    return false;
  }
  uint8_t frame[lepro::HEADER_LEN + 512];
  size_t n = lepro::buildFrame(txSeq++, cmd, payload, len, frame);
  if (n > (size_t)(mtu - 3))
    Serial.printf("!! trame de %u octets > MTU-3 (%u) : risque d'être "
                  "tronquée\n", (unsigned)n, mtu - 3);
  Serial.printf("-> cmd=0x%04x seq=%u : ", cmd, txSeq - 1);
  printHex(frame, n);
  Serial.println();
  return chWrite->writeValue(frame, n, true);
}

static bool sendHandshake() {
  uint8_t plain[16], enc[32];
  lepro::putU32BE(plain + 0, 0x5A5AA5A5);
  lepro::putU32BE(plain + 4, mtu - 3);
  lepro::putU32BE(plain + 8, sessionR);
  lepro::putU32BE(plain + 12, BASE_EPOCH + millis() / 1000);
  size_t n = lepro::encrypt(keyStatic, lepro::IV_HANDSHAKE, plain, 16, enc);
  Serial.println("Poignée de main (0x1000)...");
  handshakeOk = false;
  handshakeSentAt = millis();
  return sendFrame(lepro::CMD_SEARCH, enc, n);
}

static bool sendBond() {
  uint8_t plain[8], enc[16];
  lepro::putU32BE(plain + 0, 0x5A5AA5A5);
  lepro::putU32BE(plain + 4, 0);
  size_t n = lepro::encrypt(keySession, lepro::IV_DATA, plain, 8, enc);
  Serial.println("Demande de bond (0x1002)...");
  return sendFrame(lepro::CMD_BOND, enc, n);
}

// Point d'entrée unique pour piloter l'ampoule (série, bouton, plus tard web).
static bool sendJson(const String& json) {
  uint8_t enc[512 + 16];
  size_t len = json.length() + 1;  // le firmware attend le \0 final
  if (len > 512) return false;
  size_t n = lepro::encrypt(keySession, lepro::IV_DATA,
                            (const uint8_t*)json.c_str(), len, enc);
  Serial.printf("Commande %s\n", json.c_str());
  return sendFrame(lepro::CMD_DP_SET, enc, n);
}

// L'état mémorisé ne change que si l'envoi a réussi.
static bool setPower(bool on) {
  bool ok = sendJson(on ? "{\"d1\":1}" : "{\"d1\":0}");
  if (ok) lightOn = on;
  return ok;
}

// hue 0-360, sat et val 0-1000
static bool setColour(int hue, int sat, int val) {
  char buf[80];
  snprintf(buf, sizeof buf, "{\"d1\":1,\"d2\":1,\"d5\":\"%04X%04X%04X\"}",
           constrain(hue, 0, 360), constrain(sat, 0, 1000),
           constrain(val, 0, 1000));
  bool ok = sendJson(buf);
  if (ok) lightOn = true;
  return ok;
}

// luminosité 10-1000, température 0 (chaud) - 1000 (froid)
static bool setWhite(int bright, int temp) {
  char buf[64];
  snprintf(buf, sizeof buf, "{\"d1\":1,\"d2\":0,\"d3\":%d,\"d4\":%d}",
           constrain(bright, 10, 1000), constrain(temp, 0, 1000));
  bool ok = sendJson(buf);
  if (ok) lightOn = true;
  return ok;
}

// --------------------------------------------------------------- réception
static void handleFrame(const lepro::Frame& f) {
  Serial.printf("<- cmd=0x%04x seq=%u flags=0x%02x len=%u%s : ", f.cmd, f.seq,
                f.flags, f.len, f.crcOk ? "" : " (CRC FAUX)");

  uint8_t plain[1024];
  int m = lepro::decrypt(keySession, lepro::IV_DATA, f.payload, f.len, plain);
  const char* how = "session";
  if (m < 0) {
    m = lepro::decrypt(keyStatic, lepro::IV_HANDSHAKE, f.payload, f.len, plain);
    how = "statique";
  }
  if (m >= 0) {
    Serial.printf("[déchiffré clé %s] ", how);
    printPayload(plain, m);
  } else {
    Serial.print("[clair] ");
    printHex(f.payload, f.len);
  }
  Serial.println();

  // Les statuts (ACK, bond) sont un u32 chiffré ; à défaut, on lit le brut.
  const uint8_t* body = m >= 0 ? plain : f.payload;
  int bodyLen = m >= 0 ? m : f.len;
  uint32_t status = bodyLen >= 4 ? lepro::getU32BE(body) : 0xFFFFFFFF;

  switch (f.cmd) {
    case lepro::CMD_DEVINFO:
    case lepro::CMD_DEVINFO_ALT:
      if (m >= 0 && !handshakeOk) {
        handshakeOk = true;
        Serial.println("== Poignée de main acceptée, l'ampoule est prête ==");
      }
      break;
    case lepro::CMD_ACK:
      Serial.printf("   ACK : %s (statut %lu)\n", status == 0 ? "OK" : "refusé ?",
                    (unsigned long)status);
      break;
    case lepro::CMD_BOND_REPLY:
      Serial.printf("   réponse au bond : statut %lu\n", (unsigned long)status);
      break;
    case lepro::CMD_LOG:
      Serial.println("   (journal interne de l'ampoule, sans importance)");
      break;
    case lepro::CMD_DP_REPORT:
      if (m > 0) {
        handshakeOk = true;  // si elle nous parle en clé de session, c'est bon
        const char* p = strstr((const char*)plain, "\"d1\":");
        if (p) lightOn = p[5] == '1';
      }
      break;
  }
}

static void processRx() {
  RxChunk chunk;
  while (xQueueReceive(rxQueue, &chunk, 0) == pdTRUE) {
    if (rxLen + chunk.len > sizeof rxBuf) rxLen = 0;  // ne devrait pas arriver
    memcpy(rxBuf + rxLen, chunk.data, chunk.len);
    rxLen += chunk.len;
  }
  while (rxLen) {
    lepro::Frame f;
    int used = lepro::parseFrame(rxBuf, rxLen, f);
    if (used == 0) break;  // trame incomplète : on attend la suite
    if (used < 0) {
      Serial.printf("?? octet inattendu 0x%02x ignoré\n", rxBuf[0]);
      used = 1;
    } else {
      handleFrame(f);
    }
    memmove(rxBuf, rxBuf + used, rxLen - used);
    rxLen -= used;
  }
}

// --------------------------------------------------------------------- BLE
class ScanCallbacks : public NimBLEScanCallbacks {
  void onResult(const NimBLEAdvertisedDevice* dev) override {
    if (targetFound) return;
    if (dev->getName() != TARGET_NAME && !dev->isAdvertisingService(SVC_UUID))
      return;
    targetAddr = dev->getAddress();
    targetFound = true;
    Serial.printf("Ampoule trouvée : %s  RSSI %d dBm\n",
                  targetAddr.toString().c_str(), dev->getRSSI());
    NimBLEDevice::getScan()->stop();
  }
};

class ClientCallbacks : public NimBLEClientCallbacks {
  void onDisconnect(NimBLEClient*, int reason) override {
    disconnected = true;
    Serial.printf("Déconnecté (raison %d)\n", reason);
  }
};

static ScanCallbacks scanCallbacks;
static ClientCallbacks clientCallbacks;

static void onNotify(NimBLERemoteCharacteristic*, uint8_t* data, size_t len,
                     bool) {
  RxChunk chunk;
  chunk.len = len > sizeof chunk.data ? sizeof chunk.data : len;
  memcpy(chunk.data, data, chunk.len);
  xQueueSend(rxQueue, &chunk, 0);
}

static bool connectToBulb() {
  if (!parseMac(targetAddr.toString(), mac)) return false;
  lepro::staticKey(mac, keyStatic);
  sessionR = esp_random();
  lepro::sessionKey(mac, sessionR, keySession);
  Serial.printf("R = 0x%08lx, clé de session = ", (unsigned long)sessionR);
  printHex(keySession, 16);
  Serial.println();

  if (!client) {
    client = NimBLEDevice::createClient();
    client->setClientCallbacks(&clientCallbacks, false);
    client->setConnectTimeout(5000);  // ms : ne pas figer la page web 30 s
  }
  Serial.println("Connexion...");
  if (!client->connect(targetAddr)) {
    Serial.println("!! connexion impossible (l'app Lepro est-elle fermée ?)");
    return false;
  }
  mtu = client->getMTU();
  Serial.printf("Connecté, MTU = %u\n", mtu);

  NimBLERemoteService* svc = client->getService(SVC_UUID);
  if (!svc) {
    Serial.println("!! service Lepro introuvable");
    client->disconnect();
    return false;
  }
  chWrite = svc->getCharacteristic(WRITE_UUID);
  NimBLERemoteCharacteristic* chNotify = svc->getCharacteristic(NOTIFY_UUID);
  if (!chWrite || !chNotify || !chNotify->subscribe(true, onNotify)) {
    Serial.println("!! caractéristiques introuvables ou abonnement refusé");
    client->disconnect();
    return false;
  }
  Serial.println("Abonné aux notifications");
  rxLen = 0;
  txSeq = 1;
  return true;
}

// ------------------------------------------------------------ commandes série
static void printHelp() {
  Serial.println(
      "Commandes :\n"
      "  on | off | t          allumer, éteindre, basculer\n"
      "  c <teinte> [sat] [val] couleur : teinte 0-360, sat/val 0-1000\n"
      "  w <lum> [temp]         blanc : lum 10-1000, temp 0 chaud - 1000 froid\n"
      "  j <json>               JSON brut, ex. j {\"d1\":1}\n"
      "  hs                     refaire la poignée de main\n"
      "  bond                   envoyer la demande de bond (0x1002)\n"
      "  r                      se déconnecter et rechercher l'ampoule");
}

static void handleCommand(String line) {
  line.trim();
  if (!line.length()) return;
  int sp = line.indexOf(' ');
  String cmd = sp < 0 ? line : line.substring(0, sp);
  String args = sp < 0 ? "" : line.substring(sp + 1);
  // « c120 » ou « w500 » sans espace : on sépare la lettre du nombre.
  if (sp < 0 && cmd.length() > 1 && (cmd[0] == 'c' || cmd[0] == 'w') &&
      isdigit(cmd[1])) {
    args = cmd.substring(1);
    cmd = cmd.substring(0, 1);
  }
  int a = -1, b = -1, c = -1;
  sscanf(args.c_str(), "%d %d %d", &a, &b, &c);

  if (cmd == "help" || cmd == "?") printHelp();
  else if (cmd == "on") setPower(true);
  else if (cmd == "off") setPower(false);
  else if (cmd == "t") setPower(!lightOn);
  else if (cmd == "c" && a >= 0) setColour(a, b < 0 ? 1000 : b, c < 0 ? 1000 : c);
  else if (cmd == "w" && a >= 0) setWhite(a, b < 0 ? 500 : b);
  else if (cmd == "j" && args.length()) sendJson(args);
  else if (cmd == "hs") sendHandshake();
  else if (cmd == "bond") sendBond();
  else if (cmd == "r") {
    if (client && client->isConnected()) client->disconnect();
    else disconnected = true;
  } else Serial.printf("Commande inconnue : %s (tape help)\n", line.c_str());
}

static void pollSerial() {
  static String line;
  while (Serial.available()) {
    char ch = Serial.read();
    if (ch == '\n' || ch == '\r') {
      if (line.length()) handleCommand(line);
      line = "";
    } else if (line.length() < 200) {
      line += ch;
    }
  }
}

// ------------------------------------------------------------------ bouton
static void pollButton() {
  static bool wasDown = false;
  static uint32_t downAt = 0;
  bool down = digitalRead(PIN_BTN) == LOW;
  uint32_t now = millis();
  if (down && !wasDown) downAt = now;
  if (!down && wasDown && now - downAt > 30) {  // 30 ms d'anti-rebond
    if (now - downAt >= LONG_PRESS_MS) {
      static const int hues[] = {0, 120, 240, -1};  // rouge, vert, bleu, blanc
      colourIndex = (colourIndex + 1) % 4;
      if (hues[colourIndex] < 0) setWhite(1000, 300);
      else setColour(hues[colourIndex], 1000, 1000);
    } else {
      setPower(!lightOn);
    }
  }
  wasDown = down;
}

// --------------------------------------------------------------------- LED
static void updateLed() {
  uint32_t t = millis();
  bool on;
  switch (state) {
    case State::Ready: on = handshakeOk || (t / 100) % 10 == 0; break;
    case State::Scan: on = (t / 500) % 2; break;  // clignote lentement
    default: on = (t / 100) % 2; break;            // clignote vite
  }
  digitalWrite(PIN_LED, on ? LOW : HIGH);
}

// --------------------------------------------------------------- page web
static WebServer web(80);

static const char PAGE[] PROGMEM = R"HTML(<!doctype html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Lampe</title>
<style>
 body{margin:0;min-height:100vh;display:flex;flex-direction:column;
  align-items:center;justify-content:center;gap:28px;
  font-family:-apple-system,system-ui,sans-serif;background:#16161a;color:#eee}
 button{width:200px;height:200px;border-radius:50%;border:0;font-size:28px;
  font-weight:600;color:#16161a;background:#55555e;transition:background .2s}
 button.on{background:#ffd166;box-shadow:0 0 60px #ffd16688}
 button:disabled{opacity:.4}
 p{margin:0;color:#999;font-size:15px}
</style></head><body>
<button id="b" disabled>…</button>
<p id="s">Connexion…</p>
<script>
const b=document.getElementById('b'),s=document.getElementById('s');
const label={scan:'Recherche de l’ampoule…',connect:'Connexion à l’ampoule…',
 handshake:'Poignée de main…',ready:'Ampoule connectée'};
function show(st){
 b.disabled=st.ble!=='ready';
 b.className=st.on?'on':'';
 b.textContent=st.on?'Allumée':'Éteinte';
 s.textContent=label[st.ble]||st.ble;
}
async function call(path,method){
 try{show(await (await fetch(path,{method})).json());}
 catch(e){s.textContent='Pas de réponse du C3';}
}
b.onclick=()=>call('/toggle','POST');
call('/status','GET');setInterval(()=>call('/status','GET'),2000);
</script></body></html>)HTML";

static const char* bleStateName() {
  switch (state) {
    case State::Scan: return "scan";
    case State::Connect: return "connect";
    case State::WaitHandshake: return "handshake";
    default: return "ready";
  }
}

static void sendStatus() {
  char buf[64];
  snprintf(buf, sizeof buf, "{\"ble\":\"%s\",\"on\":%s}", bleStateName(),
           lightOn ? "true" : "false");
  web.send(200, "application/json", buf);
}

static void setupWeb() {
  bool joined = false;
#ifdef WIFI_SSID
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  // Les C3 Super Mini ont une antenne mal adaptée : à pleine puissance,
  // beaucoup n'arrivent pas à se connecter. 8,5 dBm suffit dans une maison.
  WiFi.setTxPower(WIFI_POWER_8_5dBm);
  Serial.printf("Wi-Fi : connexion à « %s »", WIFI_SSID);
  for (uint32_t t0 = millis(); millis() - t0 < 15000;) {
    if (WiFi.status() == WL_CONNECTED) { joined = true; break; }
    delay(250);
    Serial.print('.');
  }
  Serial.println();
  if (!joined) {
    // Diagnostic : le réseau est-il visible (en 2,4 GHz) et sous quel nom ?
    Serial.printf("!! échec (statut %d). Réseaux 2,4 GHz visibles :\n",
                  WiFi.status());
    WiFi.disconnect();
    int n = WiFi.scanNetworks();
    for (int i = 0; i < n; i++)
      Serial.printf("   « %s »  %d dBm  canal %d%s\n", WiFi.SSID(i).c_str(),
                    WiFi.RSSI(i), WiFi.channel(i),
                    WiFi.SSID(i) == WIFI_SSID ? "  <- c'est lui" : "");
    WiFi.scanDelete();
  }
#endif
  if (joined) {
    Serial.printf("Wi-Fi OK : http://%s  ou  http://lepro.local\n",
                  WiFi.localIP().toString().c_str());
  } else {
    WiFi.mode(WIFI_AP);
    WiFi.softAP(AP_SSID, AP_PASS);
    Serial.printf("Wi-Fi : réseau « %s » créé (mot de passe %s), page sur "
                  "http://%s\n", AP_SSID, AP_PASS,
                  WiFi.softAPIP().toString().c_str());
  }
  MDNS.begin("lepro");

  web.on("/", HTTP_GET, [] { web.send_P(200, "text/html", PAGE); });
  web.on("/status", HTTP_GET, sendStatus);
  web.on("/toggle", HTTP_POST, [] { setPower(!lightOn); sendStatus(); });
  web.on("/on", HTTP_POST, [] { setPower(true); sendStatus(); });
  web.on("/off", HTTP_POST, [] { setPower(false); sendStatus(); });
  web.begin();
}

// --------------------------------------------------------------- setup/loop
void setup() {
  pinMode(PIN_LED, OUTPUT);
  digitalWrite(PIN_LED, HIGH);
  pinMode(PIN_BTN, INPUT_PULLUP);
  Serial.begin(115200);
  uint32_t t0 = millis();
  while (!Serial && millis() - t0 < 3000) delay(10);
  Serial.println("\n=== lepro-c3 ===");
  selfTest();
  setupWeb();

  rxQueue = xQueueCreate(16, sizeof(RxChunk));
  NimBLEDevice::init("lepro-c3");
  NimBLEDevice::setMTU(247);
  NimBLEScan* scan = NimBLEDevice::getScan();
  scan->setScanCallbacks(&scanCallbacks, false);
  scan->setActiveScan(true);
  scan->setInterval(100);
  scan->setWindow(99);
  printHelp();
  Serial.println("Recherche de l'ampoule « LP »...");
}

void loop() {
  web.handleClient();
  pollSerial();
  pollButton();
  processRx();
  updateLed();

  if (disconnected) {
    disconnected = false;
    handshakeOk = false;
    targetFound = false;
    chWrite = nullptr;
    state = State::Scan;
    Serial.println("Recherche de l'ampoule « LP »...");
  }

  switch (state) {
    case State::Scan: {
      NimBLEScan* scan = NimBLEDevice::getScan();
      if (targetFound) {
        if (scan->isScanning()) scan->stop();
        state = State::Connect;
      } else if (!scan->isScanning()) {
        scan->start(5000, false, true);
      }
      break;
    }
    case State::Connect:
      if (connectToBulb()) {
        sendHandshake();
        state = State::WaitHandshake;
      } else {
        targetFound = false;
        state = State::Scan;
        delay(1000);
      }
      break;
    case State::WaitHandshake:
      if (handshakeOk) {
        state = State::Ready;
      } else if (millis() - handshakeSentAt > HANDSHAKE_TIMEOUT_MS) {
        Serial.println("!! pas de réponse à la poignée de main, on essaie "
                       "quand même (tape « on » / « off », ou « bond »)");
        state = State::Ready;
      }
      break;
    case State::Ready:
      break;
  }
  delay(5);
}
