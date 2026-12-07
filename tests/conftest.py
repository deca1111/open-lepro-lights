"""Shared fixtures and Bluetooth test helpers.

pytest-homeassistant-custom-component does not ship the Bluetooth helpers of
Home Assistant core's tests/components/bluetooth/__init__.py, so the few we
need are rewritten here the same way: advertisements go straight into the
Bluetooth manager, as if the local adapter had received them.
"""

from __future__ import annotations

from datetime import timedelta

from bleak.backends.device import BLEDevice
from bleak.backends.scanner import AdvertisementData
from habluetooth.const import UNAVAILABLE_TRACK_SECONDS
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from homeassistant.components.bluetooth import (
    MONOTONIC_TIME,
    SOURCE_LOCAL,
    BluetoothServiceInfo,
    BluetoothServiceInfoBleak,
    async_get_advertisement_callback,
)
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load custom_components/lepro_ble."""


@pytest.fixture(autouse=True)
def auto_enable_bluetooth(enable_bluetooth: None) -> None:
    """Set up the bluetooth integration with a mocked adapter and scanner."""


def inject_bluetooth_service_info(
    hass: HomeAssistant, info: BluetoothServiceInfo, *, connectable: bool = True
) -> None:
    """Inject an advertisement, as received now by the local adapter."""
    advertisement = AdvertisementData(
        local_name=info.name,
        manufacturer_data=info.manufacturer_data,
        service_data=info.service_data,
        service_uuids=info.service_uuids,
        tx_power=None,
        rssi=info.rssi,
        platform_data=(),
    )
    device = BLEDevice(info.address, info.name, {})
    async_get_advertisement_callback(hass)(
        BluetoothServiceInfoBleak(
            name=info.name,
            address=info.address,
            rssi=info.rssi,
            manufacturer_data=info.manufacturer_data,
            service_data=info.service_data,
            service_uuids=info.service_uuids,
            source=SOURCE_LOCAL,
            device=device,
            advertisement=advertisement,
            connectable=connectable,
            time=MONOTONIC_TIME(),
            tx_power=None,
        )
    )


def fire_unavailable_check(hass: HomeAssistant) -> None:
    """Run the Bluetooth manager's periodic unavailability check now.

    The adapter scanner of `enable_bluetooth` never starts its Bleak scanner,
    so it reports no discovered addresses: a device seen only through
    injected advertisements is dropped at this check, as if it had stopped
    advertising.
    """
    async_fire_time_changed(
        hass, dt_util.utcnow() + timedelta(seconds=UNAVAILABLE_TRACK_SECONDS)
    )
