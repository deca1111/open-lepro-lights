// Network: join the home Wi-Fi, otherwise open a "lepro-XXXX" setup network.
//
// Where the credentials come from, in order:
//   1. those saved from the web page (C3 memory);
//   2. those in src/wifi_secrets.h if it exists (handy for development).
//
// The setup network only opens:
//   - when no Wi-Fi is saved;
//   - when the saved Wi-Fi has never worked (typo in the password);
//   - when the BOOT button is held for 5 s (new router).
// A Wi-Fi that has worked before is retried forever: after a power cut the C3
// often restarts before the router, and must not get stuck on its own
// network.
//
// The password of the setup network is drawn at random once and printed on
// the serial port, again every 5 s while nobody has joined the setup
// network: a console opened after boot (the C3's USB port restarts with the
// chip) still shows it. It is not written anywhere in the code.
//
// A Wi-Fi entered on the setup page is tried first, with the setup network
// still open, and only saved once the bridge has joined it: a typo in the
// password shows up on the page instead of locking the user out.

#include <DNSServer.h>
#include <ESPmDNS.h>
#include <Preferences.h>
#include <WiFi.h>

#include "App.h"

#if __has_include("wifi_secrets.h")
#include "wifi_secrets.h"
#endif

namespace net {

static const char* HOSTNAME = "lepro";  // http://lepro.local
static constexpr uint32_t JOIN_TIMEOUT_MS = 15000;
static constexpr uint32_t RETRY_MS = 30000;
// Opened by hand while a Wi-Fi is saved: close it after 10 min if nobody
// joined, and go back to the Wi-Fi.
static constexpr uint32_t SETUP_IDLE_MS = 10 * 60 * 1000;
static constexpr uint32_t SETUP_REPEAT_MS = 5000;       // reprint the password
static constexpr uint32_t TEST_TIMEOUT_MS = 25000;      // trying a new Wi-Fi
static constexpr uint32_t TEST_OK_RESTART_MS = 10000;   // the page shows the address

static String staSsid, staPass;
static String apSsid, apPass;
static bool apMode = false;
static bool wasConnected = false;
static bool staProven = false;  // the saved Wi-Fi has worked before
static uint32_t lastTry = 0, apSince = 0, lastAnnounce = 0;
static DNSServer dns;

// Wi-Fi being tried from the setup page.
enum class Test { Idle, Running, Ok, Failed };
static Test test = Test::Idle;
static String testSsid, testPass, testIp;
static const char* testWhy = "";
static uint32_t testSince = 0;
// Written by the Wi-Fi event task.
static volatile uint8_t lastReason = 0;
static volatile uint8_t dropCount = 0;

// Password of the setup network: 8 unambiguous characters (no 0/O or 1/l),
// drawn once and then kept in memory.
static void loadApCredentials() {
  uint64_t mac = ESP.getEfuseMac();
  char name[16];
  snprintf(name, sizeof name, "lepro-%02X%02X", (uint8_t)(mac >> 32),
           (uint8_t)(mac >> 40));
  apSsid = name;

  Preferences p;
  p.begin("ap", false);
  apPass = p.getString("pass", "");
  if (apPass.length() != 8) {
    static const char ALPHA[] = "abcdefghijkmnpqrstuvwxyz23456789";
    apPass = "";
    for (int i = 0; i < 8; i++) apPass += ALPHA[esp_random() % (sizeof ALPHA - 1)];
    p.putString("pass", apPass);
  }
  p.end();
}

// A network that has worked at least once is "proven": retry it forever
// instead of opening the setup network.
static bool provenNetwork(const String& ssid) {
  Preferences p;
  p.begin("wifi", true);
  bool ok = p.getString("ok", "") == ssid;
  p.end();
  return ok;
}

static void markProven(const String& ssid) {
  staProven = true;
  if (provenNetwork(ssid)) return;  // spare the flash memory
  Preferences p;
  p.begin("wifi", false);
  p.putString("ok", ssid);
  p.end();
}

static void startJoin() {
  WiFi.begin(staSsid.c_str(), staPass.c_str());
  // C3 Super Mini boards have a badly matched antenna: at full power many of
  // them cannot connect. 8.5 dBm is plenty in a house.
  WiFi.setTxPower(WIFI_POWER_8_5dBm);
  lastTry = millis();
}

static bool join() {
  WiFi.mode(WIFI_STA);
  WiFi.setHostname(HOSTNAME);
  WiFi.setAutoReconnect(true);
  startJoin();
  Serial.printf("Wi-Fi: connecting to \"%s\"", staSsid.c_str());
  for (uint32_t t0 = millis(); millis() - t0 < JOIN_TIMEOUT_MS;) {
    if (WiFi.status() == WL_CONNECTED) {
      Serial.printf("\nWi-Fi OK: http://%s  or  http://%s.local\n",
                    WiFi.localIP().toString().c_str(), HOSTNAME);
      wasConnected = true;
      markProven(staSsid);
      return true;
    }
    delay(250);
    Serial.print('.');
  }
  Serial.printf("\n!! failed (status %d). Visible 2.4 GHz networks:\n",
                WiFi.status());
  int n = WiFi.scanNetworks();
  for (int i = 0; i < n; i++)
    Serial.printf("   \"%s\"  %d dBm%s\n", WiFi.SSID(i).c_str(), (int)WiFi.RSSI(i),
                  WiFi.SSID(i) == staSsid ? "  <- this one" : "");
  WiFi.scanDelete();
  startJoin();  // the scan interrupted the attempt: start again
  return false;
}

static void announceSetup() {
  Serial.printf("Setup network: \"%s\", password %s, page at http://%s\n",
                apSsid.c_str(), apPass.c_str(),
                WiFi.softAPIP().toString().c_str());
  lastAnnounce = millis();
}

static void startAP() {
  apMode = true;
  apSince = millis();
  WiFi.disconnect();
  WiFi.mode(WIFI_AP);
  WiFi.softAP(apSsid.c_str(), apPass.c_str());
  WiFi.setTxPower(WIFI_POWER_8_5dBm);
  // Every DNS request points to us: the phone thinks it is a captive portal
  // and opens the page by itself.
  dns.start(53, "*", WiFi.softAPIP());
  announceSetup();
}

static void saveWifi(const String& ssid, const String& pass) {
  Preferences p;
  p.begin("wifi", false);
  p.putString("ssid", ssid);
  p.putString("pass", pass);
  p.end();
  staSsid = ssid;
  staPass = pass;
}

// Why an attempt failed, from the Wi-Fi driver's disconnect reason.
static const char* failReason(uint8_t r) {
  switch (r) {
    case WIFI_REASON_NO_AP_FOUND:
    case WIFI_REASON_NO_AP_FOUND_W_COMPATIBLE_SECURITY:
    case WIFI_REASON_NO_AP_FOUND_IN_AUTHMODE_THRESHOLD:
    case WIFI_REASON_NO_AP_FOUND_IN_RSSI_THRESHOLD:
      return "not_found";
    case WIFI_REASON_AUTH_EXPIRE:
    case WIFI_REASON_4WAY_HANDSHAKE_TIMEOUT:
    case WIFI_REASON_AUTH_FAIL:
    case WIFI_REASON_HANDSHAKE_TIMEOUT:
      return "password";
    default:
      return "";
  }
}

// Follows the Wi-Fi being tried from the setup page.
static void testLoop() {
  if (test == Test::Running) {
    if (WiFi.status() == WL_CONNECTED) {
      testIp = WiFi.localIP().toString();
      saveWifi(testSsid, testPass);
      markProven(testSsid);
      test = Test::Ok;
      testSince = millis();
      Serial.printf("Wi-Fi \"%s\" OK (%s): saved, restarting in %u s\n",
                    testSsid.c_str(), testIp.c_str(),
                    (unsigned)(TEST_OK_RESTART_MS / 1000));
      return;
    }
    uint8_t reason = lastReason;  // before our own disconnect changes it
    const char* why = failReason(reason);
    // Two failures with a clear reason, or no success in time: give up.
    if ((dropCount >= 2 && *why) || millis() - testSince > TEST_TIMEOUT_MS) {
      testWhy = *why ? why : "timeout";
      test = Test::Failed;
      testPass = "";
      WiFi.disconnect();
      WiFi.mode(WIFI_AP);  // back to the setup network alone
      Serial.printf("Wi-Fi \"%s\" failed: %s (reason %u)\n", testSsid.c_str(),
                    testWhy, (unsigned)reason);
    }
  } else if (test == Test::Ok && millis() - testSince > TEST_OK_RESTART_MS) {
    ESP.restart();  // and join the saved Wi-Fi
  }
}

void begin() {
  WiFi.onEvent(
      [](arduino_event_id_t, arduino_event_info_t info) {
        lastReason = info.wifi_sta_disconnected.reason;
        dropCount = dropCount + 1;
      },
      ARDUINO_EVENT_WIFI_STA_DISCONNECTED);
  loadApCredentials();
  Preferences p;
  p.begin("wifi", true);
  staSsid = p.getString("ssid", "");
  staPass = p.getString("pass", "");
  p.end();
#ifdef WIFI_SSID
  if (!staSsid.length()) {
    staSsid = WIFI_SSID;
    staPass = WIFI_PASS;
  }
#endif
  Serial.printf("Setup network: \"%s\", password %s\n", apSsid.c_str(),
                apPass.c_str());

  staProven = staSsid.length() && provenNetwork(staSsid);

  if (!staSsid.length()) {
    Serial.println("No Wi-Fi saved.");
    startAP();
  } else if (!join()) {
    if (staProven) {
      Serial.println("This Wi-Fi has worked before: retrying every 30 s "
                     "(router still starting?)");
    } else {
      Serial.println("This Wi-Fi has never worked: wrong password?");
      startAP();
    }
  }
  if (staSsid.length()) configTime(0, 0, "pool.ntp.org");  // time for the bulb
  MDNS.begin(HOSTNAME);
  MDNS.addService("http", "tcp", 80);
}

void loop() {
  if (apMode) {
    dns.processNextRequest();
    testLoop();
    bool alone = WiFi.softAPgetStationNum() == 0;
    bool busy = test == Test::Running || test == Test::Ok;
    if (alone && !busy && millis() - lastAnnounce > SETUP_REPEAT_MS)
      announceSetup();
    if (staProven && alone && test != Test::Ok) {
      if (millis() - apSince > SETUP_IDLE_MS) {
        Serial.println("Setup network unused: back to the Wi-Fi");
        ESP.restart();
      }
    } else {
      apSince = millis();  // someone is connected: keep it open
    }
    return;
  }

  if (WiFi.status() == WL_CONNECTED) {
    if (!wasConnected) {
      Serial.printf("Wi-Fi OK: http://%s  or  http://%s.local\n",
                    WiFi.localIP().toString().c_str(), HOSTNAME);
      markProven(staSsid);
    }
    wasConnected = true;
    return;
  }
  if (wasConnected) {
    Serial.println("Wi-Fi lost, reconnecting...");
    wasConnected = false;
    lastTry = millis();  // let the automatic reconnection try first
  }
  if (staSsid.length() && millis() - lastTry > RETRY_MS) {
    WiFi.disconnect();
    startJoin();
  }
}

void startSetup() {
  if (apMode) return;
  Serial.println("Opening the setup network on request");
  startAP();
}

bool isAP() { return apMode; }
bool connected() { return !apMode && WiFi.status() == WL_CONNECTED; }
String ssid() { return apMode ? apSsid : staSsid; }
String setupPassword() { return apPass; }
const char* hostname() { return HOSTNAME; }
String ip() {
  return (apMode ? WiFi.softAPIP() : WiFi.localIP()).toString();
}

bool tryWifi(const String& ssid, const String& pass) {
  if (!apMode || test == Test::Running || test == Test::Ok) return false;
  if (!ssid.length() || ssid.length() > 32 || pass.length() > 64) return false;
  testSsid = ssid;
  testPass = pass;
  testIp = "";
  testWhy = "";
  lastReason = 0;
  dropCount = 0;
  test = Test::Running;
  testSince = millis();
  Serial.printf("Wi-Fi: trying \"%s\", the setup network stays open\n",
                ssid.c_str());
  // Both at once. The setup network moves to the channel of the home Wi-Fi:
  // phones may leave it for a few seconds.
  WiFi.mode(WIFI_AP_STA);
  WiFi.setHostname(HOSTNAME);
  WiFi.begin(ssid.c_str(), pass.c_str());
  WiFi.setTxPower(WIFI_POWER_8_5dBm);
  return true;
}

void appendTestJson(String& js) {
  static const char* NAMES[] = {"idle", "running", "ok", "failed"};
  js += ",\"test\":\"";
  js += NAMES[(int)test];
  js += "\",\"tssid\":\"" + cleanName(testSsid) + "\",\"why\":\"";
  js += testWhy;
  js += "\",\"tip\":\"" + testIp + "\"";
}

void forgetWifi() {
  Preferences p;
  p.begin("wifi", false);
  p.clear();
  p.end();
}

}  // namespace net
