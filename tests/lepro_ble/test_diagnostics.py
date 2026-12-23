"""Diagnostics of the lepro_ble integration."""

from __future__ import annotations

from collections.abc import Generator
from dataclasses import asdict
from unittest.mock import MagicMock, patch

from lepro_ble import LeproState
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.lepro_ble.const import DOMAIN
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from tests.conftest import inject_bluetooth_service_info

from . import ADDRESS, LEPRO_SERVICE_INFO

STATE = LeproState(on=True, bright=500, temp=200)


@pytest.fixture
def mock_device() -> Generator[MagicMock]:
    """Replace LeproDevice where the integration uses it: no real Bluetooth."""
    with patch(
        "custom_components.lepro_ble.LeproDevice", autospec=True
    ) as device_class:
        device = device_class.return_value
        device.address = ADDRESS
        device.state = LeproState()
        device.state_known = True
        device.firmware_version = "1.2.3"
        device.device_info_raw = bytes(77) + b"\x02\x00\x17"
        device.update.return_value = STATE
        yield device


async def _setup_entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, data={CONF_ADDRESS: ADDRESS}
    )
    entry.add_to_hass(hass)
    inject_bluetooth_service_info(hass, LEPRO_SERVICE_INFO)
    await hass.async_block_till_done()
    assert await async_setup_component(hass, "diagnostics", {})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry


async def test_diagnostics(
    hass: HomeAssistant, hass_client: ClientSessionGenerator, mock_device: MagicMock
) -> None:
    """The report carries the firmware, the state and the last advertisement."""
    entry = await _setup_entry(hass)

    diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, entry)

    assert diagnostics == {
        "address": ADDRESS,
        "firmware_version": "1.2.3",
        "device_info": "00" * 77 + "020017",
        "available": True,
        "state": asdict(STATE),
        "advertisement": {
            "name": LEPRO_SERVICE_INFO.name,
            "rssi": LEPRO_SERVICE_INFO.rssi,
            "service_uuids": list(LEPRO_SERVICE_INFO.service_uuids),
            "manufacturer_data": {
                str(company): data.hex()
                for company, data in LEPRO_SERVICE_INFO.manufacturer_data.items()
            },
        },
    }


async def test_diagnostics_before_any_connection(
    hass: HomeAssistant, hass_client: ClientSessionGenerator, mock_device: MagicMock
) -> None:
    mock_device.device_info_raw = None
    entry = await _setup_entry(hass)

    diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, entry)

    assert diagnostics["device_info"] is None
