// Réseau : rejoindre le Wi-Fi de la maison, sinon créer le réseau « lepro-c3 ».
//
// Ordre de priorité des identifiants :
//   1. ceux enregistrés depuis la page web (mémoire du C3) ;
//   2. ceux de src/wifi_secrets.h s'il existe (pratique en développement) ;
//   3. aucun : le C3 crée son propre réseau, et la page web s'ouvre toute
//      seule sur le téléphone qui s'y connecte (portail captif).

#include <DNSServer.h>
#include <ESPmDNS.h>
#include <Preferences.h>
#include <WiFi.h>

#include "App.h"

#if __has_include("wifi_secrets.h")
#include "wifi_secrets.h"
#endif

namespace net {

static const char* AP_SSID = "lepro-c3";
static const char* AP_PASS = "lepro1234";  // 8 caractères minimum
static const char* HOSTNAME = "lepro";     // http://lepro.local
static constexpr uint32_t JOIN_TIMEOUT_MS = 15000;

static bool apMode = false;
static DNSServer dns;
static uint32_t restartAt = 0;

static bool join(const String& ssid, const String& pass) {
  WiFi.mode(WIFI_STA);
  WiFi.setHostname(HOSTNAME);
  WiFi.begin(ssid.c_str(), pass.c_str());
  // Les C3 Super Mini ont une antenne mal adaptée : à pleine puissance,
  // beaucoup n'arrivent pas à se connecter. 8,5 dBm suffit dans une maison.
  WiFi.setTxPower(WIFI_POWER_8_5dBm);
  Serial.printf("Wi-Fi : connexion à « %s »", ssid.c_str());
  for (uint32_t t0 = millis(); millis() - t0 < JOIN_TIMEOUT_MS;) {
    if (WiFi.status() == WL_CONNECTED) {
      Serial.printf("\nWi-Fi OK : http://%s  ou  http://%s.local\n",
                    WiFi.localIP().toString().c_str(), HOSTNAME);
      return true;
    }
    delay(250);
    Serial.print('.');
  }
  Serial.printf("\n!! échec (statut %d). Réseaux 2,4 GHz visibles :\n",
                WiFi.status());
  WiFi.disconnect();
  int n = WiFi.scanNetworks();
  for (int i = 0; i < n; i++)
    Serial.printf("   « %s »  %d dBm%s\n", WiFi.SSID(i).c_str(), WiFi.RSSI(i),
                  WiFi.SSID(i) == ssid ? "  <- c'est lui" : "");
  WiFi.scanDelete();
  return false;
}

static void startAP() {
  apMode = true;
  WiFi.mode(WIFI_AP);
  WiFi.softAP(AP_SSID, AP_PASS);
  WiFi.setTxPower(WIFI_POWER_8_5dBm);
  // Toutes les requêtes DNS pointent vers nous : le téléphone croit à un
  // portail captif et ouvre la page tout seul.
  dns.start(53, "*", WiFi.softAPIP());
  Serial.printf("Wi-Fi : réseau « %s » créé (mot de passe %s), page sur "
                "http://%s\n",
                AP_SSID, AP_PASS, WiFi.softAPIP().toString().c_str());
}

void begin() {
  Preferences p;
  p.begin("wifi", true);
  String ssid = p.getString("ssid", "");
  String pass = p.getString("pass", "");
  p.end();
#ifdef WIFI_SSID
  if (!ssid.length()) {
    ssid = WIFI_SSID;
    pass = WIFI_PASS;
  }
#endif
  if (!ssid.length() || !join(ssid, pass)) startAP();
  if (!apMode) configTime(0, 0, "pool.ntp.org");  // heure pour l'ampoule
  MDNS.begin(HOSTNAME);
  MDNS.addService("http", "tcp", 80);
}

void loop() {
  if (apMode) dns.processNextRequest();
  if (restartAt && (int32_t)(millis() - restartAt) > 0) ESP.restart();
}

bool isAP() { return apMode; }
String ssid() { return apMode ? String(AP_SSID) : WiFi.SSID(); }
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
