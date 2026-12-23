"""Tests of the lepro_ble integration."""

from homeassistant.components.bluetooth import BluetoothServiceInfo

ADDRESS = "FC:E8:C0:11:6D:16"

# Real advertisement data of a B1: set up, and new or reset.
SET_UP_DATA = {0x504C: bytes.fromhex("a00201fce8c0116d1600000035")}
NEW_BULB_DATA = {0x504C: bytes.fromhex("200201fce8c0116d1600000035")}
ADVERTISED_UUID = "0000a501-0000-1000-8000-00805f9b34fb"

LEPRO_SERVICE_INFO = BluetoothServiceInfo(
    name="LP",
    address=ADDRESS,
    rssi=-60,
    manufacturer_data=SET_UP_DATA,
    service_data={},
    service_uuids=[ADVERTISED_UUID],
    source="local",
)
