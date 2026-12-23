# Open Lepro Lights

**Control your Lepro smart bulbs locally: no app, no cloud, ready for your
smart home.**

[🇫🇷 Version française](https://github.com/deca1111/open-lepro-lights/blob/main/README.fr.md)

**[⚡ Install from your browser](https://deca1111.github.io/open-lepro-lights/)** (Chrome or Edge on a computer):
plug in an ESP32-C3, click Install, done. No tools to install.

Control **Lepro Bluetooth smart bulbs** (tested on the **Lepro B1**) from a
**$3 ESP32-C3** board, **without the Lepro app and without the cloud**. The
bridge talks to the bulbs over Bluetooth Low Energy and gives you a web page
on your Wi-Fi: on/off, brightness, white temperature and a colour wheel,
from any phone or computer.

<p align="center"><img src="https://raw.githubusercontent.com/deca1111/open-lepro-lights/main/docs/screenshot.png" width="300" alt="Web page of the bridge on a phone: switch, brightness, colour wheel"></p>

Lepro bulbs only work with the Lepro app, or with Alexa and Google Home
through Lepro's cloud. There is no official Home Assistant, HomeKit or Matter
support. This project is a first step to fix that: the BLE protocol has been
[documented](https://github.com/deca1111/open-lepro-lights/blob/main/docs/PROTOCOL.md), the bridge drives the bulbs entirely on your
local network, and a [Home Assistant integration](#home-assistant) (beta)
does the same without extra hardware.

## Features

- Up to **3 bulbs** per bridge, found by a Bluetooth scan and added from the
  page.
- Web page for phone and desktop, in English or French: switch,
  brightness, warm/cool white, colour wheel and presets, "all on / all
  off", rename, blink to identify.
- Works on your home Wi-Fi at **http://lepro.local**, or on its own
  setup network the first time.
- Reads the real state of each bulb when it connects.
- **BOOT button** on the board: short press toggles all bulbs, long press
  cycles colours.
- Serial console for testing and debugging.
- No cloud, no account, nothing leaves your home.

## Home Assistant

A custom integration lets Home Assistant control the bulbs directly over
Bluetooth, with no cloud and no account. It is **new in 0.3.0 and in beta**:
the protocol and the bulb control are tested on a Lepro B1 (firmware
2.0.23), but the integration itself needs more testing. Please
[open an issue](https://github.com/deca1111/open-lepro-lights/issues) with feedback, and attach the diagnostics
(**Settings → Devices & services →** the device **→ Download diagnostics**).

**Requirements:** Home Assistant 2025.3 or newer with Bluetooth, either a local adapter or an
[ESPHome Bluetooth proxy](https://esphome.io/components/bluetooth_proxy.html)
with active connections.

**1. Install the integration** (once):

*Home Assistant 2026.11 or newer:*

1. Open **Settings → Marketplace** and select **Add from link** (top right).
2. Paste `https://github.com/deca1111/open-lepro-lights` and select **Add**.
   Home Assistant asks you to connect a free GitHub account, needed for
   projects that are not in its catalog yet.
3. Open **Open Lepro Lights** in the list and select **Install**.

*Older versions, with [HACS](https://hacs.xyz/):* open the **⋮** menu (top
right) → **Custom repositories**, paste the same address, choose the type
**Integration** and add it. Download **Open Lepro Lights**, then restart Home
Assistant.

**2. Add your bulb:**

1. Make the bulb blink blue, see [below](#connect-a-bulb).
2. It appears under **Settings → Devices & services** as a discovered device.
   Otherwise use **Add integration → Open Lepro Lights**.
3. Confirm. The bulb stops blinking: it is ready.

**No Bluetooth near the bulbs?** A $3 ESP32 board with
[ESPHome's Bluetooth proxy](https://esphome.io/components/bluetooth_proxy.html)
lends its Bluetooth to Home Assistant. This is not the bridge of this project:
a board runs one or the other. If the board stays silent after flashing over
USB, unplug it and plug it back in.

### Connect a bulb

**You never need the Lepro app.** A bulb that **blinks blue** is waiting to be
set up, and Home Assistant (or the ESP32 bridge) does it when you add the
bulb.

- **New bulb:** screw it in and switch it on. It should already blink blue.
- **Bulb already used with the Lepro app:** reset it. Switch it off, wait
  2 seconds, switch it on again, and repeat 3 or 4 times until it blinks
  blue. This removes it from the Lepro app.

Add several bulbs one at a time, to know which one is which.

**No need to reset a bulb that already works with the Lepro app**, either. In
Home Assistant, press **Blink** to recognise it, then:

- **Add** keeps it in the Lepro app too (only one can be connected at a time);
- **Unpair and add** removes it from the Lepro app, for Home Assistant only.
  Check that it is your bulb: a neighbour's can show up too.

If you reset a bulb that is already in Home Assistant or in the bridge, remove
it there and add it again.

After a few minutes, a bulb stops blinking and lights up warm white. It is still
waiting: add it as usual.

### Remove a bulb

Delete it in Home Assistant (or press **Remove** on the bridge's page) while it
is switched on. If Home Assistant or the bridge set it up, it blinks blue
again, ready to be used elsewhere (Home Assistant may offer to add it again:
just ignore it). If the Lepro app set it up, it keeps working
with the app. If it was out of range or switched off, reset it by hand as
above.

Each bulb becomes a light with on/off, brightness, white temperature and
colour. The integration connects on demand and disconnects after 15 s of
inactivity. State is polled every 5 minutes, so a change made in the Lepro
app or with a wall switch shows up within 5 minutes. Until the state has
been read once, the light shows as unknown and is read every minute. The
library it uses is
published as [`lepro-ble`](https://github.com/deca1111/open-lepro-lights/blob/main/python/README.md) and installed automatically.

**Do not use the ESP32 bridge and Home Assistant on the same bulb:** a bulb
accepts one Bluetooth connection at a time. Closing the Lepro app helps too.
Apple Home should then work through Home Assistant's HomeKit Bridge (not
tested yet).

## Compatibility

| Bulb | Firmware | Status |
|---|---|---|
| Lepro B1 | 2.0.23 | ✅ works |
| Other Lepro bulbs that use the Lepro app over Bluetooth | ? | probably, [please report](https://github.com/deca1111/open-lepro-lights/issues) |

The bulb must be reachable over Bluetooth from the bridge or from Home
Assistant's adapter or proxy (same room or the next one). **Close the Lepro
app** while the bridge is running: the bridge keeps a connection open to each
bulb. The Home Assistant integration is beta, see above.

## What you need

- An **ESP32-C3** board. Developed on an "ESP32-C3 Super Mini" (about $3);
  any ESP32-C3 should work.
- A USB data cable and a computer with Chrome or Edge (or
  [PlatformIO](https://platformio.org/) to build from source).
- A 2.4 GHz Wi-Fi network (the ESP32-C3 cannot use 5 GHz).

## Install

**From your browser (easiest):** open the [web installer](https://deca1111.github.io/open-lepro-lights/) in Chrome
or Edge on a computer, plug in the board and press **Install**. When it is
done, choose **Logs & console**: the setup network's password shows up
within 5 seconds (do not press *Reset device*, it cuts the console on these
boards). You can also download the image from the
[latest release](https://github.com/deca1111/open-lepro-lights/releases/latest) and flash it at offset 0 with any
ESP32 flasher.

**From source**, with [PlatformIO](https://platformio.org/):

```sh
git clone https://github.com/deca1111/open-lepro-lights.git
cd open-lepro-lights/firmware
pio run -t upload        # build and flash
pio device monitor       # watch the logs (115200 baud)
```

Optional, for development: copy `firmware/src/wifi_secrets.example.h` to
`firmware/src/wifi_secrets.h` and fill in your Wi-Fi. The file is ignored by git.

## First setup

1. Power the board. With no Wi-Fi configured, it opens its own network
   **`lepro-XXXX`**. The password is **printed in the serial monitor**
   every 5 seconds until a phone joins (it is random and different for each
   board).
2. Join that network with your phone. The setup page opens by itself
   (otherwise go to http://192.168.4.1).
3. Enter your home Wi-Fi in **Settings → Wi-Fi**. The bridge tries it while
   keeping its setup network open, and the page tells you if it worked (or
   why not). Once connected, it saves the Wi-Fi, restarts and joins it.
4. Back on your home Wi-Fi, open **http://lepro.local** (or the IP address
   shown in the serial monitor).
5. Make the bulb blink blue ([how](#connect-a-bulb)), close the Lepro app,
   open **Settings** and press **Add** next to the bulb found: the bridge sets
   it up, and it stops blinking. The closest one has the most bars;
   once added, **Blink** makes a bulb blink so you know which is which. A bulb
   that is already set up can be added without a reset.

To move the bridge to another Wi-Fi later, hold **BOOT for 5 seconds**: the
setup network opens again (the LED blinks fast).

> The page follows the language of your phone (English or French). Add
> `?lang=en` or `?lang=fr` to the address to force one.

## Board button and LED

| Action | Effect |
|---|---|
| Short press on BOOT | all bulbs on / off |
| Long press (over 0.6 s) | next colour on all bulbs |
| Hold 5 s | open the Wi-Fi setup network |

LED: steady when every bulb is connected, slow blink while connecting, fast
blink when the setup network is open.

## Serial console

Type `help` in the serial monitor. A few commands:

```
list                  bulbs added and nearby
scan                  look for bulbs for 20 s
add <mac> [name]      add a bulb
1 on | 1 off | 1 t    switch bulb 1 on, off, toggle
1 w 800 0             white, brightness 800/1000, warmest
1 c 120               colour, hue 120 (green)
wifi                  Wi-Fi status and setup password
v                     show raw frames
```

## Security

- **The bulbs themselves have no protection.** Anyone within Bluetooth range
  who knows the protocol, or has the Lepro app, can control them. This was
  already the case before this project.
- **The bridge does not expose your Wi-Fi.** Bulbs cannot reach the network
  through it: the bridge only sends them commands and reads their state.
- **Anyone on your Wi-Fi can use the page**, like most smart home devices.
  Other websites cannot send it commands: every request must come from the
  bridge's own page and address.
- **The setup network** only opens when there is no working Wi-Fi or after
  holding BOOT for 5 s. Its password is random for each board. If your
  router restarts, the bridge keeps trying your Wi-Fi instead of falling
  back to the setup network.
- Someone holding the board can read your Wi-Fi password from its memory, as
  with almost any connected device.

## How it works

The bridge connects to each bulb as a BLE central, opens an encrypted
session, then sends small JSON commands such as `{"d1":1}`. The full
protocol is described in [docs/PROTOCOL.md](https://github.com/deca1111/open-lepro-lights/blob/main/docs/PROTOCOL.md).

```
docs/PROTOCOL.md         the Bluetooth protocol of Lepro bulbs
firmware/                the ESP32 bridge (PlatformIO project)
  lib/LeproBLE/          reusable library: protocol (frames, CRC, AES) and a bulb client
  src/                   bulb management, Wi-Fi, web page and API, console
  web/index.html         the web page, embedded in the firmware
custom_components/lepro_ble/   the Home Assistant integration
hacs.json                HACS metadata
python/                  the lepro-ble Python library (PyPI) and its command line tool
tests/                   tests of the Home Assistant integration
```

The `LeproBLE` library does not depend on the rest and can be used in other
ESP32 projects (a wall switch, for instance). The Python library `lepro-ble`
does the same job for Python projects: `pip install lepro-ble`.

## Roadmap

- ✅ **Home Assistant** integration (beta), using Home Assistant's own
  Bluetooth (or ESPHome Bluetooth proxies), with no extra hardware. Apple
  Home should work through Home Assistant's HomeKit Bridge (not tested yet).
- Battery-powered wall buttons talking to the bridge (ESP-NOW).
- HomeKit directly on the bridge.

## Troubleshooting

- **The bridge does not join my Wi-Fi.** Check that the network is 2.4 GHz
  and the name is exact: the serial monitor lists the networks it can see.
  Super Mini boards have a weak antenna, so the bridge already lowers its
  transmit power, which helps a lot.
- **Home Assistant does not find a bulb, or its state stays unknown.** Close
  the Lepro app on every phone, check that the bulb is in range, then reset
  it until it blinks blue and add it (again): see
  [Connect a bulb](#connect-a-bulb).
- **A bulb shows "Out of range or switched off at the wall".** Check its
  wall switch, close the Lepro app on every
  phone, move the bridge closer, or power-cycle the bulb.
- **http://lepro.local does not open.** Some Android phones do not support
  `.local` names: use the IP address shown in the serial monitor and in
  **Settings → Wi-Fi**.

## Contributing

Issues and pull requests are welcome, especially:

- reports from other Lepro models (model, firmware, does it work?);
- BLE captures of features not covered yet (scenes, music mode);
- translations of the web page into more languages.

## Disclaimer

This is an independent project, **not affiliated with or endorsed by
Lepro**. "Lepro" is a trademark of its owner. The protocol was documented
from Bluetooth traffic, for interoperability with devices you own. No Lepro
code is included. Use at your own risk.

## License

[MIT](https://github.com/deca1111/open-lepro-lights/blob/main/LICENSE)
