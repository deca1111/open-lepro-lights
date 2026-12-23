"""The light entity of the lepro_ble integration."""

from __future__ import annotations

from collections.abc import Callable, Generator
from dataclasses import replace
from datetime import timedelta
from unittest.mock import MagicMock, patch

from bleak.exc import BleakError
from lepro_ble import LeproCommandError, LeproConnectionError, LeproState
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.lepro_ble.const import (
    DOMAIN,
    MAX_KELVIN,
    MIN_KELVIN,
    UNREACHABLE_UPDATE_INTERVAL,
    UPDATE_INTERVAL,
)
from custom_components.lepro_ble.light import (
    dev_to_ha_brightness,
    dev_to_kelvin,
    ha_to_dev_brightness,
    kelvin_to_dev,
)
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_MODE,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_HS_COLOR,
    ATTR_MAX_COLOR_TEMP_KELVIN,
    ATTR_MIN_COLOR_TEMP_KELVIN,
    ATTR_SUPPORTED_COLOR_MODES,
    ColorMode,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    ATTR_ENTITY_ID,
    CONF_ADDRESS,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import (
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)
from homeassistant.util import dt as dt_util

from tests.conftest import fire_unavailable_check, inject_bluetooth_service_info

from . import ADDRESS, LEPRO_SERVICE_INFO

ENTITY_ID = "light.lp"  # the entry title is the advertised name


@pytest.fixture
def initial_state() -> LeproState:
    """State the bulb reports at the first poll."""
    return LeproState(on=True, colour=False, bright=600, temp=200)


@pytest.fixture
def mock_device(initial_state: LeproState) -> Generator[MagicMock]:
    """A fake bulb: commands update its state and fire the callbacks, as the
    real device does after an ACKed set."""
    with patch(
        "custom_components.lepro_ble.LeproDevice", autospec=True
    ) as device_class:
        device = device_class.return_value
        callbacks: list[Callable[[LeproState], None]] = []

        def register(cb: Callable[[LeproState], None]) -> Callable[[], None]:
            callbacks.append(cb)
            return lambda: callbacks.remove(cb)

        def apply(**changes: object) -> None:
            device.state = replace(device.state, **changes)
            for cb in list(callbacks):
                cb(device.state)

        async def turn_on() -> None:
            apply(on=True)

        async def turn_off() -> None:
            apply(on=False)

        async def set_white(bright: int, temp: int) -> None:
            device.state_known = True
            apply(on=True, colour=False, bright=bright, temp=temp)

        async def set_colour(hue: int, sat: int, val: int) -> None:
            device.state_known = True
            apply(on=True, colour=True, hue=hue, sat=sat, val=val)

        async def update() -> LeproState:
            device.state_known = True
            return device.state

        device.address = ADDRESS
        device.state = initial_state
        device.state_known = True
        device.firmware_version = "1.2.3"
        device.device_info_raw = None
        device.register_callback.side_effect = register
        device.turn_on.side_effect = turn_on
        device.turn_off.side_effect = turn_off
        device.set_white.side_effect = set_white
        device.set_colour.side_effect = set_colour
        device.update.side_effect = update
        yield device


async def _setup_entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, data={CONF_ADDRESS: ADDRESS}, title="LP"
    )
    entry.add_to_hass(hass)
    inject_bluetooth_service_info(hass, LEPRO_SERVICE_INFO)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry


@pytest.fixture
async def entry(
    hass: HomeAssistant, mock_device: MagicMock
) -> MockConfigEntry:
    """A loaded config entry."""
    return await _setup_entry(hass)


async def _call(hass: HomeAssistant, service: str, **data: object) -> None:
    await hass.services.async_call(
        "light", service, {ATTR_ENTITY_ID: ENTITY_ID, **data}, blocking=True
    )


def test_mapping_bounds() -> None:
    assert ha_to_dev_brightness(1) == 10
    assert ha_to_dev_brightness(255) == 1000
    assert kelvin_to_dev(MIN_KELVIN) == 0
    assert kelvin_to_dev(MAX_KELVIN) == 1000
    assert dev_to_ha_brightness(10) == 1
    assert dev_to_ha_brightness(1000) == 255
    assert dev_to_kelvin(0) == MIN_KELVIN
    assert dev_to_kelvin(1000) == MAX_KELVIN


def test_mapping_clamps() -> None:
    assert ha_to_dev_brightness(0) == 10
    assert ha_to_dev_brightness(300) == 1000
    assert kelvin_to_dev(2000) == 0
    assert kelvin_to_dev(9000) == 1000
    assert dev_to_ha_brightness(0) == 1
    assert dev_to_kelvin(2000) == MAX_KELVIN


def test_mapping_round_trips() -> None:
    for b in range(1, 256):
        assert abs(dev_to_ha_brightness(ha_to_dev_brightness(b)) - b) <= 1
    for t in range(1001):
        assert abs(kelvin_to_dev(dev_to_kelvin(t)) - t) <= 1
    # 3800 K over 1000 steps: a Kelvin value rounds to the nearest step (3.8 K).
    for k in range(MIN_KELVIN, MAX_KELVIN + 1):
        assert abs(dev_to_kelvin(kelvin_to_dev(k)) - k) <= 2


async def test_entity_and_device(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.state == STATE_ON
    assert state.attributes[ATTR_COLOR_MODE] == ColorMode.COLOR_TEMP
    assert set(state.attributes[ATTR_SUPPORTED_COLOR_MODES]) == {
        ColorMode.COLOR_TEMP,
        ColorMode.HS,
    }
    assert state.attributes[ATTR_MIN_COLOR_TEMP_KELVIN] == 2700
    assert state.attributes[ATTR_MAX_COLOR_TEMP_KELVIN] == 6500
    assert state.attributes[ATTR_BRIGHTNESS] == dev_to_ha_brightness(600)
    assert state.attributes[ATTR_COLOR_TEMP_KELVIN] == dev_to_kelvin(200)

    registry_entry = er.async_get(hass).async_get(ENTITY_ID)
    assert registry_entry is not None
    assert registry_entry.unique_id == ADDRESS
    device = dr.async_get(hass).async_get(registry_entry.device_id)
    assert device is not None
    assert device.manufacturer == "Lepro"
    assert device.name == "LP"
    assert device.sw_version == "1.2.3"
    assert (dr.CONNECTION_BLUETOOTH, ADDRESS) in device.connections


async def test_colour_state(
    hass: HomeAssistant, entry: MockConfigEntry, mock_device: MagicMock
) -> None:
    await _call(hass, SERVICE_TURN_ON, **{ATTR_HS_COLOR: (120, 50)})
    state = hass.states.get(ENTITY_ID)
    assert state.attributes[ATTR_COLOR_MODE] == ColorMode.HS
    assert state.attributes[ATTR_HS_COLOR] == (120, 50)


async def test_turn_on_plain(
    hass: HomeAssistant, entry: MockConfigEntry, mock_device: MagicMock
) -> None:
    mock_device.state = replace(mock_device.state, on=False)
    await entry.runtime_data.coordinator.async_refresh()
    assert hass.states.get(ENTITY_ID).state == STATE_OFF

    await _call(hass, SERVICE_TURN_ON)

    mock_device.turn_on.assert_awaited_once_with()
    assert hass.states.get(ENTITY_ID).state == STATE_ON


async def test_turn_on_kelvin(
    hass: HomeAssistant, entry: MockConfigEntry, mock_device: MagicMock
) -> None:
    await _call(hass, SERVICE_TURN_ON, **{ATTR_COLOR_TEMP_KELVIN: 4600})

    mock_device.set_white.assert_awaited_once_with(600, 500)
    mock_device.set_colour.assert_not_awaited()
    assert hass.states.get(ENTITY_ID).attributes[ATTR_COLOR_TEMP_KELVIN] == 4600


async def test_turn_on_kelvin_with_brightness(
    hass: HomeAssistant, entry: MockConfigEntry, mock_device: MagicMock
) -> None:
    await _call(
        hass, SERVICE_TURN_ON, **{ATTR_COLOR_TEMP_KELVIN: 2700, ATTR_BRIGHTNESS: 255}
    )

    mock_device.set_white.assert_awaited_once_with(1000, 0)


async def test_turn_on_hs(
    hass: HomeAssistant, entry: MockConfigEntry, mock_device: MagicMock
) -> None:
    await _call(hass, SERVICE_TURN_ON, **{ATTR_HS_COLOR: (225, 100), ATTR_BRIGHTNESS: 255})

    mock_device.set_colour.assert_awaited_once_with(225, 1000, 1000)


async def test_turn_on_hs_keeps_current_value(
    hass: HomeAssistant, entry: MockConfigEntry, mock_device: MagicMock
) -> None:
    mock_device.state = replace(mock_device.state, val=400)
    await entry.runtime_data.coordinator.async_refresh()

    await _call(hass, SERVICE_TURN_ON, **{ATTR_HS_COLOR: (10, 33)})

    mock_device.set_colour.assert_awaited_once_with(10, 330, 400)


@pytest.mark.parametrize("on", [True, False])
async def test_brightness_only_in_colour_mode(
    hass: HomeAssistant, entry: MockConfigEntry, mock_device: MagicMock, on: bool
) -> None:
    """Review focus 4: stays in colour mode, V changes, the bulb powers on."""
    mock_device.state = LeproState(
        on=on, colour=True, hue=200, sat=700, val=1000, bright=600, temp=200
    )
    await entry.runtime_data.coordinator.async_refresh()

    await _call(hass, SERVICE_TURN_ON, **{ATTR_BRIGHTNESS: 128})

    mock_device.set_colour.assert_awaited_once_with(200, 700, 505)
    mock_device.set_white.assert_not_awaited()
    state = hass.states.get(ENTITY_ID)
    assert state.state == STATE_ON
    assert state.attributes[ATTR_COLOR_MODE] == ColorMode.HS


async def test_brightness_only_in_white_mode(
    hass: HomeAssistant, entry: MockConfigEntry, mock_device: MagicMock
) -> None:
    await _call(hass, SERVICE_TURN_ON, **{ATTR_BRIGHTNESS: 255})

    mock_device.set_white.assert_awaited_once_with(1000, 200)


async def test_turn_off(
    hass: HomeAssistant, entry: MockConfigEntry, mock_device: MagicMock
) -> None:
    await _call(hass, SERVICE_TURN_OFF)

    mock_device.turn_off.assert_awaited_once_with()
    assert hass.states.get(ENTITY_ID).state == STATE_OFF


@pytest.mark.parametrize(
    "error", [LeproConnectionError("busy"), BleakError("out of slots")]
)
async def test_busy_bulb(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    mock_device: MagicMock,
    error: Exception,
) -> None:
    """Something else holds the bulb: say why, show unavailable, then recover."""
    issues = ir.async_get(hass)
    issue_id = f"unreachable_{ADDRESS}"
    poll = mock_device.update.side_effect
    mock_device.update.side_effect = error
    mock_device.set_white.side_effect = error

    with pytest.raises(HomeAssistantError, match="only one connection at a time"):
        await _call(hass, SERVICE_TURN_ON, **{ATTR_COLOR_TEMP_KELVIN: 4600})
    await hass.async_block_till_done(wait_background_tasks=True)

    assert hass.states.get(ENTITY_ID).state == STATE_UNAVAILABLE
    issue = issues.async_get_issue(DOMAIN, issue_id)
    assert issue.translation_key == "unreachable"
    assert issue.translation_placeholders == {"name": "LP"}
    coordinator = entry.runtime_data.coordinator
    assert coordinator.update_interval == UNREACHABLE_UPDATE_INTERVAL

    # Advertising is not enough: the bulb must answer.
    inject_bluetooth_service_info(hass, LEPRO_SERVICE_INFO)
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_ID).state == STATE_UNAVAILABLE

    # The app is closed: the next try works by itself.
    mock_device.update.side_effect = poll
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=45))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(ENTITY_ID).state == STATE_ON
    assert issues.async_get_issue(DOMAIN, issue_id) is None
    assert coordinator.update_interval == UPDATE_INTERVAL


async def test_removing_an_unreachable_bulb_clears_the_issue(
    hass: HomeAssistant, entry: MockConfigEntry, mock_device: MagicMock
) -> None:
    mock_device.update.side_effect = LeproConnectionError("busy")
    mock_device.turn_off.side_effect = LeproConnectionError("busy")
    with pytest.raises(HomeAssistantError):
        await _call(hass, SERVICE_TURN_OFF)
    issues = ir.async_get(hass)
    assert issues.async_get_issue(DOMAIN, f"unreachable_{ADDRESS}")

    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert issues.async_get_issue(DOMAIN, f"unreachable_{ADDRESS}") is None


async def test_unavailable_follows_advertisements(
    hass: HomeAssistant, entry: MockConfigEntry, mock_device: MagicMock
) -> None:
    fire_unavailable_check(hass)
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_ID).state == STATE_UNAVAILABLE

    polls = mock_device.update.await_count
    inject_bluetooth_service_info(hass, LEPRO_SERVICE_INFO)
    await hass.async_block_till_done()

    assert hass.states.get(ENTITY_ID).state == STATE_ON
    # The state catches up after the bulb comes back (e.g. a power cut).
    assert mock_device.update.await_count == polls + 1


async def test_refused_command_has_its_own_message(
    hass: HomeAssistant, entry: MockConfigEntry, mock_device: MagicMock
) -> None:
    """The bulb answered and refused: it is reachable."""
    mock_device.set_white.side_effect = LeproCommandError("rejected (status 3)")

    with pytest.raises(HomeAssistantError, match="refused") as exc:
        await _call(hass, SERVICE_TURN_ON, **{ATTR_COLOR_TEMP_KELVIN: 4600})

    assert "one connection" not in str(exc.value)
    assert hass.states.get(ENTITY_ID).state == STATE_ON


async def test_failed_first_poll_shows_unknown_not_off(
    hass: HomeAssistant, mock_device: MagicMock
) -> None:
    """The bulb may well be on: say unknown, not off, until it is read."""
    mock_device.state = LeproState()  # defaults: on=False
    mock_device.state_known = False
    mock_device.update.side_effect = LeproConnectionError("busy")

    entry = await _setup_entry(hass)

    state = hass.states.get(ENTITY_ID)
    assert state.state == STATE_UNKNOWN
    assert state.attributes.get(ATTR_BRIGHTNESS) is None
    assert state.attributes.get(ATTR_COLOR_TEMP_KELVIN) is None
    assert state.attributes.get(ATTR_HS_COLOR) is None

    # Once read, the real state shows.
    async def update() -> LeproState:
        mock_device.state_known = True
        mock_device.state = LeproState(on=True, bright=600, temp=200)
        return mock_device.state

    mock_device.update.side_effect = update
    await entry.runtime_data.coordinator.async_refresh()
    assert hass.states.get(ENTITY_ID).state == STATE_ON


async def test_toggle_unknown_state_turns_on(
    hass: HomeAssistant, mock_device: MagicMock
) -> None:
    mock_device.state = LeproState()
    mock_device.state_known = False
    mock_device.update.side_effect = LeproConnectionError("busy")
    await _setup_entry(hass)

    await _call(hass, "toggle")

    mock_device.turn_on.assert_awaited_once_with()
    mock_device.turn_off.assert_not_awaited()


async def test_firmware_version_learned_later(
    hass: HomeAssistant, mock_device: MagicMock
) -> None:
    """The first connection failed: sw_version is filled in when known."""
    mock_device.firmware_version = None
    entry = await _setup_entry(hass)
    registry = dr.async_get(hass)
    [device] = dr.async_entries_for_config_entry(registry, entry.entry_id)
    assert (dr.CONNECTION_BLUETOOTH, ADDRESS) in device.connections
    assert device.sw_version is None

    mock_device.firmware_version = "2.0.23"
    await _call(hass, SERVICE_TURN_ON)

    device = registry.async_get(device.id)
    assert device.sw_version == "2.0.23"
    assert entry.state is ConfigEntryState.LOADED
