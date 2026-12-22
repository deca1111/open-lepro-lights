# Home Assistant integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Lepro BLE bulbs become Home Assistant lights, discovered over Home
Assistant's Bluetooth and installed through HACS, with the protocol in a
PyPI library `lepro-ble`.

**Architecture:**
- `python/` holds the `lepro-ble` library: a pure protocol module (frames,
  CRC, AES, JSON data points) and an async `LeproDevice` client built on
  `bleak` and `bleak-retry-connector`. It connects on demand and disconnects
  when idle.
- `custom_components/lepro_ble/` is a thin Home Assistant integration in the
  style of core's `led_ble`: config flow, coordinator, `light` entity and
  diagnostics.
- One version number for the whole repository (firmware, library and
  integration); a `vX.Y.Z` tag releases all three.

**Tech Stack:**
- Python ≥ 3.13 (Home Assistant's floor).
- `bleak`, `bleak-retry-connector`, `cryptography`.
- Home Assistant `bluetooth` APIs.
- `pytest`, `pytest-asyncio`, `pytest-homeassistant-custom-component`.
- GitHub Actions: hassfest, HACS action, PyPI trusted publishing.

**Spec:** `docs/design/home-assistant-integration.md`. Protocol:
`docs/PROTOCOL.md`. C++ reference implementation:
`firmware/lib/LeproBLE/src/`.

## Global Constraints

- Library name `lepro-ble`, import `lepro_ble`.
- Integration domain `lepro_ble`.
- Display name "Open Lepro Lights".
- `codeowners: ["@deca1111"]`.
- Next version for everything: **0.3.0**. Bump it in `firmware/src/App.h`
  (`APP_VERSION`), `python/pyproject.toml`, and
  `custom_components/lepro_ble/manifest.json` (`version`, and
  `requirements: ["lepro-ble==0.3.0"]`).
- Never send `0x1002` (bond) or `0x1004` (unbind), never touch Wi-Fi or OTA.
  *Superseded on 2026-12-22 for `0x1002`: see the anti-goals of the design.*
- Colour temperature is 2700–6500 K, mapped linearly to `d4` 0–1000
  (0 = warm).
- Brightness for `d3` and the `V` of `d5` is 10–1000.
- Idle disconnect: 15 s (spec says 10–20 s).
- Poll interval: 5 min.
- Connection failures are transient. Availability comes only from
  advertisements.
- All code, comments, logs and commit messages in English; UI strings in
  English and French.
- No attribution lines in commits.
- Never read or commit `firmware/src/wifi_secrets.h`.
- No Lepro code: implement from `docs/PROTOCOL.md` and the repository's own
  C++.

## Review Focus

1. **The bulb is busy** (Lepro app or ESP32 bridge connected) when the user
   moves a slider. Expected: the service call fails with a readable error,
   and the entity stays available with its last state. Pinned in Task 5.
2. **Slider bursts:** 10 commands in under a second. Expected: one
   connection and one handshake, commands serialised in order. Pinned in
   Task 2.
3. **Notification fragments:** a frame split over 2 packets, 2 frames in 1
   packet, stray bytes before a frame. Expected: every frame is recovered.
   Pinned in Task 1.
4. **"Turn on" with brightness only, while the bulb is in colour mode or
   off.** Expected: it stays in colour mode, the `V` changes, and the bulb
   powers on. Pinned in Task 5.
5. **A neighbour's or an already-added bulb** shows up in discovery.
   Expected: an already configured address aborts, and the user step lists
   only unconfigured bulbs. Pinned in Task 6.

---

### Task 1: Library scaffold and protocol module

**Files:**
- Create: `python/pyproject.toml`, `python/README.md`,
  `python/src/lepro_ble/__init__.py`, `python/src/lepro_ble/protocol.py`,
  `python/src/lepro_ble/models.py`.
- Test: `python/tests/test_protocol.py`.

**Interfaces:**
- Produces, in `protocol.py`:
  - Constants: `SERVICE_UUID`, `WRITE_UUID`, `NOTIFY_UUID`,
    `CMD_SEARCH = 0x1000`, `CMD_DEVINFO = 0x1001`, `CMD_DEVINFO_ALT = 0x1005`,
    `CMD_DP_SET = 0x1100`, `CMD_ACK = 0x1101`, `CMD_DP_QUERY = 0x1102`,
    `CMD_DP_REPORT = 0x1103`, `CMD_LOG = 0x2000`, `IV_HANDSHAKE`, `IV_DATA`.
  - `crc16_arc(data: bytes) -> int`.
  - `static_key(mac: bytes) -> bytes`.
  - `session_key(mac: bytes, r: int) -> bytes`.
  - `encrypt(key: bytes, iv: bytes, data: bytes) -> bytes`.
  - `decrypt(key: bytes, iv: bytes, data: bytes) -> bytes`, which raises
    `ValueError` on bad padding.
  - `build_frame(seq: int, cmd: int, payload: bytes, flags: int = 0x50) -> bytes`.
  - `@dataclass(frozen=True) Frame(seq: int, cmd: int, payload: bytes, crc_ok: bool)`.
  - `class FrameParser` with `feed(data: bytes) -> list[Frame]`.
  - `handshake_plain(mtu: int, r: int, epoch: int) -> bytes`.
  - `power_json(on: bool) -> bytes`.
  - `white_json(bright: int, temp: int) -> bytes`.
  - `colour_json(hue: int, sat: int, val: int) -> bytes`.
  - `QUERY_PAYLOAD: bytes`.
  - `parse_mac(text: str) -> bytes`.
  - `firmware_version(devinfo: bytes) -> str`.
- Produces, in `models.py`: `@dataclass LeproState(on: bool = False,
  colour: bool = False, bright: int = 1000, temp: int = 500, hue: int = 0,
  sat: int = 1000, val: int = 1000)` and
  `parse_report(payload: bytes, base: LeproState) -> LeproState`.

- [ ] **Step 1: Write the failing tests.** Use the values from `PROTOCOL.md`:
  - `test_vector`: `build_frame(0x30, 0x1100, encrypt(session_key(parse_mac("fc:e8:c0:11:6d:16"), 0x6B8B4567), IV_DATA, b'{"d1":0}\x00')).hex() == "2bdb5a50003011000010" "17c9c37ce60b78bf3176c95018f8b299"`.
  - `test_roundtrip`: `decrypt(k, IV_DATA, encrypt(k, IV_DATA, b"x"*17)) == b"x"*17`.
  - `test_bad_padding_raises`.
  - `test_parser_split`: one frame fed in 2 chunks gives 1 frame.
  - `test_parser_two_in_one`: 2 frames in 1 chunk give 2 frames.
  - `test_parser_resync`: `b"\x00\x01\x02" + frame` gives 1 frame with
    `crc_ok`.
  - `test_parser_oversize`: a header with length > 1024 is skipped and
    parsing goes on.
  - `test_json_builders`: the builders give exactly these bytes:
    - `b'{"d1":1}\x00'`;
    - `b'{"d1":1,"d2":0,"d3":300,"d4":0}\x00'`;
    - `b'{"d1":1,"d2":1,"d5":"00E103E80320"}\x00'` for `colour_json(225, 1000, 800)`.
  - `test_json_builders_clamp`: brightness 0 → 10, temp 2000 → 1000,
    hue 400 → 360.
  - `test_query_payload == b'["d1","d2","d3","d4","d5"]\x00'`.
  - `test_parse_report`: `{"d1":true,"d2":1,"d5":"00780064012C"}` →
    `on=True, colour=True, hue=120, sat=100, val=300`. Keys missing from the
    report keep the base values.
  - `test_firmware_version`: 80 bytes ending in `02 00 17` → `"2.0.23"`.
- [ ] **Step 2: Run them and check that they fail.** Run `cd python && pip
  install -e .[test] && pytest -q`. Expected: import errors.
- [ ] **Step 3: Implement `protocol.py` and `models.py`.**
  - Mirror `firmware/lib/LeproBLE/src/LeproProtocol.cpp`.
  - AES-128-CBC comes from `cryptography.hazmat.primitives.ciphers`. Pad
    with PKCS#7 by hand or with `cryptography.hazmat.primitives.padding`.
  - `FrameParser` follows C++ `parseFrame`: wait under 10 bytes, drop one
    byte if byte 2 is not `0x5A` or the length is > 1024.
  - `parse_report` strips the trailing NUL, then reads JSON with `json.loads`.
- [ ] **Step 4: Run `pytest -q`.** Expected: all pass.
- [ ] **Step 5: Commit** `python/` with "Add the lepro-ble protocol module".

`pyproject.toml`:
- hatchling build;
- `requires-python = ">=3.13"`;
- dependencies `bleak>=0.22`, `bleak-retry-connector>=3.5`, `cryptography>=42`;
- test extra `pytest`, `pytest-asyncio`;
- version `0.3.0`;
- MIT licence;
- project URLs pointing to the GitHub repository.

### Task 2: Async device client

**Files:**
- Create: `python/src/lepro_ble/device.py`, `python/src/lepro_ble/exceptions.py`.
- Modify: `python/src/lepro_ble/__init__.py` (exports).
- Test: `python/tests/test_device.py`, using a fake `BleakClient` that
  answers like the bulb. The fake encrypts its replies with the session key
  derived from the `R` it receives in the handshake.

**Interfaces:**
- Consumes: Task 1.
- Produces:
  - `class LeproError(Exception)`, `class LeproConnectionError(LeproError)`,
    `class LeproCommandError(LeproError)` (ACK status ≠ 0).
  - `BLEAK_EXCEPTIONS: tuple[type[Exception], ...]`.
  - `class LeproDevice`, with:
    - `__init__(self, ble_device: BLEDevice, *, idle_disconnect: float = 15.0)`;
    - `set_ble_device(self, ble_device: BLEDevice) -> None`;
    - properties `address: str`, `state: LeproState`,
      `firmware_version: str | None`;
    - `async turn_on(self) -> None`, `async turn_off(self) -> None`;
    - `async set_white(self, bright: int, temp: int) -> None`;
    - `async set_colour(self, hue: int, sat: int, val: int) -> None`;
    - `async update(self) -> LeproState`, which queries and waits up to 5 s
      for `0x1103`;
    - `async identify(self) -> None`: 3 off/on cycles 0.4 s apart, then
      restores `state.on`;
    - `register_callback(self, cb: Callable[[LeproState], None]) -> Callable[[], None]`;
    - `async stop(self) -> None`.
  - In `_client`, `establish_connection` is patched to return the fake, so
    tests can swap it.

- [ ] **Step 1: Write the failing tests:**
  - `test_command_connects_handshakes_and_acks`: the fake records
    `0x1000`, then `0x1100` with plaintext `b'{"d1":1}\x00'`; `state.on is True`.
  - `test_burst_uses_one_connection` (Review Focus 2): 10 concurrent
    `set_white` calls give `establish_connection` called once and 1
    handshake. The fake receives the 10 `0x1100` frames in call order, with
    rising seq numbers.
  - `test_idle_disconnect`: with `idle_disconnect=0.05`, the fake is
    disconnected after 0.2 s, and the next command reconnects with a new `R`.
  - `test_nack_raises`: an ACK with status 3 raises `LeproCommandError`.
  - `test_connect_failure_raises_connection_error`: the patched
    `establish_connection` raises `BleakError` → `LeproConnectionError`.
  - `test_update_reads_report_and_fires_callbacks`.
  - `test_firmware_version_after_handshake == "2.0.23"`.
  - `test_handshake_without_reply_proceeds_after_3s`: the reference firmware
    does the same.
  - `test_never_sends_bond`: across all tests, the fake asserts that no
    `0x1002` or `0x1004` is ever written.
- [ ] **Step 2: Run them and check that they fail.**
- [ ] **Step 3: Implement `LeproDevice`.**
  - One `asyncio.Lock` serialises connect and send.
  - Connect: `establish_connection(BleakClientWithServiceCache, ble_device, name, disconnected_callback=…)`,
    then `start_notify(NOTIFY_UUID)` feeding a `FrameParser`.
  - A fresh `secrets.randbits(32)` gives `R`, and the epoch is
    `int(time.time())`.
  - The handshake is sent with `write_gatt_char(WRITE_UUID, frame, response=True)`.
    Wait for `0x1001`/`0x1005` (3 s, then proceed).
  - Each set waits for its `0x1101` (5 s timeout → `LeproConnectionError`).
  - The idle timer is re-armed after every operation, using `loop.call_later`.
  - MTU comes from `client.mtu_size`.
- [ ] **Step 4: Run `pytest -q`.** Expected: all pass.
- [ ] **Step 5: Commit** with "Add the async LeproDevice client".

### Task 3: Command line tool and hardware check (with the author)

**Files:**
- Create: `python/src/lepro_ble/__main__.py`.
- Modify: `docs/PROTOCOL.md` (an "Advertisement" section),
  `docs/design/home-assistant-integration.md` (record the findings).

**Interfaces:**
- Consumes: Task 2.
- Produces: the discovery matcher for Task 4, either `local_name: "LP"`
  alone or with `service_uuid`.

- [ ] **Step 1: Implement the commands.** They take `--address` and an
  optional `--debug`:
  - `python -m lepro_ble scan [--seconds 10]` prints address, name, RSSI,
    service UUIDs and manufacturer data of devices named `LP`;
  - `on`, `off`, `white BRIGHT TEMP`, `colour HUE SAT VAL`, `query`,
    `identify`.
- [ ] **Step 2: The author prepares the bulb.** Ask the author to close the
  Lepro app and unplug the ESP32 bridge.
- [ ] **Step 3: Scan.** Run `python -m lepro_ble scan` on the author's
  Windows PC. Expected: the B1 `FC:E8:C0:11:6D:16` is listed. Record
  whether `1e2aa501-…` is among its advertised service UUIDs.
- [ ] **Step 4: Drive the bulb.** Run `on`, `white 1000 0`, `white 1000 1000`,
  `colour 120 1000 1000`, `query`, `identify`, `off`. Expected: each prints
  OK, and the author confirms what they see. In particular `white 1000 0` is
  warm and `white 1000 1000` is cool; if not, invert the Kelvin mapping in
  Task 5.
- [ ] **Step 5: Write down the findings and commit.** Put them in
  `PROTOCOL.md` and the design doc, then commit with "Add the lepro-ble CLI;
  document the advertisement".

### Task 4: Integration skeleton, coordinator and availability

**Files:**
- Create: `hacs.json`, and in `custom_components/lepro_ble/`:
  `manifest.json`, `const.py`, `__init__.py`, `coordinator.py`.
- Create: `tests/conftest.py`, `tests/lepro_ble/__init__.py`,
  `tests/lepro_ble/test_init.py`, `requirements_test.txt`.

**Interfaces:**
- Consumes: Task 2 (`LeproDevice`, `BLEAK_EXCEPTIONS`, `LeproError`) and
  Task 3 (the matcher).
- Produces:
  - In `const.py`: `DOMAIN = "lepro_ble"`,
    `UPDATE_INTERVAL = timedelta(minutes=5)`, `MIN_KELVIN = 2700`,
    `MAX_KELVIN = 6500`.
  - `type LeproConfigEntry = ConfigEntry[LeproData]`.
  - `@dataclass LeproData(device: LeproDevice, coordinator: LeproCoordinator)`.
  - `class LeproCoordinator(DataUpdateCoordinator[LeproState])`, with a
    `.available: bool` property driven by advertisements and
    `async_set_available(self, available: bool) -> None`.

- [ ] **Step 1: Write the failing tests**, with
  `pytest-homeassistant-custom-component` and the Bluetooth test helpers
  `inject_bluetooth_service_info`:
  - `test_setup_and_unload`.
  - `test_not_ready_when_not_advertising`: `ConfigEntryNotReady`.
  - `test_poll_failure_keeps_last_state_and_available`: the device's
    `update` raises `LeproConnectionError`. The coordinator data is
    unchanged, `available` stays `True`, and nothing is raised as
    `UpdateFailed`.
  - `test_unavailable_when_advertisements_stop`: through
    `bluetooth.async_track_unavailable`, then available again on a new
    advertisement.
- [ ] **Step 2: Run `pytest tests -q`** and check that the tests fail.
- [ ] **Step 3: Implement.** Write `manifest.json` with:
  - the matcher from Task 3;
  - `"dependencies": ["bluetooth_adapters"]`, `"config_flow": true`,
    `"iot_class": "local_polling"`, `"integration_type": "device"`,
    `"version": "0.3.0"`, `"requirements": ["lepro-ble==0.3.0"]`;
  - `documentation` and `issue_tracker` pointing to the GitHub repository.

  `hacs.json` is `{"name": "Open Lepro Lights", "render_readme": true}`.

  Setup follows core `led_ble/__init__.py`:
  - get the device with `async_ble_device_from_address`;
  - `async_register_callback` calls `set_ble_device` and sets available;
  - `async_track_unavailable` clears available;
  - run the first refresh;
  - stop the device on unload and on `EVENT_HOMEASSISTANT_STOP`.

  `_async_update_data` catches `LeproError` and `BLEAK_EXCEPTIONS`, logs at
  debug level, and returns the previous data.
- [ ] **Step 4: Run `pytest tests -q`.** Expected: all pass.
- [ ] **Step 5: Commit** with "Add the lepro_ble integration skeleton".

### Task 5: Light entity

**Files:**
- Create: `custom_components/lepro_ble/light.py`.
- Test: `tests/lepro_ble/test_light.py`.

**Interfaces:**
- Consumes: Task 4.
- Produces:
  - `class LeproLight(CoordinatorEntity[LeproCoordinator], LightEntity)`,
    with `unique_id` = address and `DeviceInfo` including
    `sw_version = firmware_version`.
  - Pure helpers:
    - `ha_to_dev_brightness(b: int) -> int` (1–255 → 10–1000);
    - `dev_to_ha_brightness(v: int) -> int`;
    - `kelvin_to_dev(k: int) -> int` (2700–6500 → 0–1000);
    - `dev_to_kelvin(t: int) -> int`.

- [ ] **Step 1: Write the failing tests:**
  - `test_mapping_bounds`: 1 → 10, 255 → 1000, 2700 → 0, 6500 → 1000. The
    round trips stay within ±1.
  - `test_turn_on_kelvin`: `light.turn_on` with `color_temp_kelvin=4600`
    calls `set_white(current_bright, 500)`.
  - `test_turn_on_hs`: `hs_color=(225, 100)` with `brightness=255` calls
    `set_colour(225, 1000, 1000)`.
  - `test_brightness_only_in_colour_mode` (Review Focus 4): state colour and
    off, `brightness=128` → `set_colour(h, s, 505)` (10 + 127 × 990 / 254,
    rounded) and the light is on.
  - `test_turn_off`.
  - `test_busy_bulb` (Review Focus 1): `set_white` raises
    `LeproConnectionError` → `HomeAssistantError`. The entity stays
    available with its previous state.
  - `test_color_modes == {ColorMode.COLOR_TEMP, ColorMode.HS}`, and
    `min_color_temp_kelvin` / `max_color_temp_kelvin` are 2700 / 6500.
- [ ] **Step 2: Run them and check that they fail.**
- [ ] **Step 3: Implement.**
  - `available` is `coordinator.available`.
  - State comes from `coordinator.data`, plus optimistic updates through
    the device callback.
- [ ] **Step 4: Run them.** Expected: all pass.
- [ ] **Step 5: Commit** with "Add the lepro_ble light entity".

### Task 6: Config flow with identify, in English and French

**Files:**
- Create: `custom_components/lepro_ble/config_flow.py`, `strings.json`,
  `translations/en.json`, `translations/fr.json`.
- Test: `tests/lepro_ble/test_config_flow.py`.

**Interfaces:**
- Consumes: Tasks 2 and 4.
- Produces the steps:
  - `bluetooth` (discovery) → `bluetooth_confirm`, a menu with the options
    `identify` and `add`;
  - `user`, which lists unconfigured bulbs seen with
    `async_discovered_service_info`, then the same menu.
  - The entry title is the device name plus the last 5 characters of the
    address, e.g. "Lepro 6D:16".

- [ ] **Step 1: Write the failing tests:**
  - `test_discovery_add`.
  - `test_discovery_identify_then_add`: `identify()` is awaited once, then
    the menu shows again.
  - `test_identify_failure_shows_error`: `LeproConnectionError` →
    `errors["base"] == "cannot_connect"`, still on the menu.
  - `test_already_configured_aborts` (Review Focus 5).
  - `test_user_lists_only_unconfigured` (Review Focus 5).
  - `test_user_no_devices_aborts` with `no_devices_found`.
- [ ] **Step 2: Run them and check that they fail.**
- [ ] **Step 3: Implement**, following core `led_ble/config_flow.py`.
  - The French strings use "ampoule", "Faire clignoter" and "Ajouter".
  - The English strings use "bulb", "Blink" and "Add".
- [ ] **Step 4: Run them.** Expected: all pass.
- [ ] **Step 5: Commit** with "Add the lepro_ble config flow".

### Task 7: Diagnostics

**Files:**
- Create: `custom_components/lepro_ble/diagnostics.py`.
- Test: `tests/lepro_ble/test_diagnostics.py`.

- [ ] **Step 1: Write the failing test.** `test_diagnostics` returns the
  address, `firmware_version`, the `LeproState` as a dict, `available` and
  the last advertisement (name, RSSI, service UUIDs). Nothing is redacted:
  the address is already public over the air.
- [ ] **Step 2: Implement `async_get_config_entry_diagnostics`.** Run the
  test. Expected: PASS.
- [ ] **Step 3: Commit** with "Add diagnostics".

### Task 8: CI and release (PyPI publishing needs the author)

**Files:**
- Create: `.github/workflows/python.yml` and `.github/scripts/check_versions.py`.
- Modify: `.github/workflows/firmware.yml`.
  - Add `python/**`, `custom_components/**` and `hacs.json` to the tag and
    PR triggers only where needed.
  - Add a `pypi` job: `needs: release`, `if: startsWith(github.ref, 'refs/tags/v')`,
    `environment: pypi`, `permissions: id-token: write`.
  - It builds with `python -m build python` and publishes with
    `pypa/gh-action-pypi-publish`.
- Modify: `firmware/src/App.h` (`APP_VERSION "0.3.0"`).

- [ ] **Step 1: Write `check_versions.py`.** It fails unless `APP_VERSION`,
  `python/pyproject.toml` `version`, `manifest.json` `version` and the
  `lepro-ble==` pin are equal, and equal to the tag when it runs on a tag.
  Run it locally. Expected: exit 0.
- [ ] **Step 2: Write `python.yml`.** On push and PR it runs:
  - library tests;
  - integration tests;
  - `check_versions.py`;
  - `home-assistant/actions/hassfest@master`;
  - `hacs/action@main` with `category: integration`.
- [ ] **Step 3: Push a branch.** Expected: all jobs green. The firmware job
  and the installer page behave as before.
- [ ] **Step 4: The author sets up PyPI.** Ask the author to:
  - create a PyPI account;
  - add a pending trusted publisher (project `lepro-ble`, owner `deca1111`,
    repository `open-lepro-lights`, workflow `firmware.yml`, environment
    `pypi`);
  - create the `pypi` environment in the GitHub repository settings.

  Do not tag until they confirm.
- [ ] **Step 5: Commit** with "CI: test the library and integration, publish
  lepro-ble on release".

### Task 9: Documentation

**Files:**
- Modify: `README.md`, `README.fr.md`, `python/README.md`.

- [ ] **Step 1: Add a "Home Assistant" section** after "Features" in both
  READMEs:
  - HACS install as a custom repository: HACS → ⋮ → Custom repositories →
    the GitHub URL, type Integration;
  - discovery and the Blink button;
  - local adapter or ESPHome Bluetooth proxy;
  - tested on B1 2.0.23, other models: please report with diagnostics;
  - do not use the ESP32 bridge and Home Assistant on the same bulb;
  - closing the Lepro app helps.

  Update "Roadmap" (Home Assistant done) and "How it works" (layout).
- [ ] **Step 2: Write `python/README.md`.** It covers install, a 10-line
  async example, the CLI and a link to `PROTOCOL.md`.
- [ ] **Step 3: Commit** with "Docs: Home Assistant integration".

### Task 10: End-to-end test on the author's PC

No new files. This is a checklist run with the author before tagging
`v0.3.0`.

- [ ] **Step 1: Start Home Assistant.** Run Home Assistant in Docker (WSL2)
  on the PC.
- [ ] **Step 2: Set up the Bluetooth proxy.** Flash the author's ESP32-C3
  with ESPHome `bluetooth_proxy: active: true`, through the ESPHome web
  installer. First check in the ESPHome docs that the C3 supports active
  connections. Adopt it in Home Assistant.
- [ ] **Step 3: Install the integration.** Copy `custom_components/lepro_ble`
  into the Home Assistant config. Install `lepro-ble` from the local `python/`
  (a wheel) until PyPI exists.
- [ ] **Step 4: Check the full flow.** Expected, with the author watching
  the bulb:
  - the bulb is discovered;
  - Blink works;
  - on/off, brightness, 2700 K and 6500 K, and colour all work;
  - a change made from the Lepro app shows up within 5 min;
  - unplugging the bulb shows unavailable, plugging it back recovers.
- [ ] **Step 5: Restore the bridge.** Reflash the bridge firmware on the C3
  (browser installer). Report the results to the author. On their go, push
  tag `v0.3.0`.
- [ ] **Step 6: Prepare the HACS default-list request.** Once `v0.3.0` is
  out and installs from HACS as a custom repository, prepare the pull
  request to `hacs/default` that adds the repository. Check HACS's current
  inclusion requirements first, such as brand icons and releases. Open it
  only on the author's go.
