"""Config flow of the lepro_ble integration: discovery, user step, identify."""

from __future__ import annotations

import asyncio
from collections.abc import Generator
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from bleak.backends.device import BLEDevice
from bleak.backends.scanner import AdvertisementData
from lepro_ble import LeproCommandError, LeproConnectionError
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lepro_ble.const import CONF_SET_UP_HERE, DOMAIN
from homeassistant.components.bluetooth import (
    MONOTONIC_TIME,
    BluetoothServiceInfoBleak,
)
from homeassistant.components.bluetooth.match import IntegrationMatcher
from homeassistant.config_entries import SOURCE_BLUETOOTH, SOURCE_USER
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.loader import async_get_bluetooth

from . import (
    ADDRESS,
    ADVERTISED_UUID,
    NEW_BULB_DATA,
    SET_UP_DATA,
)

OTHER_ADDRESS = "FC:E8:C0:AA:BB:CC"


def _service_info(
    address: str = ADDRESS,
    name: str = "LP",
    manufacturer_data: dict[int, bytes] = SET_UP_DATA,
) -> BluetoothServiceInfoBleak:
    """An advertisement as the Bluetooth manager hands it to a flow."""
    return BluetoothServiceInfoBleak(
        name=name,
        address=address,
        rssi=-60,
        manufacturer_data=manufacturer_data,
        service_data={},
        service_uuids=[ADVERTISED_UUID],
        source="local",
        device=BLEDevice(address, name, {}),
        advertisement=AdvertisementData(
            local_name=name,
            manufacturer_data=manufacturer_data,
            service_data={},
            service_uuids=[ADVERTISED_UUID],
            tx_power=None,
            rssi=-60,
            platform_data=(),
        ),
        connectable=True,
        time=MONOTONIC_TIME(),
        tx_power=None,
    )


@pytest.fixture
def mock_device() -> Generator[MagicMock]:
    """Replace LeproDevice where the config flow uses it: no real Bluetooth."""
    with patch(
        "custom_components.lepro_ble.config_flow.LeproDevice", autospec=True
    ) as device_class:
        yield device_class.return_value


@pytest.fixture
def known_ble_device() -> Generator[None]:
    """The Bluetooth manager knows a connectable device for every address."""
    with patch(
        "custom_components.lepro_ble.config_flow.bluetooth.async_ble_device_from_address",
        side_effect=lambda hass, address, connectable=True: BLEDevice(
            address, "LP", {}
        ),
    ):
        yield


@pytest.fixture
def discovered() -> Generator[list[BluetoothServiceInfoBleak]]:
    """What the user step sees as discovered; tests fill the list."""
    services: list[BluetoothServiceInfoBleak] = []
    with patch(
        "custom_components.lepro_ble.config_flow.bluetooth.async_discovered_service_info",
        return_value=services,
    ):
        yield services


async def _start_discovery(hass: HomeAssistant, info=None):
    return await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_BLUETOOTH},
        data=info or _service_info(),
    )


async def test_discovery_add(hass: HomeAssistant, mock_device: MagicMock) -> None:
    """Discovery only proposes: nothing is created until the user adds."""
    result = await _start_discovery(hass)
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "bluetooth_confirm"
    assert result["menu_options"] == ["identify", "add", "take_over"]
    assert result["description_placeholders"]["address"] == ADDRESS
    assert not hass.config_entries.async_entries(DOMAIN)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "add"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Lepro 6D:16"
    assert result["data"] == {CONF_ADDRESS: ADDRESS}
    assert result["result"].unique_id == ADDRESS
    mock_device.identify.assert_not_called()


async def test_discovery_identify_then_add(
    hass: HomeAssistant, mock_device: MagicMock, known_ble_device: None
) -> None:
    """Blinking shows the menu again, and always releases the connection."""
    result = await _start_discovery(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "identify"}
    )
    mock_device.identify.assert_awaited_once()
    mock_device.stop.assert_awaited_once()
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "bluetooth_confirm"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "add"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_ADDRESS: ADDRESS}


async def test_identify_failure_shows_error(
    hass: HomeAssistant, mock_device: MagicMock, known_ble_device: None
) -> None:
    """A failed blink reports cannot_connect and lets the user go on."""
    mock_device.identify.side_effect = LeproConnectionError("boom")
    result = await _start_discovery(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "identify"}
    )
    mock_device.stop.assert_awaited_once()
    assert result["errors"] == {"base": "cannot_connect"}
    assert result["step_id"] == "identify_failed"

    # Any submit goes back to the confirm menu, where Add still works.
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "bluetooth_confirm"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "add"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_identify_bulb_out_of_range(
    hass: HomeAssistant, mock_device: MagicMock
) -> None:
    """No connectable device known (no known_ble_device fixture)."""
    result = await _start_discovery(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "identify"}
    )
    assert result["errors"] == {"base": "cannot_connect"}
    mock_device.identify.assert_not_called()


async def test_already_configured_aborts(hass: HomeAssistant) -> None:
    """A bulb already added is not proposed again (Review Focus 5)."""
    MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, data={CONF_ADDRESS: ADDRESS}
    ).add_to_hass(hass)
    result = await _start_discovery(hass)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_already_in_progress_aborts(hass: HomeAssistant) -> None:
    """The same bulb discovered twice opens one flow only."""
    await _start_discovery(hass)
    result = await _start_discovery(hass)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_in_progress"


async def test_user_lists_only_unconfigured(
    hass: HomeAssistant,
    mock_device: MagicMock,
    discovered: list[BluetoothServiceInfoBleak],
) -> None:
    """Added bulbs and foreign devices are not listed."""
    third = "FC:E8:C0:00:00:01"
    fourth = "FC:E8:C0:00:00:02"
    discovered += [
        _service_info(ADDRESS),  # already added
        _service_info(OTHER_ADDRESS),  # free
        _service_info("11:22:33:44:55:66", name="Other"),  # not a Lepro bulb
        _service_info(third),  # waiting under "Discovered"
        _service_info(fourth),  # free
    ]
    MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, data={CONF_ADDRESS: ADDRESS}
    ).add_to_hass(hass)
    await _start_discovery(hass, _service_info(third))

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    options = result["data_schema"].schema[CONF_ADDRESS].container
    assert sorted(options) == sorted([OTHER_ADDRESS, third, fourth])
    # Same name as the entry title it will get.
    assert options[OTHER_ADDRESS] == f"Lepro BB:CC ({OTHER_ADDRESS})"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: OTHER_ADDRESS}
    )
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "bluetooth_confirm"
    assert result["description_placeholders"]["address"] == OTHER_ADDRESS

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "add"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Lepro BB:CC"
    assert result["data"] == {CONF_ADDRESS: OTHER_ADDRESS}


async def test_user_without_bluetooth_aborts(
    hass: HomeAssistant, discovered: list[BluetoothServiceInfoBleak]
) -> None:
    """No adapter and no proxy: resetting the bulb would not help."""
    with patch(
        "custom_components.lepro_ble.config_flow.bluetooth.async_scanner_count",
        return_value=0,
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_bluetooth"


async def test_user_no_devices_aborts(
    hass: HomeAssistant, discovered: list[BluetoothServiceInfoBleak]
) -> None:
    """Nothing to add: say so instead of showing an empty list."""
    discovered.append(_service_info(ADDRESS))
    MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, data={CONF_ADDRESS: ADDRESS}
    ).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_devices_found"


async def _discover_new_bulb(hass: HomeAssistant):
    return await _start_discovery(hass, _service_info(manufacturer_data=NEW_BULB_DATA))


async def test_new_bulb_is_bonded_when_added(
    hass: HomeAssistant, mock_device: MagicMock, known_ble_device: None
) -> None:
    """A bulb blinking blue is set up, but only once the user confirms."""
    result = await _discover_new_bulb(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "new_bulb"
    mock_device.bond.assert_not_called()

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_ADDRESS: ADDRESS, CONF_SET_UP_HERE: True}
    mock_device.bond.assert_awaited_once()
    mock_device.stop.assert_awaited()


@pytest.mark.parametrize("data", [SET_UP_DATA, {}, {0x504C: b"\x20"}])
async def test_other_bulbs_are_never_bonded(
    hass: HomeAssistant, mock_device: MagicMock, known_ble_device: None, data
) -> None:
    """Already set up, or not known to be new: added without a bond."""
    result = await _start_discovery(hass, _service_info(manufacturer_data=data))
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "add"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_ADDRESS: ADDRESS}
    mock_device.bond.assert_not_called()


@pytest.mark.parametrize(
    ("exception", "error"),
    [
        (LeproConnectionError("boom"), "cannot_connect"),
        (LeproCommandError("status 1"), "setup_rejected"),
    ],
)
async def test_new_bulb_failure_can_be_retried(
    hass: HomeAssistant,
    mock_device: MagicMock,
    known_ble_device: None,
    exception: Exception,
    error: str,
) -> None:
    """A failed setup creates nothing and lets the user try again."""
    mock_device.bond.side_effect = exception
    result = await _discover_new_bulb(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "setup_failed"
    assert result["errors"] == {"base": error}
    mock_device.stop.assert_awaited_once()
    assert not hass.config_entries.async_entries(DOMAIN)

    mock_device.bond.side_effect = None
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "new_bulb"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_new_bulb_out_of_range(
    hass: HomeAssistant, mock_device: MagicMock
) -> None:
    """No connectable device known: nothing is sent."""
    result = await _discover_new_bulb(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "setup_failed"
    mock_device.bond.assert_not_called()


@pytest.mark.parametrize(
    ("first", "latest", "bonds"),
    [(SET_UP_DATA, NEW_BULB_DATA, 1), (NEW_BULB_DATA, SET_UP_DATA, 0)],
)
async def test_latest_advertisement_decides(
    hass: HomeAssistant,
    mock_device: MagicMock,
    known_ble_device: None,
    first,
    latest,
    bonds: int,
) -> None:
    """The bulb was reset, or set up elsewhere, while the form was open."""
    result = await _start_discovery(hass, _service_info(manufacturer_data=first))
    with patch(
        "custom_components.lepro_ble.config_flow.bluetooth.async_last_service_info",
        return_value=_service_info(manufacturer_data=latest),
    ):
        choice = {"next_step_id": "add"} if first is SET_UP_DATA else {}
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], choice
        )
        if bonds:  # never without the new bulb's own confirmation
            assert result["step_id"] == "new_bulb"
            mock_device.bond.assert_not_called()
            result = await hass.config_entries.flow.async_configure(
                result["flow_id"], {}
            )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_device.bond.await_count == bonds


@pytest.mark.parametrize(
    ("changes", "matches"),
    [
        ({}, True),
        ({"manufacturer_data": NEW_BULB_DATA}, True),
        ({"name": "LP2"}, False),
        ({"service_uuids": []}, False),
    ],
)
async def test_manifest_matcher(hass: HomeAssistant, changes, matches: bool) -> None:
    """Home Assistant recognises the real advertisements, and only those."""
    matcher = IntegrationMatcher(await async_get_bluetooth(hass))
    matcher.async_setup()
    info = _service_info()
    for name, value in changes.items():
        setattr(info, name, value)
    assert (DOMAIN in matcher.match_domains(info)) is matches


async def test_lost_bond_reply_still_counts(
    hass: HomeAssistant, mock_device: MagicMock, known_ble_device: None
) -> None:
    """No reply, but the bulb then says it is set up: it was set up here."""
    mock_device.bond.side_effect = LeproConnectionError("no reply")
    result = await _discover_new_bulb(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "setup_failed"
    with patch(
        "custom_components.lepro_ble.config_flow.bluetooth.async_last_service_info",
        return_value=_service_info(),
    ):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
        assert result["type"] is FlowResultType.MENU
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"next_step_id": "add"}
        )
    assert result["data"] == {CONF_ADDRESS: ADDRESS, CONF_SET_UP_HERE: True}
    mock_device.bond.assert_awaited_once()


async def _choose(hass: HomeAssistant, result, step: str):
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": step}
    )


async def _take_over(hass: HomeAssistant, result, device: MagicMock, error=None):
    """Confirm, wait behind the progress screen, return the last step."""
    restarted = asyncio.Event()

    async def rebond() -> None:
        await restarted.wait()
        if error:
            raise error

    device.rebond.side_effect = rebond
    result = await _choose(hass, result, "take_over_confirm")
    assert result["type"] is FlowResultType.SHOW_PROGRESS
    assert result["progress_action"] == "take_over"
    restarted.set()
    await asyncio.sleep(0)
    return await hass.config_entries.flow.async_configure(result["flow_id"])


async def test_take_over_blinks_and_warns_first(
    hass: HomeAssistant, mock_device: MagicMock, known_ble_device: None
) -> None:
    """A bulb set up elsewhere is only unpaired after the warning."""
    result = await _choose(hass, await _start_discovery(hass), "take_over")
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "take_over"
    mock_device.identify.assert_awaited_once()
    mock_device.rebond.assert_not_called()

    result = await _take_over(hass, result, mock_device)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_ADDRESS: ADDRESS, CONF_SET_UP_HERE: True}
    names = [c[0] for c in mock_device.mock_calls]
    assert names == ["identify", "stop", "rebond", "stop"]


async def test_take_over_can_be_refused(
    hass: HomeAssistant, mock_device: MagicMock, known_ble_device: None
) -> None:
    """Back to the menu: the bulb is left as it was."""
    result = await _choose(hass, await _start_discovery(hass), "take_over")
    result = await _choose(hass, result, "bluetooth_confirm")
    assert result["step_id"] == "bluetooth_confirm"
    mock_device.rebond.assert_not_called()


async def test_take_over_needs_the_blink(
    hass: HomeAssistant, mock_device: MagicMock, known_ble_device: None
) -> None:
    """Not recognised by its blink: the warning screen is not reached."""
    mock_device.identify.side_effect = LeproConnectionError("boom")
    result = await _choose(hass, await _start_discovery(hass), "take_over")
    assert result["step_id"] == "identify_failed"


async def test_take_over_failure(
    hass: HomeAssistant, mock_device: MagicMock, known_ble_device: None
) -> None:
    """Nothing is added, and the user is told."""
    result = await _choose(hass, await _start_discovery(hass), "take_over")
    result = await _take_over(hass, result, mock_device, LeproConnectionError("boom"))
    assert result["step_id"] == "setup_failed"
    assert not hass.config_entries.async_entries(DOMAIN)
    mock_device.stop.assert_awaited()


@pytest.mark.parametrize("lang", ["strings", "translations/en", "translations/fr"])
def test_every_step_has_its_texts(lang: str) -> None:
    """Each screen and each button is translated."""
    base = Path(__file__).parents[2] / "custom_components/lepro_ble"
    config = json.loads((base / f"{lang}.json").read_text("utf-8"))["config"]
    steps = config["step"]
    assert set(steps["bluetooth_confirm"]["menu_options"]) == {
        "identify", "add", "take_over",
    }  # fmt: skip
    assert set(steps["take_over"]["menu_options"]) == {
        "take_over_confirm", "take_over", "bluetooth_confirm",
    }  # fmt: skip
    assert {"user", "new_bulb", "identify_failed", "setup_failed"} <= set(steps)
    assert {"cannot_connect", "setup_rejected"} <= set(config["error"])
    assert set(config["progress"]) == {"take_over"}
    assert {"no_bluetooth", "no_devices_found"} <= set(config["abort"])
