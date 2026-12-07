// LeproBulb : une connexion Bluetooth à une ampoule Lepro.
//
// Utilisation :
//   LeproBulb bulb("fc:e8:c0:11:6d:16");
//   bulb.connect(adresseVueAuScan);   // bloquant, quelques centaines de ms
//   ... dans loop() : bulb.poll();
//   if (bulb.ready()) bulb.setColour(120, 1000, 1000);
//
// Toutes les méthodes s'appellent depuis la même tâche (loop()). La pile
// Bluetooth ne fait que déposer les notifications dans une file.
#pragma once
#include <Arduino.h>
#include <NimBLEDevice.h>

#include "LeproProtocol.h"

struct LeproState {
  bool known = false;   // false tant qu'on n'a rien lu ni envoyé
  bool on = false;      // d1
  bool colour = false;  // d2 : 0 = blanc, 1 = couleur
  int bright = 1000;    // d3 : luminosité du blanc, 10-1000
  int temp = 500;       // d4 : température du blanc, 0-1000
  int hue = 0;          // d5 : teinte 0-360
  int sat = 1000;       //      saturation 0-1000
  int val = 1000;       //      luminosité de la couleur 10-1000
};

class LeproBulb {
 public:
  enum class Link : uint8_t { Offline, Handshake, Ready };

  explicit LeproBulb(const char* mac);
  ~LeproBulb();
  LeproBulb(const LeproBulb&) = delete;
  LeproBulb& operator=(const LeproBulb&) = delete;

  const char* mac() const { return mac_; }
  Link link() const { return link_; }
  bool ready() const { return link_ == Link::Ready; }
  const LeproState& state() const { return state_; }

  // Se connecte et lance la poignée de main. Bloquant (<= timeoutMs).
  bool connect(const NimBLEAddress& addr, uint32_t timeoutMs = 4000);
  void disconnect();
  // À appeler souvent : traite les réponses, détecte les déconnexions.
  void poll();

  bool setPower(bool on);
  bool setWhite(int bright, int temp);
  bool setColour(int hue, int sat, int val);
  bool sendJson(const char* json);  // JSON brut, ex. {"d1":1}
  bool queryState();                // l'ampoule répond par 0x1103

  // Journal (nullptr = silencieux) et niveau de détail.
  static Print* log;
  static bool verbose;  // affiche chaque trame envoyée et reçue

 private:
  struct Chunk {
    uint16_t len;
    uint8_t data[244];
  };
  class Callbacks : public NimBLEClientCallbacks {
   public:
    explicit Callbacks(LeproBulb* b) : bulb(b) {}
    void onDisconnect(NimBLEClient*, int reason) override;
    LeproBulb* bulb;
  };

  bool sendFrame(uint16_t cmd, const uint8_t* payload, size_t len);
  bool sendEncrypted(uint16_t cmd, const uint8_t* plain, size_t len);
  void handleFrame(const lepro::Frame& f);
  void applyReport(const char* json);
  void dropLink(const char* why);

  char mac_[18];
  uint8_t macBytes_[6];
  uint8_t keyStatic_[16], keySession_[16];
  uint16_t seq_ = 1;
  uint16_t mtu_ = 23;
  Link link_ = Link::Offline;
  uint32_t handshakeAt_ = 0;
  LeproState state_;

  NimBLEClient* client_ = nullptr;
  NimBLERemoteCharacteristic* chWrite_ = nullptr;
  Callbacks callbacks_{this};
  QueueHandle_t rxQueue_;
  volatile bool dropped_ = false;
  volatile int dropReason_ = 0;
  uint8_t rxBuf_[1024];
  size_t rxLen_ = 0;
};
