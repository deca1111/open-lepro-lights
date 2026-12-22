"""Command line tool: `python -m lepro_ble scan | on | off | white | colour | query | identify | bond | unbond`."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections.abc import Sequence

from bleak import BleakScanner

from .device import LeproDevice
from .exceptions import BLEAK_EXCEPTIONS, LeproError
from .protocol import ADVERTISED_NAME, is_set_up

FIND_TIMEOUT = 10.0  # seconds to look for the bulb before giving up
BOND_SCAN_TIME = 5.0  # seconds; long enough to get its full advertisement


def _ranged(low: int, high: int):
    def parse(text: str) -> int:
        try:
            value = int(text)
        except ValueError:
            raise argparse.ArgumentTypeError(f"{text!r} is not an integer") from None
        if not low <= value <= high:
            raise argparse.ArgumentTypeError(f"{value} is not in {low}..{high}")
        return value

    return parse


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m lepro_ble", description=__doc__)
    parser.add_argument("--debug", action="store_true", help="log lepro_ble at DEBUG level")
    # Debugging only, deliberately undocumented: announce a smaller MTU in the
    # handshake (never more than the link has) to test small-MTU replies.
    parser.add_argument("--mtu", type=_ranged(23, 517), default=None, help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="command", required=True)

    scan = sub.add_parser("scan", help=f"list the devices advertising the name {ADVERTISED_NAME!r}")
    scan.add_argument("--seconds", type=float, default=10.0, help="scan duration (default 10)")

    def with_address(name: str, help_: str) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help_)
        p.add_argument("--address", required=True, help="Bluetooth address of the bulb")
        return p

    with_address("on", "turn the bulb on")
    with_address("off", "turn the bulb off")
    white = with_address("white", "white mode")
    white.add_argument("bright", type=_ranged(10, 1000))
    white.add_argument("temp", type=_ranged(0, 1000), help="0 (warm) to 1000 (cool)")
    colour = with_address("colour", "colour mode")
    colour.add_argument("hue", type=_ranged(0, 360))
    colour.add_argument("sat", type=_ranged(0, 1000))
    colour.add_argument("val", type=_ranged(0, 1000))
    with_address("query", "read and print the bulb state")
    with_address("identify", "blink the bulb 3 times")
    with_address("bond", "set up a new or reset bulb (blinking blue), without the Lepro app")
    with_address("unbond", "make the bulb forget its setup, like a new one (blinking blue)")
    return parser


async def _scan(seconds: float) -> None:
    found = await BleakScanner.discover(timeout=seconds, return_adv=True)
    count = 0
    for device, adv in found.values():
        if (adv.local_name or device.name) != ADVERTISED_NAME:
            continue
        count += 1
        print(f"{device.address}  name={adv.local_name or device.name}  rssi={adv.rssi}")
        print(f"  service UUIDs: {list(adv.service_uuids)}")
        data = {hex(k): v.hex() for k, v in adv.manufacturer_data.items()}
        print(f"  manufacturer data: {data}")
        ready = {True: "yes", False: "no (new or reset: use `bond`)", None: "unknown"}
        print(f"  set up: {ready[is_set_up(adv.manufacturer_data)]}")
    print(f"OK, {count} device(s) named {ADVERTISED_NAME!r}")


async def _find_new_bulb(address: str):
    """Find a bulb waiting to be set up; refuse one that already is."""
    found = await BleakScanner.discover(timeout=BOND_SCAN_TIME, return_adv=True)
    for device, adv in found.values():
        if device.address.upper() == address.upper():
            if is_set_up(adv.manufacturer_data) is not False:
                raise LeproError(
                    f"{address} is not waiting to be set up: only a new or reset "
                    "bulb (blinking blue) can be bonded"
                )
            return device
    return None


async def _drive(args: argparse.Namespace) -> None:
    if args.command == "bond":
        ble_device = await _find_new_bulb(args.address)
    else:
        ble_device = await BleakScanner.find_device_by_address(
            args.address, timeout=FIND_TIMEOUT
        )
    if ble_device is None:
        raise LeproError(f"{args.address} not found (bulb powered and in range?)")
    device = LeproDevice(ble_device, max_mtu=args.mtu)
    try:
        detail = ""
        if args.command == "on":
            await device.turn_on()
        elif args.command == "off":
            await device.turn_off()
        elif args.command == "white":
            await device.set_white(args.bright, args.temp)
        elif args.command == "colour":
            await device.set_colour(args.hue, args.sat, args.val)
        elif args.command == "query":
            detail = f" {await device.update()}"
        elif args.command == "identify":
            await device.identify()
        elif args.command == "bond":
            await device.bond()
        elif args.command == "unbond":
            await device.unbond()
        print(f"OK {args.command}{detail} (firmware {device.firmware_version})")
    finally:
        await device.stop()


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.debug:
        logging.basicConfig(level=logging.WARNING)
        logging.getLogger("lepro_ble").setLevel(logging.DEBUG)
    try:
        if args.command == "scan":
            asyncio.run(_scan(args.seconds))
        else:
            asyncio.run(_drive(args))
    except (LeproError, *BLEAK_EXCEPTIONS) as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
