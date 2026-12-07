// Page web et API JSON du pont.
//
//   GET  /               la page (web/index.html, embarquée à la compilation)
//   GET  /api/state      état du pont, des ampoules et de celles à proximité
//   POST /api/set        mac + (on=0|1) ou (mode=white&bright&temp)
//                        ou (mode=colour&h&s&v)
//   POST /api/add        mac [name]     POST /api/remove   mac
//   POST /api/rename     mac name       POST /api/identify mac
//   POST /api/scan       lancer une recherche de 20 s
//   POST /api/wifi       ssid pass      (réseau de configuration seulement)
//
// Protections de l'API (la page n'a pas de mot de passe : tout appareil du
// Wi-Fi peut piloter les lampes, comme pour la plupart des objets connectés) :
//   - les POST exigent l'en-tête « X-Lepro: 1 ». Un autre site ouvert dans le
//     navigateur ne peut pas l'ajouter sans l'accord du pont (requête CORS
//     préalable, que le pont ne donne jamais) : il ne peut donc rien commander ;
//   - l'en-tête Host doit être l'adresse IP du pont ou son nom local. Ça bloque
//     un site qui ferait pointer son propre nom de domaine vers le pont
//     (« DNS rebinding ») pour contourner la règle précédente.

#include <WebServer.h>

#include "App.h"

// web/index.html, ajouté au firmware par board_build.embed_txtfiles
extern const char INDEX_HTML[] asm("_binary_web_index_html_start");

namespace web {

static WebServer server(80);

// Noms sous lesquels le pont peut être joint : « lepro », « lepro.local »,
// ou le nom que lui donne la box (lepro.lan, lepro.home...). Ces suffixes ne
// peuvent pas être achetés sur Internet, contrairement à un vrai domaine.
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

// Enregistre une route de l'API, avec les vérifications ci-dessus.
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
    js += s.name + "\"}";  // déjà nettoyé par cleanName()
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
  // Changer de Wi-Fi n'est possible que depuis le réseau de configuration,
  // ouvert en restant appuyé 5 s sur BOOT : il faut avoir le pont en main.
  api("/api/wifi", HTTP_POST, [] {
    if (!net::isAP()) return reply(false);
    reply(net::saveWifi(server.arg("ssid"), server.arg("pass")));
  });
  // Portail captif : toute autre adresse renvoie vers la page.
  server.onNotFound([] {
    server.sendHeader("Location", "http://" + net::ip() + "/");
    server.send(302, "text/plain", "");
  });
  server.begin();
}

void loop() { server.handleClient(); }

}  // namespace web
