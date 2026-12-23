#include "LeproBulb.h"

#include <time.h>

static const NimBLEUUID SVC_UUID("1e2aa501-7292-4263-a8f1-be907f039a1f");
static const NimBLEUUID WRITE_UUID("1e2aa502-7292-4263-a8f1-be907f039a1f");
static const NimBLEUUID NOTIFY_UUID("1e2aa503-7292-4263-a8f1-be907f039a1f");

// The bulb expects a Unix time in the handshake. Without NTP we send a fixed
// plausible date (it only uses it for its timers).
static constexpr uint32_t FALLBACK_EPOCH = 1796515200;  // 6 Dec 2026
static constexpr uint32_t HANDSHAKE_TIMEOUT_MS = 3000;

// Of both bond and unbond: u32 5A5AA5A5, u32 0.
static const uint8_t BOND_PAYLOAD[8] = {0x5A, 0x5A, 0xA5, 0xA5};

Print* LeproBulb::log = nullptr;
bool LeproBulb::verbose = false;

#define LOGF(...) \
  do {            \
    if (log) log->printf(__VA_ARGS__); \
  } while (0)

static void logHex(Print* p, const uint8_t* d, size_t n) {
  for (size_t i = 0; i < n; i++) p->printf("%02x", d[i]);
}

LeproBulb::LeproBulb(const char* mac) {
  strncpy(mac_, mac, sizeof mac_ - 1);
  mac_[sizeof mac_ - 1] = 0;
  for (char* c = mac_; *c; c++) *c = tolower(*c);
  lepro::parseMac(mac_, macBytes_);
  lepro::staticKey(macBytes_, keyStatic_);
  rxQueue_ = xQueueCreate(8, sizeof(Chunk));
}

LeproBulb::~LeproBulb() {
  if (client_) {
    // Notifications use this object and its queue until the link is really
    // down: wait for it before freeing them.
    if (client_->isConnected()) client_->disconnect();
    for (int i = 0; linkUp_ && i < 200; i++) delay(5);
    client_->setClientCallbacks(nullptr, false);
    NimBLEDevice::deleteClient(client_);
  }
  vQueueDelete(rxQueue_);
}

void LeproBulb::Callbacks::onDisconnect(NimBLEClient*, int reason) {
  bulb->dropReason_ = reason;
  bulb->linkUp_ = false;
  bulb->dropped_ = true;
}

bool LeproBulb::connect(const NimBLEAddress& addr, bool bond,
                        uint32_t timeoutMs) {
  if (link_ != Link::Offline) return true;
  if (!client_) {
    client_ = NimBLEDevice::createClient();
    if (!client_) {
      LOGF("[%s] no Bluetooth connection slot left\n", mac_);
      return false;
    }
    client_->setClientCallbacks(&callbacks_, false);
  }
  client_->setConnectTimeout(timeoutMs);
  dropped_ = false;
  linkUp_ = true;  // before connecting: the link may drop at once
  if (!client_->connect(addr)) {
    linkUp_ = client_->isConnected();
    LOGF("[%s] connection failed\n", mac_);
    return false;
  }
  mtu_ = client_->getMTU();

  NimBLERemoteService* svc = client_->getService(SVC_UUID);
  NimBLERemoteCharacteristic* chNotify =
      svc ? svc->getCharacteristic(NOTIFY_UUID) : nullptr;
  chWrite_ = svc ? svc->getCharacteristic(WRITE_UUID) : nullptr;
  if (!chWrite_ || !chNotify ||
      !chNotify->subscribe(true, [this](NimBLERemoteCharacteristic*,
                                        uint8_t* data, size_t len, bool) {
        Chunk c;
        c.len = len > sizeof c.data ? sizeof c.data : len;
        memcpy(c.data, data, c.len);
        xQueueSend(rxQueue_, &c, 0);
      })) {
    LOGF("[%s] not a compatible Lepro bulb\n", mac_);
    client_->disconnect();
    chWrite_ = nullptr;
    return false;
  }

  // New session: new random value, new key.
  uint32_t r = esp_random();
  lepro::sessionKey(macBytes_, r, keySession_);
  seq_ = 1;
  bond_ = bond;
  bonding_ = false;
  rxLen_ = 0;
  xQueueReset(rxQueue_);

  time_t now = time(nullptr);
  uint32_t epoch = now > 1700000000 ? (uint32_t)now
                                    : FALLBACK_EPOCH + millis() / 1000;
  uint8_t plain[16], enc[32];
  lepro::handshakePlain(mtu_, r, epoch, plain);
  size_t n = lepro::encrypt(keyStatic_, lepro::IV_HANDSHAKE, plain, 16, enc);
  link_ = Link::Handshake;
  handshakeAt_ = millis();
  LOGF("[%s] connected (MTU %u), handshake...\n", mac_, mtu_);
  if (!sendFrame(lepro::CMD_SEARCH, enc, n)) {
    disconnect();
    return false;
  }
  return true;
}

void LeproBulb::disconnect() {
  if (client_ && client_->isConnected()) client_->disconnect();
  dropLink(nullptr);
}

void LeproBulb::dropLink(const char* why) {
  if (link_ != Link::Offline && why) LOGF("[%s] %s\n", mac_, why);
  link_ = Link::Offline;
  chWrite_ = nullptr;
}

void LeproBulb::poll() {
  if (dropped_) {
    dropped_ = false;
    char why[40];
    snprintf(why, sizeof why, "disconnected (reason %d)", dropReason_);
    dropLink(why);
  }

  Chunk c;
  while (xQueueReceive(rxQueue_, &c, 0) == pdTRUE) {
    if (rxLen_ + c.len > sizeof rxBuf_) rxLen_ = 0;
    memcpy(rxBuf_ + rxLen_, c.data, c.len);
    rxLen_ += c.len;
  }
  while (rxLen_) {
    lepro::Frame f;
    int used = lepro::parseFrame(rxBuf_, rxLen_, f);
    if (used == 0) break;  // incomplete frame: the rest is coming
    if (used < 0)
      used = 1;  // stray byte: resynchronise
    else
      handleFrame(f);
    memmove(rxBuf_, rxBuf_ + used, rxLen_ - used);
    rxLen_ -= used;
  }

  if (link_ == Link::Handshake &&
      millis() - handshakeAt_ > HANDSHAKE_TIMEOUT_MS) {
    if (bond_) {  // not usable until it is set up: start again
      LOGF("[%s] no reply while setting up the bulb\n", mac_);
      disconnect();
      return;
    }
    // Never seen in practice, but give the commands a chance anyway.
    LOGF("[%s] no handshake reply, carrying on anyway\n", mac_);
    link_ = Link::Ready;
    queryState();
  }
}

bool LeproBulb::sendFrame(uint16_t cmd, const uint8_t* payload, size_t len) {
  if (!chWrite_ || !client_ || !client_->isConnected()) return false;
  uint8_t frame[lepro::HEADER_LEN + 512];
  if (len > 512) return false;
  size_t n = lepro::buildFrame(seq_++, cmd, payload, len, frame);
  if (verbose && log) {
    log->printf("[%s] -> 0x%04x seq=%u : ", mac_, cmd, seq_ - 1);
    logHex(log, frame, n);
    log->println();
  }
  return chWrite_->writeValue(frame, n, true);
}

bool LeproBulb::sendEncrypted(uint16_t cmd, const uint8_t* plain, size_t len) {
  uint8_t enc[512 + 16];
  if (len > 512) return false;
  size_t n = lepro::encrypt(keySession_, lepro::IV_DATA, plain, len, enc);
  return sendFrame(cmd, enc, n);
}

bool LeproBulb::sendJson(const char* json) {
  if (link_ == Link::Offline) return false;
  if (log && verbose) log->printf("[%s] command %s\n", mac_, json);
  // The bulb firmware expects the trailing \0.
  return sendEncrypted(lepro::CMD_DP_SET, (const uint8_t*)json,
                       strlen(json) + 1);
}

bool LeproBulb::queryState() {
  static const char q[] = "[\"d1\",\"d2\",\"d3\",\"d4\",\"d5\"]";
  if (link_ == Link::Offline) return false;
  return sendEncrypted(lepro::CMD_DP_QUERY, (const uint8_t*)q, sizeof q);
}

bool LeproBulb::unbond(uint32_t timeoutMs) {
  if (!ready()) return false;
  unbonded_ = false;
  if (!sendEncrypted(lepro::CMD_UNBOND, BOND_PAYLOAD, sizeof BOND_PAYLOAD))
    return false;
  uint32_t start = millis();
  while (!unbonded_ && ready() && millis() - start < timeoutMs) {
    delay(10);
    poll();
  }
  return unbonded_;
}

bool LeproBulb::setPower(bool on) {
  if (!sendJson(on ? "{\"d1\":1}" : "{\"d1\":0}")) return false;
  state_.on = on;
  return true;
}

bool LeproBulb::setWhite(int bright, int temp) {
  bright = constrain(bright, 10, 1000);
  temp = constrain(temp, 0, 1000);
  char json[64];
  snprintf(json, sizeof json, "{\"d1\":1,\"d2\":0,\"d3\":%d,\"d4\":%d}",
           bright, temp);
  if (!sendJson(json)) return false;
  state_.on = true;
  state_.colour = false;
  state_.bright = bright;
  state_.temp = temp;
  state_.known = true;
  return true;
}

bool LeproBulb::setColour(int hue, int sat, int val) {
  hue = constrain(hue, 0, 360);
  sat = constrain(sat, 0, 1000);
  val = constrain(val, 10, 1000);
  char json[64];
  snprintf(json, sizeof json, "{\"d1\":1,\"d2\":1,\"d5\":\"%04X%04X%04X\"}",
           hue, sat, val);
  if (!sendJson(json)) return false;
  state_.on = true;
  state_.colour = true;
  state_.hue = hue;
  state_.sat = sat;
  state_.val = val;
  state_.known = true;
  return true;
}

// Reads "dN":123 or "dN":true in a flat JSON object. false if the key is
// missing.
static bool jsonInt(const char* js, const char* key, int& out) {
  char pat[12];
  snprintf(pat, sizeof pat, "\"%s\":", key);
  const char* p = strstr(js, pat);
  if (!p) return false;
  p += strlen(pat);
  while (*p == ' ') p++;
  if (!strncmp(p, "true", 4)) out = 1;
  else if (!strncmp(p, "false", 5)) out = 0;
  else if (isdigit(*p) || *p == '-') out = atoi(p);
  else return false;
  return true;
}

void LeproBulb::applyReport(const char* js) {
  int v;
  if (jsonInt(js, "d1", v)) state_.on = v != 0;
  if (jsonInt(js, "d2", v)) state_.colour = v == 1;
  if (jsonInt(js, "d3", v)) state_.bright = v;
  if (jsonInt(js, "d4", v)) state_.temp = v;
  const char* p = strstr(js, "\"d5\":\"");
  if (p && strlen(p + 6) >= 12) {
    char part[5] = {0};
    memcpy(part, p + 6, 4);
    state_.hue = strtol(part, nullptr, 16);
    memcpy(part, p + 10, 4);
    state_.sat = strtol(part, nullptr, 16);
    memcpy(part, p + 14, 4);
    state_.val = strtol(part, nullptr, 16);
  }
  state_.known = true;
}

void LeproBulb::handleFrame(const lepro::Frame& f) {
  uint8_t plain[1024 + 1];
  int m = lepro::decrypt(keySession_, lepro::IV_DATA, f.payload, f.len, plain);
  if (verbose && log) {
    log->printf("[%s] <- 0x%04x seq=%u%s : ", mac_, f.cmd, f.seq,
                f.crcOk ? "" : " BAD CRC");
    if (m >= 0) logHex(log, plain, m);
    else logHex(log, f.payload, f.len);
    log->println(m >= 0 ? "" : " (not decrypted)");
  }
  if (m < 0) return;
  plain[m] = 0;
  uint32_t status = m >= 4 ? lepro::getU32BE(plain) : 0xFFFFFFFF;

  switch (f.cmd) {
    case lepro::CMD_DEVINFO:
      if (link_ == Link::Handshake && !bonding_) {
        if (bond_) {
          LOGF("[%s] new bulb: setting it up\n", mac_);
          bonding_ = true;
          handshakeAt_ = millis();
          bondSent_ |= sendEncrypted(lepro::CMD_BOND, BOND_PAYLOAD,
                                     sizeof BOND_PAYLOAD);
          break;
        }
        link_ = Link::Ready;
        LOGF("[%s] ready\n", mac_);
        queryState();
      }
      break;
    case lepro::CMD_BOND_REPLY:
      if (link_ != Link::Handshake || !bonding_) break;
      if (status != 0 && status != lepro::STATUS_ALREADY_BONDED) {
        LOGF("[%s] setup refused (status %lu)\n", mac_, (unsigned long)status);
        disconnect();
        break;
      }
      link_ = Link::Ready;
      LOGF("[%s] set up, ready\n", mac_);
      queryState();
      break;
    case lepro::CMD_UNBOND_REPLY:
      unbonded_ = status == 0;
      LOGF("[%s] reset %s\n", mac_, unbonded_ ? "done" : "refused");
      break;
    case lepro::CMD_ACK:
      if (status != 0) LOGF("[%s] command rejected (status %lu)\n", mac_,
                            (unsigned long)status);
      break;
    case lepro::CMD_DP_REPORT:
      if (verbose && log) log->printf("[%s] state %s\n", mac_, (char*)plain);
      applyReport((const char*)plain);
      break;
    default:
      break;  // 0x2000 (internal log) and others: ignored
  }
}
