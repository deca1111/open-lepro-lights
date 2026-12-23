# Design: Home Assistant integration

Status: draft for approval, 2026-12-06.

## Intent

Lepro Bluetooth bulbs (tested: Lepro B1, firmware 2.0.23) only work with the
Lepro app, or with Alexa and Google through Lepro's cloud. Home Assistant
users today can only reach them through a cloud-based custom integration
(`Sanji78/lepro_led`). This project already documents the bulb's local BLE
protocol ([PROTOCOL.md](../PROTOCOL.md)) and drives it from an ESP32 bridge.

The goal is to let people **who already run Home Assistant** control their
Lepro bulbs **locally, with no cloud and no extra hardware**, using Home
Assistant's own Bluetooth (local adapter or ESPHome Bluetooth proxies). It
is primarily for other Lepro owners: the author does not run Home Assistant
yet. It is also the main way for the project to reach people (GitHub stars,
Home Assistant community).

## Goals

- A custom integration installable through **HACS** (custom repository
  first, then a request to join the HACS default list).
- Bulbs are **discovered automatically** by Home Assistant's Bluetooth and
  added from the UI (config flow), one config entry per bulb. No YAML.
- Each bulb is a Home Assistant `light` entity with:
  - on/off;
  - brightness;
  - colour temperature, 2700 K to 6500 K (Lepro's published range for the
    B1);
  - colour (hue/saturation).
- Works through the local Bluetooth adapter **and** ESPHome Bluetooth
  proxies, through Home Assistant's Bluetooth stack. No direct use of BlueZ
  or adapters.
- The protocol lives in a **separate Python library** published on PyPI, so
  the integration only glues it to Home Assistant. This keeps the path to
  Home Assistant core open later, because core requires it.

## Non-goals (v1)

- Scenes, effects, music mode and timers (the `d2` modes other than white
  and colour are not understood yet).
- Wi-Fi or cloud control, Lepro account, firmware updates.
- Talking to the ESP32 bridge of this repository (separate idea: MQTT
  discovery from the firmware).
- Submitting to Home Assistant core (later, once the integration has users).
- Groups: Home Assistant already groups lights.

## Anti-goals (failure even if it "works")

- **Never change the bulb's own setup.**
  - Unbond (`0x1004`) only a bulb that this integration set up, when the user
    deletes it, or one that the user takes over, after it has blinked and a
    warning was confirmed. *Added on 2026-12-22 at the author's request.*
  - Bond (`0x1002`) only a new or reset bulb, and only when the user adds it.
    *Revised on 2026-12-22: hardware tests showed that such a bulb does not
    work until it is bonded, and nobody should need the Lepro app for that.*
  - Never touch Wi-Fi or OTA.
  - A bulb already set up in the Lepro app must keep working with it.
- **Never hold BLE connections forever.** ESPHome proxies have only about
  3 active connection slots each. An integration that pins them starves
  every other Bluetooth device in the house.
- **Never control a bulb the user did not add.** In flats, neighbours' Lepro
  bulbs are visible too: discovery only *proposes*, the user confirms.
- **No Lepro code.** The protocol is re-implemented from `PROTOCOL.md`,
  exactly like the firmware.

## Constraints and known facts

- **The protocol:** see `docs/PROTOCOL.md`. It is verified on hardware by the
  C++ firmware (`firmware/lib/LeproBLE/`), which is the reference
  implementation, and the test vector in `PROTOCOL.md` must pass in Python
  too.
- **Advertising:** the bulb advertises the local name `LP`, the service UUID
  `0000a501-0000-1000-8000-00805f9b34fb` (not its GATT service) and whether it
  is set up. The discovery matcher uses the name and the UUID.
- **No push updates:** the bulb does not send state reports by itself. State
  can be read with `0x1102` (query) → `0x1103` (report). Changes made from
  the Lepro app or a wall switch are only seen by polling.
- **One connection at a time is assumed:** it is unknown whether a bulb
  accepts two central connections. While the ESP32 bridge (which keeps its
  connection open) holds a bulb, Home Assistant will likely fail to connect.
  Document: do not use the bridge and Home Assistant on the same bulb. For
  the Lepro app, see the connection strategy below.
- **The handshake needs a Unix time:** use Home Assistant's clock.
- **The warmth direction:** `d4` 0 = warm, 1000 = cool. The firmware uses
  it and the user saw nothing wrong, but it was never checked explicitly.
  Verify it during testing.
- **Encryption:** AES-128-CBC. Use the `cryptography` package, which
  Home Assistant already ships.
- **BLE client:** `bleak` and `bleak-retry-connector`, the standard for
  Home Assistant Bluetooth integrations. They also run on Windows, macOS and
  Linux outside Home Assistant.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A (chosen)** | Python integration talking BLE directly to the bulbs through Home Assistant's Bluetooth (local adapter or ESPHome proxies), protocol in a PyPI library | No extra hardware for Home Assistant users, the target audience. Same path as core's `led_ble`. Costs a Python re-implementation and careful connection handling. |
| B | The ESP32 bridge publishes its bulbs to Home Assistant through MQTT discovery | Reuses the working C++. Needs our ESP and an MQTT broker, so it does not serve users who already have Home Assistant and proxies. Kept as a later bonus. |
| C | ESPHome external component built from the C++ library | Robust and popular. Needs an ESP32 and ESPHome knowledge, and is not a HACS integration. Kept as a later bonus. |

The user picked A, through HACS first, because they have never contributed
to open source and HACS needs no review.

## Decisions

- **Names:**
  - Python library on PyPI: **`lepro-ble`** (import `lepro_ble`). The name
    was free on PyPI on 2026-12-06.
  - Integration domain: **`lepro_ble`**. This follows Home Assistant's
    naming for BLE brand integrations (`led_ble`, `govee_ble`,
    `xiaomi_ble`).
  - Display name: **"Open Lepro Lights"**.
- **Repository layout** (same repository, so stars stay in one place):

  ```
  custom_components/lepro_ble/   the integration (HACS needs it at the root)
  hacs.json
  python/                        the lepro-ble library (pyproject, tests)
  firmware/                      unchanged
  docs/PROTOCOL.md               shared
  ```

- **Release and versions: one version number for the whole repository.**
  The author already accepted this when the single-repository layout was
  chosen.
  - A `vX.Y.Z` tag keeps producing the GitHub Release with the firmware
    `.bin`, so the browser installer is unchanged, since every release has a
    `.bin`.
  - The same tag also publishes `lepro-ble` X.Y.Z to PyPI, through a GitHub
    Actions job using trusted publishing. The author creates the PyPI account
    and authorises the workflow (a manual step for the author).
  - HACS installs the integration from that same release.
  - The integration's `manifest.json` pins `lepro-ble==X.Y.Z`.
  - A release that only changes one part still bumps everything. That is
    accepted at this project's scale.
  - Add `hacs.json`, then the PyPI job, to the existing release workflow
    without changing how the firmware job and the installer page work today.
- **Which devices to offer:**
  - Any device matching the Lepro advertisement (name `LP`, plus the service
    UUID if the bulb advertises it).
  - All get the B1 feature set: colour temperature 2700–6500 K and colour.
  - The README says only the B1 (firmware 2.0.23) is tested, and that other
    models may work and should be reported.
  - Record the `0x1001` device information (at least the firmware
    version, see `PROTOCOL.md`) in the device registry and in diagnostics. Reports
    from other models then tell us what they are.
  - No model gating in v1: we do not know the other models yet, and
    gating would block exactly the reports we want.
- **Connection strategy:** share the bulb as well as possible.
  - Lepro says Bluetooth is used for "local control and setup", so the
    Lepro app may connect over BLE, especially when the bulb is off Wi-Fi.
    It is unknown whether the bulb accepts two connections.
  - Connect on demand.
  - Keep the connection open only while commands keep coming (sliders send
    bursts).
  - Disconnect after a **short** idle delay, about 10–20 s rather than the
    ~2 min of `led_ble`. This frees the bulb for the Lepro app and the
    proxy slot for other devices.
  - Each new connection redoes the handshake with a fresh random `R`.
  - A failed connection is **transient** (bulb busy with another
    controller, proxy slot full): retry with backoff, keep the last known
    state, and do not flip the entity to unavailable.
- **State updates:**
  - Optimistic update right after a command (the bulb ACKs each set).
  - Plus a periodic poll (connect, query, disconnect if idle) to catch
    changes from the app or a wall switch. Keep the poll infrequent
    (minutes, not seconds) to spare proxy slots.
  - Availability comes from **advertisements**, not from connection
    errors. A bulb that stopped advertising (off at the wall) is
    unavailable, through Home Assistant's Bluetooth unavailability tracking.
    A bulb that advertises but refuses a connection stays available, with
    its last known state.
- **Light mapping:**
  - Colour modes `COLOR_TEMP` and `HS`.
  - Brightness 1–255 maps linearly to `d3` (white) or the `V` of `d5`
    (colour), in the range 10–1000.
  - Kelvin 2700–6500 maps linearly to `d4` 0–1000.
  - Hue 0–360 maps directly; saturation 0–100 % maps to 0–1000.
- **Config flow:**
  - Bluetooth discovery step, plus a manual step listing nearby Lepro bulbs
    not yet configured.
  - Unique ID = BLE address.
  - The confirm step should let the user **blink** the bulb to know which
    one it is: off/on a few times, then restore the previous state.
- **Languages:** English and French strings.

## Testing

The author has no Home Assistant server. They agreed to test on their
Windows PC.

1. **Library alone:**
   - Unit tests with the test vector from `PROTOCOL.md`, using no hardware.
   - A small command-line script using `bleak` on the PC's own Bluetooth,
     against the real B1: connect, handshake, on/off, white, colour, query.
   - Close the Lepro app and unplug or stop the ESP32 bridge first.
2. **Integration:**
   - Home Assistant running on the PC (Docker/WSL2 or a VM). WSL2 and most
     VMs cannot see the PC's Bluetooth.
   - So the author's ESP32-C3 is reflashed with ESPHome as a Bluetooth proxy
     with active connections. The bridge firmware can be flashed back
     afterwards.
   - Check that the ESP32-C3 is supported as an active proxy and how many
     connection slots it offers.
3. **Before release:**
   - `hassfest` and HACS validation actions in CI.
   - Integration tests with mocked Bluetooth, in the style of core's
     `led_ble` tests.

## Left to the builder

- Exact idle-disconnect delay and poll interval.
- Library API shape: class names, async methods, how it exposes state.
- How to resolve the discovery matcher once the advertisement data is
  known.
- Error handling details, logging, diagnostics.
- README section and HACS install instructions. Update the roadmap.
