<div align="center">

<img src="https://raw.githubusercontent.com/deca1111/open-lepro-lights/main/docs/images/banner.png" alt="Open Lepro Lights. Take back your lights. No cloud, no account, no app." width="100%">

[![Release](https://img.shields.io/github/v/release/deca1111/open-lepro-lights?style=flat-square&label=release&color=0b6fa8)](https://github.com/deca1111/open-lepro-lights/releases/latest)
[![Home Assistant 2025.3+](https://img.shields.io/badge/Home%20Assistant-2025.3%2B-18bcf2?style=flat-square&logo=homeassistant&logoColor=white)](https://www.home-assistant.io/)
[![Cloud: none](https://img.shields.io/badge/cloud-none-c22750?style=flat-square)](#why-local)
[![MIT](https://img.shields.io/github/license/deca1111/open-lepro-lights?style=flat-square&color=231a33)](https://github.com/deca1111/open-lepro-lights/blob/main/LICENSE)

**English** · [Français](https://github.com/deca1111/open-lepro-lights/blob/main/README.fr.md)

</div>

# Open Lepro Lights

**Control Lepro smart bulbs over Bluetooth, from your own home. No cloud, no
account, no Lepro app.**

## Two ways to use it

| | 🏠 [**Home Assistant**](#home-assistant) | 🔌 [**ESP32 bridge**](#esp32-bridge) |
|:--|:--|:--|
| **For you if** | you use Home Assistant | you want a simple web page |
| **You need** | Bluetooth in Home Assistant | a $3 ESP32-C3 board |
| **You get** | dashboards, automations, voice | `http://lepro.local` on any device |
| | [**Install the integration →**](#home-assistant) | [**Install from your browser →**](https://deca1111.github.io/open-lepro-lights/) |

## Why local

<img src="https://raw.githubusercontent.com/deca1111/open-lepro-lights/main/docs/images/local.png" alt="With a cloud integration, commands leave your home, go through Lepro's servers and come back. With Open Lepro Lights, Home Assistant talks to the bulb directly over Bluetooth." width="100%">

Other Lepro integrations for Home Assistant sign in to your Lepro account and
send every command through Lepro's servers. This one talks to the bulb directly.

| | Open Lepro Lights | Cloud integrations |
|:--|:--|:--|
| **No Lepro account** | ✅ | ❌ e-mail and password |
| **No Lepro app** | ✅ even for a new bulb | ❌ needed for setup |
| **Commands stay at home** | ✅ direct Bluetooth | ❌ through Lepro's servers |
| **Works without internet** | ✅ | ❌ |
| **No outside service to track you** | ✅ there is no server | ❔ up to the cloud service |
| **Scenes and effects** | 🔜 [help us](#your-device-is-not-listed) | ✅ |
| **Strips, lamps, plugs** | 🔜 [ask for yours](#your-device-is-not-listed) | ✅ |

## Home Assistant

<p align="center"><img src="https://raw.githubusercontent.com/deca1111/open-lepro-lights/main/docs/images/home-assistant.png" width="640" alt="A Lepro bulb in Home Assistant: brightness, colour wheel and white temperature"></p>

On/off, brightness, warm to cool white, and colours. Home Assistant finds the
bulb by itself; you only confirm.

> **Beta.** Tested on a Lepro B1 with Home Assistant 2026.2 and
> 2026.12. [Tell us how it goes](https://github.com/deca1111/open-lepro-lights/issues), good or bad.

**You need** Home Assistant 2025.3 or newer with Bluetooth: a local adapter, or
an [ESPHome Bluetooth proxy](https://esphome.io/components/bluetooth_proxy.html).

**1. Install the integration** (once):

[![Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=deca1111&repository=open-lepro-lights&category=integration)

*Home Assistant 2026.11 or newer:* press the button above, or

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
- **Bulb already used with the Lepro app:** no reset needed. It shows up in Home
  Assistant as it is: press **Blink** to recognise it (a neighbour's bulb can
  show up too), then **Add**. Then
  [delete it from the Lepro app](#one-connection-at-a-time).
- **Bulb that does not show up:** close the Lepro app. If that is not enough,
  reset the bulb: switch it off, wait 2 seconds, switch it on again, and repeat
  3 or 4 times until it blinks blue.

Add several bulbs one at a time, to know which one is which.

If you reset a bulb that is already in Home Assistant or in the bridge, remove
it there and add it again.

After a few minutes, a bulb stops blinking and lights up warm white. It is still
waiting: add it as usual.

### One connection at a time

**A bulb accepts only one Bluetooth connection at a time.** It comes from the
bulb, not from Home Assistant or from this project. Whoever is connected has the
bulb, and the others have to wait.

**So while the Lepro app is open, it can hold the bulb.** Home Assistant then
cannot reach it. The light shows as **unavailable** when you try to use it, and
**Settings → Repairs** tells you why. Nothing is broken.

- **To get it back:** close the Lepro app completely. Home Assistant tries again
  about every 30 seconds, and the light comes back by itself.
- **For good:** delete the bulb from the Lepro app. Otherwise the app takes it
  back each time you open it, even for another device. Turn off the phone's
  Bluetooth first: the app may reset a bulb that it deletes. If yours blinks
  blue afterwards, delete it in Home Assistant and add it again.

**The app is closed and the light is still unavailable?** Then the bulb is
switched off, out of Bluetooth range, or used by something else, such as the
ESP32 bridge. Do not use the bridge and Home Assistant on the same bulb.

**Why can the app take the bulb back?** Bulbs have no owner. Setting one up does
not reserve it for an app or for Home Assistant: any controller within Bluetooth
range can connect when the place is free.

### Remove a bulb

Delete it in Home Assistant (or press **Remove** on the bridge's page) while it
is switched on. If Home Assistant or the bridge set it up, it blinks blue
again, ready to be used elsewhere (Home Assistant may offer to add it again:
just ignore it). If the Lepro app set it up, it keeps working
with the app. If it was out of range or switched off, reset it by hand as
above.

### Good to know

Each bulb becomes a light with on/off, brightness, white temperature and
colour. The integration connects on demand and disconnects after 15 s of
inactivity. State is polled every 5 minutes, so a change made in the Lepro
app or with a wall switch shows up within 5 minutes. Until the state has
been read once, the light shows as unknown and is read every minute. The
library it uses is
published as [`lepro-ble`](https://github.com/deca1111/open-lepro-lights/blob/main/python/README.md) and installed automatically.

Apple Home should work through Home Assistant's HomeKit Bridge (not
tested yet).

## ESP32 bridge

<img src="https://raw.githubusercontent.com/deca1111/open-lepro-lights/main/docs/screenshot.png" align="right" width="220" alt="Web page of the bridge on a phone: switch, brightness, colour wheel">

No Home Assistant? A **$3 ESP32-C3 board** becomes a small bridge with its own
web page, in English or French:

- up to 3 bulbs, on every phone and computer of your Wi-Fi;
- brightness, warm to cool white, colour wheel, all on or off;
- a button on the board to switch every bulb;
- new bulbs set up in one tap, without the Lepro app.

**[Install it from your browser](https://deca1111.github.io/open-lepro-lights/)**, in Chrome or Edge on a computer:
plug in the board, press Install, done.

[Setup, button, console and troubleshooting →](https://github.com/deca1111/open-lepro-lights/blob/main/docs/BRIDGE.md)

<br clear="right">

## Compatibility

| Device | Firmware | Status |
|:--|:--|:--|
| **Lepro B1** bulb | 2.0.23 | ✅ tested |
| Other Bluetooth bulbs for the Lepro app | | 🟡 may already work: try it and tell us |
| Bluetooth strips and lamps for the Lepro app | | 🔜 on request |

### Your device is not listed?

**Tell us, and help add it.** The project is open to everyone:

- **[Request your device](https://github.com/deca1111/open-lepro-lights/issues/new?template=new-device.yml)**: a short form, no technical knowledge needed.
  A few tests on your device are often what is missing.
- **[Send a pull request](https://github.com/deca1111/open-lepro-lights/pulls)**: the [protocol is documented](https://github.com/deca1111/open-lepro-lights/blob/main/docs/PROTOCOL.md),
  and new devices, effects and translations are all welcome.

Only devices with Bluetooth can work this way. A device that only has Wi-Fi
needs another method.

The bulb must be within Bluetooth range: the same room or the next one.

## Troubleshooting

- **A light is unavailable, or does not respond.** Close the Lepro app on every
  phone: a bulb accepts only [one connection at a time](#one-connection-at-a-time).
- **Home Assistant does not find a bulb, or its state stays unknown.** Close
  the Lepro app on every phone, check that the bulb is in range, then reset
  it until it blinks blue and add it (again): see
  [Connect a bulb](#connect-a-bulb).

## Security

- **The bulbs themselves have no protection.** Anyone within Bluetooth range
  who knows the protocol, or has the Lepro app, can control them. This was
  already the case before this project.

## How it works

Home Assistant or the bridge connects to each bulb over Bluetooth Low Energy,
opens an encrypted session, then sends small JSON commands such as `{"d1":1}`. The full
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
