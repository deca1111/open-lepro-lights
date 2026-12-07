"""Config flow of the lepro_ble integration: discovery, user step, identify."""

from __future__ import annotations

from collections.abc import Generator
from unittest.mock import MagicMock, patch

from bleak.backends.device import BLEDevice
from bleak.backends.scanner import AdvertisementData
from lepro_ble import LeproConnectionError
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lepro_ble.const import DOMAIN
from homeassistant.components.bluetooth import (
    MONOTONIC_TIME,
    BluetoothServiceInfoBleak,
)
from homeassistant.config_entries import SOURCE_BLUETOOTH, SOURCE_USER
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from . import ADDRESS

OTHER_ADDRESS = "FC:E8:C0:AA:BB:CC"


def _service_info(
    address: str = ADDRESS, name: str = "LP"
) -> BluetoothServiceInfoBleak:
    """An advertisement as the Bluetooth manager hands it to a flow."""
    return BluetoothServiceInfoBleak(
        name=name,
        address=address,
        rssi=-60,
        manufacturer_data={},
        service_data={},
        service_uuids=[],
        source="local",
        device=BLEDevice(address, name, {}),
        advertisement=AdvertisementData(
            local_name=name,
            manufacturer_data={},
            service_data={},
            service_uuids=[],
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
    assert result["menu_options"] == ["identify", "add"]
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
    """Added bulbs, foreign devices and other flows' bulbs are not listed."""
    third = "FC:E8:C0:00:00:01"
    fourth = "FC:E8:C0:00:00:02"
    discovered += [
        _service_info(ADDRESS),  # already added
        _service_info(OTHER_ADDRESS),  # free
        _service_info("11:22:33:44:55:66", name="Other"),  # not a Lepro bulb
        _service_info(third),  # being added in another flow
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
    assert sorted(options) == sorted([OTHER_ADDRESS, fourth])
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
