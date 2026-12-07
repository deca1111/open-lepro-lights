// Web page and JSON API of the bridge.
//
//   GET  /               the page (web/index.html, embedded at build time)
//   GET  /api/state      state of the bridge, its bulbs and the ones nearby
//   POST /api/set        mac + (on=0|1) or (mode=white&bright&temp)
//                        or (mode=colour&h&s&v)
//   POST /api/add        mac [name]     POST /api/remove   mac
//   POST /api/rename     mac name       POST /api/identify mac
//   POST /api/scan       search for bulbs for 20 s
//   POST /api/wifi       ssid pass      (setup network only)
//
// API protections (the page has no password: any device on the Wi-Fi can
// control the lights, as with most smart home devices):
//   - POST requests need the "X-Lepro: 1" header. Another website open in the
//     browser cannot add it without the bridge's consent (CORS preflight,
//     which the bridge never grants), so it cannot send any command;
//   - the Host header must be the bridge's IP address or its local name. This
//     blocks a website that would point its own domain name at the bridge
//     ("DNS rebinding") to get around the previous rule.

#include <WebServer.h>

#include "App.h"

// web/index.html, added to the firmware by board_build.embed_txtfiles
extern const char INDEX_HTML[] asm("_binary_web_index_html_start");

namespace web {

static WebServer server(80);

// Names the bridge can be reached by: "lepro", "lepro.local", or the name
// the router gives it (lepro.lan, lepro.home...). These suffixes cannot be
// bought on the Internet, unlike a real domain.
static bool localHost(String host) {
  int colon = host.indexOf(':');
  if (colon >= 0) host.remove(colon);
  host.toLowerCase();
  if (host.endsWith(".")) host.remove(host.length() - 1);
  if (host == net::ip()) return true;
  String name = net::hostname();
  if (host == name) return true;
  static const char* SUFFIXES[] = {".local", ".lan", ".home", ".home.arpa",
                                   ".localdomain", ".internal"};
  for (const char* s : SUFFIXES)
    if (host == name + s) return true;
  return false;
}

static bool trusted(bool write) {
  if (localHost(server.hostHeader()) &&
      (!write || server.header("X-Lepro") == "1"))
    return true;
  server.send(403, "application/json", "{\"ok\":false}");
  return false;
}

// Registers an API route, with the checks above.
static void api(const char* path, HTTPMethod method,
                std::function<void()> handler) {
  server.on(path, method, [method, handler] {
    if (trusted(method != HTTP_GET)) handler();
  });
}

static void reply(bool ok) {
  if (ok) server.send(200, "application/json", "{\"ok\":true}");
  else server.send(400, "application/json", "{\"ok\":false}");
}

static void sendState() {
  String js;
  js.reserve(1024);
  js += "{\"v\":\"" APP_VERSION "\",\"max\":";
  js += bridge::MAX_BULBS;
  js += ",\"disc\":";
  js += bridge::discovering() ? "true" : "false";
  js += ",\"net\":{\"ap\":";
  js += net::isAP() ? "true" : "false";
  js += ",\"ssid\":\"" + cleanName(net::ssid()) + "\",\"ip\":\"" + net::ip() +
        "\"},\"bulbs\":[";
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
    js += "{\"mac\":\"" + f.mac + "\",\"rssi\":" + String(f.rssi) + "}";
    first = false;
  }
  js += "]}";
  server.sendHeader("Cache-Control", "no-store");
  server.send(200, "application/json", js);
}

static void handleSet() {
  int i = bridge::find(server.arg("mac"));
  if (i < 0) return reply(false);
  LeproBulb* b = bridge::at(i).bulb;
  if (!b->ready()) return reply(false);
  bool ok;
  if (server.hasArg("on")) {
    ok = b->setPower(server.arg("on").toInt() != 0);
  } else if (server.arg("mode") == "colour") {
    ok = b->setColour(server.arg("h").toInt(), server.arg("s").toInt(),
                      server.arg("v").toInt());
  } else if (server.arg("mode") == "white") {
    ok = b->setWhite(server.arg("bright").toInt(), server.arg("temp").toInt());
  } else {
    ok = false;
  }
  reply(ok);
}

void begin() {
  static const char* HEADERS[] = {"X-Lepro"};
  server.collectHeaders(HEADERS, 1);
  server.on("/", HTTP_GET, [] {
    server.sendHeader("Cache-Control", "no-cache");
    server.send(200, "text/html; charset=utf-8", INDEX_HTML);
  });
  api("/api/state", HTTP_GET, sendState);
  api("/api/set", HTTP_POST, handleSet);
  api("/api/add", HTTP_POST, [] {
    reply(bridge::add(server.arg("mac"), server.arg("name")));
  });
  api("/api/remove", HTTP_POST,
      [] { reply(bridge::remove(server.arg("mac"))); });
  api("/api/rename", HTTP_POST, [] {
    reply(bridge::rename(server.arg("mac"), server.arg("name")));
  });
  api("/api/identify", HTTP_POST, [] {
    int i = bridge::find(server.arg("mac"));
    bridge::identify(i);
    reply(i >= 0);
  });
  api("/api/scan", HTTP_POST, [] {
    bridge::startDiscovery();
    reply(true);
  });
  // Changing the Wi-Fi is only possible from the setup network, opened by
  // holding BOOT for 5 s: you need the bridge in your hands.
  api("/api/wifi", HTTP_POST, [] {
    if (!net::isAP()) return reply(false);
    reply(net::saveWifi(server.arg("ssid"), server.arg("pass")));
  });
  // Captive portal: any other address redirects to the page.
  server.onNotFound([] {
    server.sendHeader("Location", "http://" + net::ip() + "/");
    server.send(302, "text/plain", "");
  });
  server.begin();
}

void loop() { server.handleClient(); }

}  // namespace web
