// Console série (115200 bauds) : pour tester et déboguer sans la page web.

#include "App.h"

namespace console {

static void help() {
  Serial.println(
      "Commandes (n = numéro de l'ampoule, 1 par défaut) :\n"
      "  list                   ampoules ajoutées et à proximité\n"
      "  scan                   rechercher des ampoules (20 s)\n"
      "  add <mac> [nom]        ajouter une ampoule\n"
      "  rm <n>                 retirer une ampoule\n"
      "  [n] on | off | t       allumer, éteindre, basculer\n"
      "  [n] w <lum> [temp]     blanc : lum 10-1000, temp 0 chaud - 1000 froid\n"
      "  [n] c <teinte> [sat] [val]  couleur : teinte 0-360, sat/val 0-1000\n"
      "  [n] j <json>           JSON brut, ex. j {\"d1\":1}\n"
      "  [n] q                  relire l'état de l'ampoule\n"
      "  v                      afficher / masquer les trames échangées\n"
      "  wifi                   état du Wi-Fi et mot de passe de configuration\n"
      "  wifi setup             ouvrir le réseau de configuration\n"
      "  wifi forget            oublier le Wi-Fi enregistré\n"
      "  reboot                 redémarrer");
}

static void list() {
  Serial.printf("Pont v%s, %s « %s » %s\n", APP_VERSION,
                net::isAP() ? "réseau de configuration" : "Wi-Fi", net::ssid().c_str(),
                net::ip().c_str());
  for (int i = 0; i < bridge::count(); i++) {
    const bridge::Slot& s = bridge::at(i);
    const LeproState& st = s.bulb->state();
    Serial.printf("  %d. %-16s %s  %-10s", i + 1, s.name.c_str(),
                  s.bulb->mac(), bridge::linkName(s));
    if (st.known)
      Serial.printf(" %s %s", st.on ? "allumée" : "éteinte",
                    st.colour ? "couleur" : "blanc");
    Serial.println();
  }
  for (const auto& f : bridge::nearby())
    Serial.printf("  à proximité : %s  %d dBm\n", f.mac.c_str(), f.rssi);
}

static void run(String line) {
  line.trim();
  if (!line.length()) return;

  // Numéro d'ampoule optionnel en tête : « 2 on ».
  int idx = 0;
  if (isdigit(line[0])) {
    int sp = line.indexOf(' ');
    if (sp > 0) {
      idx = line.substring(0, sp).toInt() - 1;
      line = line.substring(sp + 1);
      line.trim();
    }
  }
  int sp = line.indexOf(' ');
  String cmd = sp < 0 ? line : line.substring(0, sp);
  String args = sp < 0 ? "" : line.substring(sp + 1);
  args.trim();
  // « c120 » ou « w500 » sans espace.
  if (sp < 0 && cmd.length() > 1 && (cmd[0] == 'c' || cmd[0] == 'w') &&
      isdigit(cmd[1])) {
    args = cmd.substring(1);
    cmd = cmd.substring(0, 1);
  }
  int a = -1, b = -1, c = -1;
  sscanf(args.c_str(), "%d %d %d", &a, &b, &c);

  if (cmd == "help" || cmd == "?") return help();
  if (cmd == "list" || cmd == "ls") return list();
  if (cmd == "scan") {
    bridge::startDiscovery();
    Serial.println("Recherche pendant 20 s, puis tape list");
    return;
  }
  if (cmd == "add") {
    int s2 = args.indexOf(' ');
    String mac = s2 < 0 ? args : args.substring(0, s2);
    String name = s2 < 0 ? "" : args.substring(s2 + 1);
    Serial.println(bridge::add(mac, name) ? "Ajoutée" : "Impossible (MAC ? maximum atteint ?)");
    return;
  }
  if (cmd == "rm") {
    int i = a - 1;
    bool ok = i >= 0 && i < bridge::count() &&
              bridge::remove(bridge::at(i).bulb->mac());
    Serial.println(ok ? "Retirée" : "Numéro inconnu");
    return;
  }
  if (cmd == "v") {
    LeproBulb::verbose = !LeproBulb::verbose;
    Serial.printf("Trames %s\n", LeproBulb::verbose ? "affichées" : "masquées");
    return;
  }
  if (cmd == "wifi" && !args.length()) {
    Serial.printf("%s « %s » %s\nRéseau de configuration : mot de passe %s\n",
                  net::isAP()        ? "Réseau de configuration"
                  : net::connected() ? "Connecté à"
                                     : "En attente de",
                  net::ssid().c_str(), net::ip().c_str(),
                  net::setupPassword().c_str());
    return;
  }
  if (cmd == "wifi" && args == "setup") {
    net::startSetup();
    return;
  }
  if (cmd == "wifi" && args == "forget") {
    net::forgetWifi();
    Serial.println("Wi-Fi oublié, tape reboot");
    return;
  }
  if (cmd == "reboot") ESP.restart();

  if (idx < 0 || idx >= bridge::count()) {
    Serial.println("Pas d'ampoule à ce numéro (tape list)");
    return;
  }
  LeproBulb* bulb = bridge::at(idx).bulb;
  if (!bulb->ready()) {
    Serial.println("Cette ampoule n'est pas connectée");
    return;
  }
  bool ok = true;
  if (cmd == "on") ok = bulb->setPower(true);
  else if (cmd == "off") ok = bulb->setPower(false);
  else if (cmd == "t") ok = bulb->setPower(!bulb->state().on);
  else if (cmd == "w" && a >= 0) ok = bulb->setWhite(a, b < 0 ? bulb->state().temp : b);
  else if (cmd == "c" && a >= 0)
    ok = bulb->setColour(a, b < 0 ? 1000 : b, c < 0 ? 1000 : c);
  else if (cmd == "j" && args.length()) ok = bulb->sendJson(args.c_str());
  else if (cmd == "q") ok = bulb->queryState();
  else {
    Serial.printf("Commande inconnue : %s (tape help)\n", line.c_str());
    return;
  }
  if (!ok) Serial.println("!! envoi impossible");
}

void loop() {
  static String line;
  while (Serial.available()) {
    char ch = Serial.read();
    if (ch == '\n' || ch == '\r') {
      if (line.length()) run(line);
      line = "";
    } else if (line.length() < 200) {
      line += ch;
    }
  }
}

}  // namespace console
