"""Setup, polling and availability of the lepro_ble integration."""

from __future__ import annotations

from collections.abc import Generator
from unittest.mock import MagicMock, patch

from bleak.exc import BleakError
from lepro_ble import LeproConnectionError, LeproState
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lepro_ble.const import DOMAIN
from custom_components.lepro_ble.coordinator import LeproData
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_ADDRESS, EVENT_HOMEASSISTANT_STOP
from homeassistant.core import HomeAssistant

from tests.conftest import fire_unavailable_check, inject_bluetooth_service_info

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
        device.firmware_version = "1.2.3"
        device.update.return_value = STATE
        yield device


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    """A config entry for the bulb, as the config flow creates it."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, data={CONF_ADDRESS: ADDRESS}
    )
    entry.add_to_hass(hass)
    return entry


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    inject_bluetooth_service_info(hass, LEPRO_SERVICE_INFO)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED


async def test_setup_and_unload(
    hass: HomeAssistant, entry: MockConfigEntry, mock_device: MagicMock
) -> None:
    """The entry loads with a first poll, and unloading stops the device."""
    await _setup(hass, entry)

    assert isinstance(entry.runtime_data, LeproData)
    assert entry.runtime_data.device is mock_device
    coordinator = entry.runtime_data.coordinator
    assert coordinator.data == STATE
    assert coordinator.available is True
    mock_device.update.assert_awaited_once()
    mock_device.stop.assert_not_awaited()

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.NOT_LOADED
    mock_device.stop.assert_awaited_once()


async def test_stop_on_homeassistant_stop(
    hass: HomeAssistant, entry: MockConfigEntry, mock_device: MagicMock
) -> None:
    """The device is stopped (disconnected) when Home Assistant stops."""
    await _setup(hass, entry)

    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()

    mock_device.stop.assert_awaited_once()


async def test_not_ready_when_not_advertising(
    hass: HomeAssistant, entry: MockConfigEntry, mock_device: MagicMock
) -> None:
    """Without a recent advertisement, setup is retried later."""
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_RETRY
    mock_device.update.assert_not_awaited()


@pytest.mark.parametrize(
    "error", [LeproConnectionError("busy"), BleakError("out of slots")]
)
async def test_poll_failure_keeps_last_state_and_available(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    mock_device: MagicMock,
    error: Exception,
) -> None:
    """A failed poll is transient: last state kept, still available."""
    await _setup(hass, entry)
    coordinator = entry.runtime_data.coordinator
    data_before = coordinator.data

    mock_device.update.side_effect = error
    await coordinator.async_refresh()

    assert mock_device.update.await_count == 2
    assert coordinator.data is data_before
    assert coordinator.available is True
    assert coordinator.last_update_success is True
    assert coordinator.last_exception is None


async def test_first_poll_failure_still_loads(
    hass: HomeAssistant, entry: MockConfigEntry, mock_device: MagicMock
) -> None:
    """A bulb that advertises but refuses the first poll still loads."""
    mock_device.state = STATE
    mock_device.update.side_effect = LeproConnectionError("busy")

    await _setup(hass, entry)

    coordinator = entry.runtime_data.coordinator
    assert coordinator.data == STATE
    assert coordinator.available is True


async def test_unavailable_when_advertisements_stop(
    hass: HomeAssistant, entry: MockConfigEntry, mock_device: MagicMock
) -> None:
    """Availability follows advertisements, not connections."""
    await _setup(hass, entry)
    coordinator = entry.runtime_data.coordinator
    assert coordinator.available is True

    fire_unavailable_check(hass)
    await hass.async_block_till_done()
    assert coordinator.available is False

    mock_device.set_ble_device.reset_mock()
    inject_bluetooth_service_info(hass, LEPRO_SERVICE_INFO)
    await hass.async_block_till_done()

    assert coordinator.available is True
    mock_device.set_ble_device.assert_called_once()
    assert mock_device.set_ble_device.call_args.args[0].address == ADDRESS


async def test_availability_change_notifies_listeners(
    hass: HomeAssistant, entry: MockConfigEntry, mock_device: MagicMock
) -> None:
    """Entities are told when availability changes, and only then."""
    await _setup(hass, entry)
    coordinator = entry.runtime_data.coordinator
    listener = MagicMock()
    unsubscribe = coordinator.async_add_listener(listener)

    coordinator.async_set_available(False)
    coordinator.async_set_available(False)
    assert listener.call_count == 1
    assert coordinator.available is False

    # Coming back also triggers a refresh, which notifies the listeners too.
    coordinator.async_set_available(True)
    await hass.async_block_till_done()
    assert listener.call_count >= 2
    assert coordinator.available is True

    unsubscribe()


async def test_refresh_when_available_again(
    hass: HomeAssistant, entry: MockConfigEntry, mock_device: MagicMock
) -> None:
    """The state catches up when the bulb comes back (e.g. a power cut)."""
    await _setup(hass, entry)
    coordinator = entry.runtime_data.coordinator
    polls = mock_device.update.await_count

    coordinator.async_set_available(False)
    await hass.async_block_till_done()
    assert mock_device.update.await_count == polls

    coordinator.async_set_available(True)
    await hass.async_block_till_done()
    assert mock_device.update.await_count == polls + 1
