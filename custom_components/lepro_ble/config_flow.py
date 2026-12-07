"""Config flow of the Open Lepro Lights integration.

Discovery only proposes a bulb: the user confirms it, and can blink it first
to know which one it is (neighbours' bulbs are visible too).
"""

from __future__ import annotations

import logging
from typing import Any

from lepro_ble import BLEAK_EXCEPTIONS, LeproDevice, LeproError
import voluptuous as vol

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_ADDRESS

from .const import DOMAIN, LOCAL_NAME

_LOGGER = logging.getLogger(__name__)


def bulb_title(address: str) -> str:
    """Name of a bulb, e.g. "Lepro 6D:16": the end of its address."""
    return f"Lepro {address.upper()[-5:]}"


class LeproConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a Lepro bulb."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the config flow."""
        self._discovery_info: bluetooth.BluetoothServiceInfoBleak | None = None
        self._discovered_devices: dict[str, bluetooth.BluetoothServiceInfoBleak] = {}

    async def async_step_bluetooth(
        self, discovery_info: bluetooth.BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        """Handle a discovered bulb: propose it, never add it by itself."""
        await self.async_set_unique_id(discovery_info.address.upper())
        self._abort_if_unique_id_configured()
        self._discovery_info = discovery_info
        return await self.async_step_bluetooth_confirm()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user pick one of the bulbs that are not added yet."""
        if user_input is not None:
            address = user_input[CONF_ADDRESS]
            self._discovery_info = self._discovered_devices[address]
            await self.async_set_unique_id(address, raise_on_progress=False)
            self._abort_if_unique_id_configured()
            return await self.async_step_bluetooth_confirm()

        current_ids = self._async_current_ids(include_ignore=False)
        in_progress = {
            flow["context"].get("unique_id")
            for flow in self._async_in_progress(include_uninitialized=True)
        }
        for info in bluetooth.async_discovered_service_info(self.hass, True):
            address = info.address.upper()
            if (
                info.name != LOCAL_NAME
                or address in current_ids
                or address in in_progress
            ):
                continue
            self._discovered_devices[address] = info

        if not self._discovered_devices:
            return self.async_abort(reason="no_devices_found")

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ADDRESS): vol.In(
                        {
                            address: f"{bulb_title(address)} ({address})"
                            for address in self._discovered_devices
                        }
                    )
                }
            ),
        )

    async def async_step_bluetooth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Blink the bulb to recognise it, or add it."""
        assert self._discovery_info is not None
        address = self._discovery_info.address.upper()
        placeholders = {"name": bulb_title(address), "address": address}
        self.context["title_placeholders"] = placeholders
        return self.async_show_menu(
            step_id="bluetooth_confirm",
            menu_options=["identify", "add"],
            description_placeholders=placeholders,
        )

    async def async_step_identify(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Blink the bulb, then show the menu again."""
        assert self._discovery_info is not None
        address = self._discovery_info.address.upper()
        ble_device = bluetooth.async_ble_device_from_address(
            self.hass, address, connectable=True
        )
        if ble_device is None:
            return await self.async_step_identify_failed()

        device = LeproDevice(ble_device)
        try:
            await device.identify()
        except (LeproError, *BLEAK_EXCEPTIONS) as err:
            _LOGGER.debug("Could not blink %s: %s", address, err)
            return await self.async_step_identify_failed()
        finally:
            # Never keep the connection: the entry's own device will use it.
            await device.stop()
        return await self.async_step_bluetooth_confirm()

    async def async_step_identify_failed(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Report that the bulb did not answer (a menu cannot carry errors)."""
        assert self._discovery_info is not None
        if user_input is not None:
            return await self.async_step_bluetooth_confirm()
        address = self._discovery_info.address.upper()
        return self.async_show_form(
            step_id="identify_failed",
            errors={"base": "cannot_connect"},
            description_placeholders={
                "name": bulb_title(address),
                "address": address,
            },
        )

    async def async_step_add(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Create the entry for the confirmed bulb."""
        assert self._discovery_info is not None
        address = self._discovery_info.address.upper()
        await self.async_set_unique_id(address, raise_on_progress=False)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=bulb_title(address), data={CONF_ADDRESS: address}
        )
