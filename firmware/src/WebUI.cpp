// Web page and JSON API of the bridge.
//
//   GET  /               the page (web/index.html, embedded at build time)
//   GET  /api/state      state of the bridge, its bulbs and the ones nearby
//   POST /api/set        mac + (on=0|1) or (mode=white&bright&temp)
//                        or (mode=colour&h&s&v)
//   POST /api/add        mac [name]     POST /api/remove   mac
//   POST /api/rename     mac name       POST /api/identify mac
//   POST /api/scan       search for bulbs for 20 s
//   POST /api/wifi       ssid pass      (setup network only): try this Wi-Fi,
//                        the result shows up in /api/state
//
// The server is asynchronous: it serves several phones and computers at
// once, and a browser that opens a connection without using it (Chrome does
// this to save time) no longer blocks everyone else. Its requests run in
// their own task, so:
//   - /api/state answers with a copy of the state, refreshed by the main loop
//     a few times per second: it never waits, even while a bulb connects;
//   - commands take the lock (see App.h) before touching the bulbs.
//
// API protections (the page has no password: any device on the Wi-Fi can
// control the lights, as with most smart home devices):
//   - POST requests need the "X-Lepro: 1" header. Another website open in the
//     browser cannot add it without the bridge's consent (CORS preflight,
//     which the bridge never grants), so it cannot send any command;
//   - the Host header must be the bridge's IP address or its local name. This
//     blocks a website that would point its own domain name at the bridge
//     ("DNS rebinding") to get around the previous rule.

#include <ESPAsyncWebServer.h>

#include "App.h"

// web/index.html, added to the firmware by board_build.embed_txtfiles
extern const char INDEX_HTML[] asm("_binary_web_index_html_start");

namespace web {

static constexpr uint32_t PUBLISH_MS = 300;    // refresh of the state copy
static constexpr uint32_t LOCK_WAIT_MS = 2000; // a command waits this long

static AsyncWebServer server(80);
static size_t indexLen;

// Copy of the state for the requests, and the address they must use.
static SemaphoreHandle_t snapMutex;
static String snapState = "{}", snapIp;
static uint32_t lastPublish;

static String copyOf(const String& snap) {
  xSemaphoreTake(snapMutex, portMAX_DELAY);
  String s = snap;
  xSemaphoreGive(snapMutex);
  return s;
}

// Names the bridge can be reached by: "lepro", "lepro.local", or the name
// the router gives it (lepro.lan, lepro.home...). These suffixes cannot be
// bought on the Internet, unlike a real domain.
static bool localHost(String host) {
  int colon = host.indexOf(':');
  if (colon >= 0) host.remove(colon);
  host.toLowerCase();
  if (host.endsWith(".")) host.remove(host.length() - 1);
  if (host == copyOf(snapIp)) return true;
  String name = net::hostname();
  if (host == name) return true;
  static const char* SUFFIXES[] = {".local", ".lan", ".home", ".home.arpa",
                                   ".localdomain", ".internal"};
  for (const char* s : SUFFIXES)
    if (host == name + s) return true;
  return false;
}

static void sendJson(AsyncWebServerRequest* r, int code, const String& js) {
  AsyncWebServerResponse* res = r->beginResponse(code, "application/json", js);
  res->addHeader("Cache-Control", "no-store");
  r->send(res);
}

static void reply(AsyncWebServerRequest* r, bool ok) {
  sendJson(r, ok ? 200 : 400, ok ? "{\"ok\":true}" : "{\"ok\":false}");
}

static bool trusted(AsyncWebServerRequest* r, bool write) {
  if (localHost(r->host()) && (!write || r->header("X-Lepro") == "1"))
    return true;
  sendJson(r, 403, "{\"ok\":false}");
  return false;
}

// Built by the main loop, with the lock held.
static String buildState() {
  String js;
  js.reserve(1024);
  js += "{\"v\":\"" APP_VERSION "\",\"max\":";
  js += bridge::MAX_BULBS;
  js += ",\"disc\":";
  js += bridge::discovering() ? "true" : "false";
  js += ",\"net\":{\"ap\":";
  js += net::isAP() ? "true" : "false";
  js += ",\"ssid\":\"" + cleanName(net::ssid()) + "\",\"ip\":\"" + net::ip() +
        "\"";
  net::appendTestJson(js);
  js += "},\"bulbs\":[";
  for (int i = 0; i < bridge::count(); i++) {
    const bridge::Slot& s = bridge::at(i);
    const LeproState& st = s.bulb->state();
    char buf[200];
    snprintf(buf, sizeof buf,
             "%s{\"mac\":\"%s\",\"link\":\"%s\",\"rssi\":%d,\"known\":%s,"
             "\"on\":%s,\"mode\":\"%s\",\"bright\":%d,\"temp\":%d,\"h\":%d,"
             "\"s\":%d,\"v\":%d,\"name\":\"",
             i ? "," : "", s.bulb->mac(), bridge::linkName(s), s.rssi,
             st.known ? "true" : "false", st.on ? "true" : "false",
             st.colour ? "colour" : "white", st.bright, st.temp, st.hue,
             st.sat, st.val);
    js += buf;
    js += s.name + "\"}";  // already cleaned by cleanName()
  }
  js += "],\"found\":[";
  bool first = true;
  for (const auto& f : bridge::nearby()) {
    js += first ? "" : ",";
    js += "{\"mac\":\"" + f.mac + "\",\"rssi\":" + String(f.rssi) +
          ",\"new\":" + (f.setup == lepro::Setup::New ? "true" : "false") +
          "}";
    first = false;
  }
  js += "]}";
  return js;
}

// With the lock held.
static void publish() {
  String js = buildState(), ip = net::ip();
  xSemaphoreTake(snapMutex, portMAX_DELAY);
  snapState = js;
  snapIp = ip;
  xSemaphoreGive(snapMutex);
  lastPublish = millis();
}

// A command: checked, run with the lock, then the new state is published so
// that the next /api/state shows it.
static void command(const char* path,
                    std::function<void(AsyncWebServerRequest*)> handler) {
  server.on(path, HTTP_POST, [handler](AsyncWebServerRequest* r) {
    if (!trusted(r, true)) return;
    if (!lock::take(LOCK_WAIT_MS)) {  // a bulb is connecting: try again
      sendJson(r, 503, "{\"ok\":false,\"busy\":true}");
      return;
    }
    handler(r);
    publish();
    lock::give();
  });
}

static void handleSet(AsyncWebServerRequest* r) {
  int i = bridge::find(r->arg("mac"));
  if (i < 0) return reply(r, false);
  LeproBulb* b = bridge::at(i).bulb;
  if (!b->ready()) return reply(r, false);
  bool ok;
  if (r->hasArg("on")) {
    ok = b->setPower(r->arg("on").toInt() != 0);
  } else if (r->arg("mode") == "colour") {
    ok = b->setColour(r->arg("h").toInt(), r->arg("s").toInt(),
                      r->arg("v").toInt());
  } else if (r->arg("mode") == "white") {
    ok = b->setWhite(r->arg("bright").toInt(), r->arg("temp").toInt());
  } else {
    ok = false;
  }
  reply(r, ok);
}

void begin() {
  snapMutex = xSemaphoreCreateMutex();
  indexLen = strlen(INDEX_HTML);
  publish();

  server.on("/", HTTP_GET, [](AsyncWebServerRequest* r) {
    AsyncWebServerResponse* res = r->beginResponse(
        200, "text/html; charset=utf-8", (const uint8_t*)INDEX_HTML, indexLen);
    res->addHeader("Cache-Control", "no-cache");
    r->send(res);
  });
  server.on("/api/state", HTTP_GET, [](AsyncWebServerRequest* r) {
    if (trusted(r, false)) sendJson(r, 200, copyOf(snapState));
  });
  command("/api/set", handleSet);
  command("/api/add", [](AsyncWebServerRequest* r) {
    reply(r, bridge::add(r->arg("mac"), r->arg("name")));
  });
  command("/api/remove", [](AsyncWebServerRequest* r) {
    bool needsReset = false;
    if (!bridge::remove(r->arg("mac"), &needsReset)) return reply(r, false);
    sendJson(r, 200, needsReset ? "{\"ok\":true,\"needsReset\":true}"
                                : "{\"ok\":true}");
  });
  command("/api/rename", [](AsyncWebServerRequest* r) {
    reply(r, bridge::rename(r->arg("mac"), r->arg("name")));
  });
  command("/api/identify", [](AsyncWebServerRequest* r) {
    int i = bridge::find(r->arg("mac"));
    bridge::identify(i);
    reply(r, i >= 0);
  });
  command("/api/scan", [](AsyncWebServerRequest* r) {
    bridge::startDiscovery();
    reply(r, true);
  });
  // Changing the Wi-Fi is only possible from the setup network, opened by
  // holding BOOT for 5 s: you need the bridge in your hands.
  command("/api/wifi", [](AsyncWebServerRequest* r) {
    reply(r, net::isAP() && net::tryWifi(r->arg("ssid"), r->arg("pass")));
  });
  // Captive portal: any other address redirects to the page.
  server.onNotFound([](AsyncWebServerRequest* r) {
    r->redirect("http://" + copyOf(snapIp) + "/");
  });
  server.begin();
}

// Main loop, lock held: refresh the copy of the state.
void loop() {
  if (millis() - lastPublish >= PUBLISH_MS) publish();
}

}  // namespace web
