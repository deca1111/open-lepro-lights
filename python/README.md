# lepro-ble

Local Bluetooth Low Energy control of **Lepro B1** smart bulbs from Python:
no Lepro app, no cloud, no account. It is the library behind the
[Open Lepro Lights](https://github.com/deca1111/open-lepro-lights) Home
Assistant integration, built on [bleak](https://github.com/hbldh/bleak).

Tested on a Lepro B1 (firmware 2.0.23). Other Lepro Bluetooth models may
work: please report them in the
[issues](https://github.com/deca1111/open-lepro-lights/issues).

## Install

```sh
pip install lepro-ble
```

Requires Python 3.13 or newer and a Bluetooth adapter, on Linux or Windows.
macOS is not supported: bleak only gives UUIDs there, and the bulb's keys
are derived from its real MAC address.

## New or reset bulbs

A bulb that blinks blue is waiting to be set up. Until then it does not
report its state and may refuse commands. Set it up once, without the Lepro
app:

```sh
python -m lepro_ble bond --address AA:BB:CC:DD:EE:FF
```

In Python, `is_set_up(advertisement.manufacturer_data)` is `False` for such a
bulb; then call `await bulb.bond()`. The opposite, `unbond` (or
`await bulb.unbond()`), makes it forget its setup: it blinks blue again. To reset a bulb, switch it off and on 3
or 4 times, waiting 2 seconds each time, until it blinks blue.

## Example

```python
import asyncio
from bleak import BleakScanner
from lepro_ble import LeproDevice

async def main() -> None:
    ble_device = await BleakScanner.find_device_by_address("AA:BB:CC:DD:EE:FF")
    if ble_device is None:
        raise SystemExit("bulb not found (powered, in range?)")
    bulb = LeproDevice(ble_device)
    try:
        await bulb.turn_on()
        await bulb.set_white(800, 0)          # brightness 10..1000, temperature 0 (warm)..1000
        await bulb.set_colour(120, 1000, 800) # hue 0..360, saturation, value 0..1000
        print(await bulb.update())            # read the real state of the bulb
    finally:
        await bulb.stop()                     # always disconnect (final)

asyncio.run(main())
```

The device connects on demand and disconnects by itself after 15 s without
activity (`idle_disconnect=` in the constructor). Only one Bluetooth
connection to a bulb works at a time: close the Lepro app first. A bulb
that cannot be reached raises `LeproConnectionError` after one bounded
connection cycle (30 s at most), and the commands queued behind it fail at
the same time. `stop()` is final: create a new `LeproDevice` to reconnect.

## Command line

```sh
python -m lepro_ble scan                      # list nearby bulbs (--seconds N)
python -m lepro_ble on  --address AA:BB:CC:DD:EE:FF
python -m lepro_ble off --address AA:BB:CC:DD:EE:FF
python -m lepro_ble white 800 0 --address AA:BB:CC:DD:EE:FF    # brightness, temperature
python -m lepro_ble colour 120 1000 800 --address AA:BB:CC:DD:EE:FF  # hue, saturation, value
python -m lepro_ble bond     --address AA:BB:CC:DD:EE:FF       # set up a new bulb
python -m lepro_ble query    --address AA:BB:CC:DD:EE:FF
python -m lepro_ble identify --address AA:BB:CC:DD:EE:FF       # blink 3 times
```

Add `--debug` before the command (`python -m lepro_ble --debug scan`) to log
the exchange.

## Protocol

The frame format, encryption and commands are documented in
[docs/PROTOCOL.md](https://github.com/deca1111/open-lepro-lights/blob/main/docs/PROTOCOL.md).

## Safety

The library only sends the commands needed to read and set the light. It
bonds or unbonds a bulb only when you call `bond()` or `unbond()`, and does not
touch the bulb's Wi-Fi or firmware update (OTA) settings.

## License

MIT. Independent project, not affiliated with Lepro.
