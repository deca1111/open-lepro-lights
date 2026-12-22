// LeproBulb: one Bluetooth connection to a Lepro bulb.
//
// Usage:
//   LeproBulb bulb("fc:e8:c0:11:6d:16");
//   bulb.connect(addressSeenByScan);   // blocking, a few hundred ms
//   ... in loop(): bulb.poll();
//   if (bulb.ready()) bulb.setColour(120, 1000, 1000);
//
// Call every method from the same task (loop()). The Bluetooth stack only
// pushes notifications into a queue.
#pragma once
#include <Arduino.h>
#include <NimBLEDevice.h>

#include "LeproProtocol.h"

struct LeproState {
  bool known = false;   // false until something was read or sent
  bool on = false;      // d1
  bool colour = false;  // d2: 0 = white, 1 = colour
  int bright = 1000;    // d3: white brightness, 10-1000
  int temp = 500;       // d4: white temperature, 0 warm - 1000 cool
  int hue = 0;          // d5: hue 0-360
  int sat = 1000;       //     saturation 0-1000
  int val = 1000;       //     colour brightness 10-1000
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

  // Connects and starts the handshake. Blocking (<= timeoutMs).
  // bond: also set the bulb up (see lepro::Setup::New). Only for a new bulb
  // that its owner has just added.
  bool connect(const NimBLEAddress& addr, bool bond = false,
               uint32_t timeoutMs = 4000);
  void disconnect();
  // True once connect(..., bond = true) has sent the bond command, even if the
  // reply was lost: the next advertisement then tells whether it worked.
  bool bondSent() const { return bondSent_; }
  // Makes the bulb forget its setup: it blinks blue, like a new one. Must be
  // ready(). Blocking (<= timeoutMs). true = the bulb confirmed.
  bool unbond(uint32_t timeoutMs = 1500);
  // Call often: handles replies, detects disconnections.
  void poll();

  bool setPower(bool on);
  bool setWhite(int bright, int temp);
  bool setColour(int hue, int sat, int val);
  bool sendJson(const char* json);  // raw JSON, e.g. {"d1":1}
  bool queryState();                // the bulb replies with 0x1103

  // Log output (nullptr = silent) and level of detail.
  static Print* log;
  static bool verbose;  // print every frame sent and received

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
  bool bond_ = false;     // set the bulb up after the handshake
  bool bonding_ = false;  // waiting for the reply
  bool bondSent_ = false;
  bool unbonded_ = false;
  LeproState state_;

  NimBLEClient* client_ = nullptr;
  NimBLERemoteCharacteristic* chWrite_ = nullptr;
  Callbacks callbacks_{this};
  QueueHandle_t rxQueue_;
  volatile bool dropped_ = false;
  volatile bool linkUp_ = false;  // until onDisconnect, unlike isConnected()
  volatile int dropReason_ = 0;
  uint8_t rxBuf_[1024];
  size_t rxLen_ = 0;
};
