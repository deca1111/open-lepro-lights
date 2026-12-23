// Serial console (115200 baud): to test and debug without the web page.

#include "App.h"

namespace console {

static void help() {
  Serial.println(
      "Commands (n = bulb number, 1 by default):\n"
      "  list                   bulbs added and nearby\n"
      "  scan                   search for bulbs (20 s)\n"
      "  add <mac> [name]       add a bulb\n"
      "  rm <n>                 remove a bulb\n"
      "  [n] on | off | t       switch on, off, toggle\n"
      "  [n] w <bri> [temp]     white: bri 10-1000, temp 0 warm - 1000 cool\n"
      "  [n] c <hue> [sat] [val]  colour: hue 0-360, sat/val 0-1000\n"
      "  [n] j <json>           raw JSON, e.g. j {\"d1\":1}\n"
      "  [n] q                  read the bulb state again\n"
      "  v                      show / hide the frames exchanged\n"
      "  wifi                   Wi-Fi status and setup password\n"
      "  wifi setup             open the setup network\n"
      "  wifi forget            forget the saved Wi-Fi\n"
      "  reboot                 restart");
}

static void list() {
  Serial.printf("Bridge v%s, %s \"%s\" %s\n", APP_VERSION,
                net::isAP() ? "setup network" : "Wi-Fi", net::ssid().c_str(),
                net::ip().c_str());
  for (int i = 0; i < bridge::count(); i++) {
    const bridge::Slot& s = bridge::at(i);
    const LeproState& st = s.bulb->state();
    Serial.printf("  %d. %-16s %s  %-10s", i + 1, s.name.c_str(),
                  s.bulb->mac(), bridge::linkName(s));
    if (st.known)
      Serial.printf(" %s %s", st.on ? "on" : "off",
                    st.colour ? "colour" : "white");
    Serial.println();
  }
  for (const auto& f : bridge::nearby())
    Serial.printf("  nearby: %s  %d dBm%s\n", f.mac.c_str(), f.rssi,
                  f.setup == lepro::Setup::New ? "  new" : "");
}

static void run(String line) {
  line.trim();
  if (!line.length()) return;

  // Optional bulb number first: "2 on".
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
  // "c120" or "w500" without a space.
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
    Serial.println("Searching for 20 s, then type list");
    return;
  }
  if (cmd == "add") {
    int s2 = args.indexOf(' ');
    String mac = s2 < 0 ? args : args.substring(0, s2);
    String name = s2 < 0 ? "" : args.substring(s2 + 1);
    Serial.println(bridge::add(mac, name) ? "Added"
                                          : "Not possible (MAC? maximum reached?)");
    return;
  }
  if (cmd == "rm") {
    int i = a - 1;
    bool ok = i >= 0 && i < bridge::count() &&
              bridge::remove(bridge::at(i).bulb->mac());
    Serial.println(ok ? "Removed" : "Unknown number");
    return;
  }
  if (cmd == "v") {
    LeproBulb::verbose = !LeproBulb::verbose;
    Serial.printf("Frames %s\n", LeproBulb::verbose ? "shown" : "hidden");
    return;
  }
  if (cmd == "wifi" && !args.length()) {
    Serial.printf("%s \"%s\" %s\nSetup network password: %s\n",
                  net::isAP()        ? "Setup network"
                  : net::connected() ? "Connected to"
                                     : "Waiting for",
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
    Serial.println("Wi-Fi forgotten, type reboot");
    return;
  }
  if (cmd == "reboot") ESP.restart();

  if (idx < 0 || idx >= bridge::count()) {
    Serial.println("No bulb with this number (type list)");
    return;
  }
  LeproBulb* bulb = bridge::at(idx).bulb;
  if (!bulb->ready()) {
    Serial.println("This bulb is not connected");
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
    Serial.printf("Unknown command: %s (type help)\n", line.c_str());
    return;
  }
  if (!ok) Serial.println("!! could not send");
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
