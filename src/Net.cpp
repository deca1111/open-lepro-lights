// Réseau : rejoindre le Wi-Fi de la maison, sinon créer un réseau de
// configuration « lepro-XXXX ».
//
// Ordre de priorité des identifiants :
//   1. ceux enregistrés depuis la page web (mémoire du C3) ;
//   2. ceux de src/wifi_secrets.h s'il existe (pratique en développement).
//
// Le réseau de configuration ne s'ouvre que :
//   - s'il n'y a aucun Wi-Fi enregistré ;
//   - si le Wi-Fi enregistré n'a encore jamais fonctionné (faute de frappe) ;
//   - si on reste appuyé 5 s sur le bouton BOOT (changement de box).
// Un Wi-Fi qui a déjà fonctionné est réessayé indéfiniment : après une coupure
// de courant, le C3 redémarre souvent avant la box, et il ne doit pas rester
// bloqué sur son propre réseau.
//
// Le mot de passe du réseau de configuration est tiré au hasard une fois pour
// toutes et affiché sur le port série : il n'est écrit nulle part dans le code.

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
// Ouvert à la main alors qu'un Wi-Fi est enregistré : on le referme au bout
// de 10 min si personne ne s'y est connecté, et on retourne sur le Wi-Fi.
static constexpr uint32_t SETUP_IDLE_MS = 10 * 60 * 1000;

static String staSsid, staPass;
static String apSsid, apPass;
static bool apMode = false;
static bool wasConnected = false;
static bool staProven = false;  // le Wi-Fi enregistré a déjà fonctionné
static uint32_t lastTry = 0, apSince = 0, restartAt = 0;
static DNSServer dns;

// Mot de passe du réseau de configuration : 8 caractères sans ambiguïté
// (ni 0/O ni 1/l), tiré une fois puis gardé en mémoire.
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

// Un réseau qui a déjà fonctionné au moins une fois est « sûr » : on le
// réessaie indéfiniment au lieu d'ouvrir le réseau de configuration.
static bool provenNetwork(const String& ssid) {
  Preferences p;
  p.begin("wifi", true);
  bool ok = p.getString("ok", "") == ssid;
  p.end();
  return ok;
}

static void markProven(const String& ssid) {
  staProven = true;
  if (provenNetwork(ssid)) return;  // évite d'user la mémoire flash
  Preferences p;
  p.begin("wifi", false);
  p.putString("ok", ssid);
  p.end();
}

static void startJoin() {
  WiFi.begin(staSsid.c_str(), staPass.c_str());
  // Les C3 Super Mini ont une antenne mal adaptée : à pleine puissance,
  // beaucoup n'arrivent pas à se connecter. 8,5 dBm suffit dans une maison.
  WiFi.setTxPower(WIFI_POWER_8_5dBm);
  lastTry = millis();
}

static bool join() {
  WiFi.mode(WIFI_STA);
  WiFi.setHostname(HOSTNAME);
  WiFi.setAutoReconnect(true);
  startJoin();
  Serial.printf("Wi-Fi : connexion à « %s »", staSsid.c_str());
  for (uint32_t t0 = millis(); millis() - t0 < JOIN_TIMEOUT_MS;) {
    if (WiFi.status() == WL_CONNECTED) {
      Serial.printf("\nWi-Fi OK : http://%s  ou  http://%s.local\n",
                    WiFi.localIP().toString().c_str(), HOSTNAME);
      wasConnected = true;
      markProven(staSsid);
      return true;
    }
    delay(250);
    Serial.print('.');
  }
  Serial.printf("\n!! échec (statut %d). Réseaux 2,4 GHz visibles :\n",
                WiFi.status());
  int n = WiFi.scanNetworks();
  for (int i = 0; i < n; i++)
    Serial.printf("   « %s »  %d dBm%s\n", WiFi.SSID(i).c_str(), WiFi.RSSI(i),
                  WiFi.SSID(i) == staSsid ? "  <- c'est lui" : "");
  WiFi.scanDelete();
  startJoin();  // le scan a interrompu la tentative : on relance
  return false;
}

static void startAP() {
  apMode = true;
  apSince = millis();
  WiFi.disconnect();
  WiFi.mode(WIFI_AP);
  WiFi.softAP(apSsid.c_str(), apPass.c_str());
  WiFi.setTxPower(WIFI_POWER_8_5dBm);
  // Toutes les requêtes DNS pointent vers nous : le téléphone croit à un
  // portail captif et ouvre la page tout seul.
  dns.start(53, "*", WiFi.softAPIP());
  Serial.printf("Wi-Fi : réseau de configuration « %s » ouvert, mot de passe "
                "%s, page sur http://%s\n",
                apSsid.c_str(), apPass.c_str(),
                WiFi.softAPIP().toString().c_str());
}

void begin() {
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
  Serial.printf("Réseau de configuration : « %s », mot de passe %s\n",
                apSsid.c_str(), apPass.c_str());

  staProven = staSsid.length() && provenNetwork(staSsid);

  if (!staSsid.length()) {
    Serial.println("Aucun Wi-Fi enregistré.");
    startAP();
  } else if (!join()) {
    if (staProven) {
      Serial.println("Ce Wi-Fi a déjà fonctionné : nouvel essai toutes les "
                     "30 s (box encore en train de démarrer ?)");
    } else {
      Serial.println("Ce Wi-Fi n'a jamais fonctionné : mot de passe erroné ?");
      startAP();
    }
  }
  if (staSsid.length()) configTime(0, 0, "pool.ntp.org");  // heure pour l'ampoule
  MDNS.begin(HOSTNAME);
  MDNS.addService("http", "tcp", 80);
}

void loop() {
  if (restartAt && (int32_t)(millis() - restartAt) > 0) ESP.restart();

  if (apMode) {
    dns.processNextRequest();
    if (staProven && WiFi.softAPgetStationNum() == 0) {
      if (millis() - apSince > SETUP_IDLE_MS) {
        Serial.println("Réseau de configuration inutilisé : retour au Wi-Fi");
        ESP.restart();
      }
    } else {
      apSince = millis();  // quelqu'un est connecté : on ne ferme pas
    }
    return;
  }

  if (WiFi.status() == WL_CONNECTED) {
    if (!wasConnected) {
      Serial.printf("Wi-Fi OK : http://%s  ou  http://%s.local\n",
                    WiFi.localIP().toString().c_str(), HOSTNAME);
      markProven(staSsid);
    }
    wasConnected = true;
    return;
  }
  if (wasConnected) {
    Serial.println("Wi-Fi perdu, reconnexion...");
    wasConnected = false;
    lastTry = millis();  // la reconnexion automatique essaie d'abord
  }
  if (staSsid.length() && millis() - lastTry > RETRY_MS) {
    WiFi.disconnect();
    startJoin();
  }
}

void startSetup() {
  if (apMode) return;
  Serial.println("Ouverture du réseau de configuration à la demande");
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

bool saveWifi(const String& ssid, const String& pass) {
  if (!ssid.length() || ssid.length() > 32 || pass.length() > 64) return false;
  Preferences p;
  p.begin("wifi", false);
  p.putString("ssid", ssid);
  p.putString("pass", pass);
  p.end();
  restartAt = millis() + 1500;  // le temps de répondre à la page
  return true;
}

void forgetWifi() {
  Preferences p;
  p.begin("wifi", false);
  p.clear();
  p.end();
}

}  // namespace net
