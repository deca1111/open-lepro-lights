"""Setup, polling and availability of the lepro_ble integration."""

from __future__ import annotations

from collections.abc import Generator
from copy import copy
from datetime import timedelta
from unittest.mock import MagicMock, call, patch

from bleak.exc import BleakError
from lepro_ble import LeproConnectionError, LeproState
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lepro_ble.const import (
    CONF_SET_UP_HERE,
    DOMAIN,
    UNKNOWN_STATE_UPDATE_INTERVAL,
    UPDATE_INTERVAL,
)
from custom_components.lepro_ble.coordinator import LeproData
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_ADDRESS, EVENT_HOMEASSISTANT_STOP
from homeassistant.core import HomeAssistant

from tests.conftest import fire_unavailable_check, inject_bluetooth_service_info

from . import ADDRESS, LEPRO_SERVICE_INFO, NEW_BULB_DATA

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
        device.device_info_raw = None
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
    """A bulb that advertises but refuses the first poll still loads, with
    an unknown state that is polled again soon, not in 5 minutes."""
    mock_device.state_known = False
    mock_device.update.side_effect = LeproConnectionError("busy")

    await _setup(hass, entry)

    coordinator = entry.runtime_data.coordinator
    assert coordinator.data == LeproState()  # defaults: shown as unknown
    assert coordinator.available is True
    assert coordinator.update_interval == UNKNOWN_STATE_UPDATE_INTERVAL
    assert UNKNOWN_STATE_UPDATE_INTERVAL <= timedelta(seconds=60)

    def answer() -> LeproState:
        mock_device.state_known = True
        return STATE

    mock_device.update.side_effect = answer
    await coordinator.async_refresh()

    assert coordinator.data == STATE
    assert coordinator.update_interval == UPDATE_INTERVAL


async def test_known_state_polls_every_five_minutes(
    hass: HomeAssistant, entry: MockConfigEntry, mock_device: MagicMock
) -> None:
    await _setup(hass, entry)
    assert entry.runtime_data.coordinator.update_interval == UPDATE_INTERVAL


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


async def test_refresh_task_belongs_to_the_entry(
    hass: HomeAssistant, entry: MockConfigEntry, mock_device: MagicMock
) -> None:
    """The catch-up refresh is tied to the entry, so unloading cancels it."""
    await _setup(hass, entry)
    coordinator = entry.runtime_data.coordinator
    coordinator.async_set_available(False)

    with (
        patch.object(
            entry,
            "async_create_background_task",
            wraps=entry.async_create_background_task,
        ) as create_task,
        patch.object(hass, "async_create_task", wraps=hass.async_create_task) as hass_task,
    ):
        coordinator.async_set_available(True)
        await hass.async_block_till_done(wait_background_tasks=True)

    create_task.assert_called_once()
    assert hass_task.call_count == 0


async def _remove(hass: HomeAssistant, data: dict) -> None:
    """Set up an entry with this extra data, then delete it."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, data={CONF_ADDRESS: ADDRESS, **data}
    )
    entry.add_to_hass(hass)
    await _setup(hass, entry)
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert not hass.config_entries.async_entries(DOMAIN)


async def test_remove_resets_a_bulb_set_up_here(
    hass: HomeAssistant, mock_device: MagicMock
) -> None:
    """The bulb goes back to blinking blue, and the link is released."""
    await _remove(hass, {CONF_SET_UP_HERE: True})
    mock_device.unbond.assert_awaited_once()
    assert mock_device.mock_calls[-1] == call.stop()


async def test_remove_leaves_other_bulbs_alone(
    hass: HomeAssistant, mock_device: MagicMock
) -> None:
    """A bulb set up with the Lepro app must keep working there."""
    await _remove(hass, {})
    mock_device.unbond.assert_not_called()


async def test_remove_unreachable_bulb(
    hass: HomeAssistant, mock_device: MagicMock, caplog: pytest.LogCaptureFixture
) -> None:
    """The entry is removed anyway, and the log says how to reset the bulb."""
    mock_device.unbond.side_effect = LeproConnectionError("boom")
    await _remove(hass, {CONF_SET_UP_HERE: True})
    assert "until it blinks blue" in caplog.text


@pytest.mark.parametrize("then_set_up_elsewhere", [False, True])
async def test_bulb_reset_by_hand_is_no_longer_ours(
    hass: HomeAssistant, mock_device: MagicMock, then_set_up_elsewhere: bool
) -> None:
    """Reset at the switch, maybe moved to the Lepro app: removal leaves it."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=ADDRESS,
        data={CONF_ADDRESS: ADDRESS, CONF_SET_UP_HERE: True},
    )
    entry.add_to_hass(hass)
    await _setup(hass, entry)
    assert entry.data[CONF_SET_UP_HERE]

    new = copy(LEPRO_SERVICE_INFO)
    new.manufacturer_data = NEW_BULB_DATA
    inject_bluetooth_service_info(hass, new)
    await hass.async_block_till_done()
    assert entry.data == {CONF_ADDRESS: ADDRESS}
    if then_set_up_elsewhere:
        inject_bluetooth_service_info(hass, LEPRO_SERVICE_INFO)
        await hass.async_block_till_done()

    await hass.config_entries.async_remove(entry.entry_id)
    mock_device.unbond.assert_not_called()


async def test_advertisement_from_before_the_setup_is_ignored(
    hass: HomeAssistant, mock_device: MagicMock
) -> None:
    """The config flow has just set the bulb up: the last one still says new."""
    new = copy(LEPRO_SERVICE_INFO)
    new.manufacturer_data = NEW_BULB_DATA
    inject_bluetooth_service_info(hass, new)
    await hass.async_block_till_done()
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=ADDRESS,
        data={CONF_ADDRESS: ADDRESS, CONF_SET_UP_HERE: True},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.data[CONF_SET_UP_HERE]
