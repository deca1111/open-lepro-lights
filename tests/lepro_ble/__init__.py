"""Tests of the lepro_ble integration."""

from homeassistant.components.bluetooth import BluetoothServiceInfo

ADDRESS = "FC:E8:C0:11:6D:16"

LEPRO_SERVICE_INFO = BluetoothServiceInfo(
    name="LP",
    address=ADDRESS,
    rssi=-60,
    manufacturer_data={},
    service_data={},
    service_uuids=[],
    source="local",
)
