"""CLI tests: LeproDevice and BleakScanner are patched, no hardware."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from lepro_ble import LeproConnectionError, LeproState
from lepro_ble.__main__ import build_parser, main

ADDR = "FC:E8:C0:11:6D:16"


@pytest.fixture
def device():
    dev = MagicMock()
    for name in ("turn_on", "turn_off", "set_white", "set_colour", "identify", "bond", "unbond", "stop"):
        setattr(dev, name, AsyncMock())
    dev.update = AsyncMock(return_value=LeproState())
    dev.firmware_version = "1.2.3"
    with (
        patch("lepro_ble.__main__.LeproDevice", return_value=dev),
        patch(
            "lepro_ble.__main__.BleakScanner.find_device_by_address",
            new=AsyncMock(return_value=SimpleNamespace(address=ADDR, name="LP")),
        ),
    ):
        yield dev


def test_white_dispatch(device, capsys):
    assert main(["white", "--address", ADDR, "1000", "0"]) == 0
    device.set_white.assert_awaited_once_with(1000, 0)
    device.stop.assert_awaited_once()
    assert "OK" in capsys.readouterr().out


def test_colour_and_query(device, capsys):
    assert main(["colour", "--address", ADDR, "120", "1000", "1000"]) == 0
    device.set_colour.assert_awaited_once_with(120, 1000, 1000)
    assert main(["query", "--address", ADDR]) == 0
    assert "bright=1000" in capsys.readouterr().out


def test_unknown_address(device, capsys):
    with patch(
        "lepro_ble.__main__.BleakScanner.find_device_by_address",
        new=AsyncMock(return_value=None),
    ):
        assert main(["on", "--address", ADDR]) == 1
    assert "not found" in capsys.readouterr().err
    device.turn_on.assert_not_awaited()


def test_connection_error_still_stops(device, capsys):
    device.turn_off.side_effect = LeproConnectionError("cannot connect")
    assert main(["off", "--address", ADDR]) == 1
    assert "cannot connect" in capsys.readouterr().err
    device.stop.assert_awaited_once()


@pytest.mark.parametrize(
    "argv",
    [["white", "--address", ADDR, "5", "0"], ["colour", "--address", ADDR, "361", "0", "0"]],
)
def test_out_of_range_rejected(argv):
    with pytest.raises(SystemExit) as exc:
        build_parser().parse_args(argv)
    assert exc.value.code == 2


def test_unbond(device, capsys):
    assert main(["unbond", "--address", ADDR]) == 0
    device.unbond.assert_awaited_once()
    device.bond.assert_not_awaited()


def _bond_scan(first_byte: str | None):
    """Patch the scan of `bond`: one LP bulb with this first advertised byte."""
    data = {} if first_byte is None else {
        0x504C: bytes.fromhex(first_byte + "0201fce8c0116d1600000035")
    }
    found = {
        ADDR: (
            SimpleNamespace(address=ADDR, name="LP"),
            SimpleNamespace(local_name="LP", manufacturer_data=data),
        )
    }
    return patch("lepro_ble.__main__.BleakScanner.discover", new=AsyncMock(return_value=found))


def test_bond_new_bulb(device, capsys):
    with _bond_scan("20"):
        assert main(["bond", "--address", ADDR.lower()]) == 0
    device.bond.assert_awaited_once()
    device.stop.assert_awaited_once()


@pytest.mark.parametrize("first_byte", ["a0", None])
def test_bond_refuses_other_bulbs(device, capsys, first_byte):
    with _bond_scan(first_byte):
        assert main(["bond", "--address", ADDR]) == 1
    assert "blinking blue" in capsys.readouterr().err
    device.bond.assert_not_awaited()


def test_mtu_override_is_hidden_and_passed(device, capsys):
    with patch("lepro_ble.__main__.LeproDevice", return_value=device) as device_class:
        assert main(["--mtu", "23", "query", "--address", ADDR]) == 0
        assert device_class.call_args.kwargs["max_mtu"] == 23
        assert main(["query", "--address", ADDR]) == 0
        assert device_class.call_args.kwargs["max_mtu"] is None
    assert "--mtu" not in build_parser().format_help()


def test_mtu_override_range():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["--mtu", "22", "on", "--address", ADDR])


def test_scan_prints_lp_devices(capsys):
    lp = SimpleNamespace(address=ADDR, name="LP")
    other = SimpleNamespace(address="AA:BB:CC:DD:EE:FF", name="Other")
    adv = lambda name: SimpleNamespace(  # noqa: E731
        local_name=name, rssi=-60, service_uuids=["1e2aa501-7292-4263-a8f1-be907f039a1f"],
        manufacturer_data={0x1234: b"\x01\x02"},
    )
    found = {ADDR: (lp, adv("LP")), "x": (other, adv("Other"))}
    with patch("lepro_ble.__main__.BleakScanner.discover", new=AsyncMock(return_value=found)):
        assert main(["scan", "--seconds", "1"]) == 0
    out = capsys.readouterr().out
    assert ADDR in out and "1e2aa501-7292-4263-a8f1-be907f039a1f" in out
    assert "AA:BB" not in out and "0x1234': '0102'" in out
