"""Config flow of the Open Lepro Lights integration.

Discovery only proposes a bulb: the user confirms it, and can blink it first
to know which one it is (neighbours' bulbs are visible too).

A new or reset bulb (blinking blue) is set up when the user adds it, so the
Lepro app is never needed. A bulb that is already set up is left as it is,
unless the user asks to take it over: it may be a neighbour's, so it blinks
and a warning is shown first.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from lepro_ble import (
    ADVERTISED_NAME,
    BLEAK_EXCEPTIONS,
    LeproCommandError,
    LeproDevice,
    LeproError,
    is_set_up,
)
import voluptuous as vol

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_ADDRESS

from .const import CONF_SET_UP_HERE, DOMAIN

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
        # The user confirmed that this new bulb is to be set up.
        self._new_bulb_confirmed = False
        # A bond was tried and its result is unknown (no reply).
        self._bond_unconfirmed = False
        self._take_over_task: asyncio.Task[str | None] | None = None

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
        for info in bluetooth.async_discovered_service_info(self.hass, True):
            address = info.address.upper()
            # Bulbs waiting under "Discovered" are listed too.
            if info.name != ADVERTISED_NAME or address in current_ids:
                continue
            self._discovered_devices[address] = info

        if not self._discovered_devices:
            if not bluetooth.async_scanner_count(self.hass, connectable=True):
                return self.async_abort(reason="no_bluetooth")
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

    def _bulb_is_set_up(self) -> bool | None:
        """What the bulb's latest advertisement says (None: nothing)."""
        assert self._discovery_info is not None
        info = (
            bluetooth.async_last_service_info(
                self.hass, self._discovery_info.address, connectable=True
            )
            or self._discovery_info
        )
        return is_set_up(info.manufacturer_data)

    def _is_new_bulb(self) -> bool:
        """Whether the bulb waits to be set up."""
        return self._bulb_is_set_up() is False

    async def async_step_bluetooth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Blink the bulb to recognise it, or add it."""
        assert self._discovery_info is not None
        if self._is_new_bulb():
            return await self.async_step_new_bulb()
        address = self._discovery_info.address.upper()
        placeholders = {"name": bulb_title(address), "address": address}
        self.context["title_placeholders"] = placeholders
        return self.async_show_menu(
            step_id="bluetooth_confirm",
            menu_options=["identify", "add", "take_over"]
            if self._bulb_is_set_up()
            else ["identify", "add"],
            description_placeholders=placeholders,
        )

    async def async_step_new_bulb(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm a new bulb. No blink here: it already blinks blue."""
        assert self._discovery_info is not None
        if user_input is not None:
            self._new_bulb_confirmed = True
            return await self.async_step_add()
        address = self._discovery_info.address.upper()
        placeholders = {"name": bulb_title(address), "address": address}
        self.context["title_placeholders"] = placeholders
        return self.async_show_form(
            step_id="new_bulb", description_placeholders=placeholders
        )

    async def async_step_identify(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Blink the bulb, then show the menu again."""
        if not await self._async_blink():
            return await self.async_step_identify_failed()
        return await self.async_step_bluetooth_confirm()

    async def async_step_take_over(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Blink the bulb, then warn: whoever uses it now will lose it."""
        if not await self._async_blink():
            return await self.async_step_identify_failed()
        assert self._discovery_info is not None
        address = self._discovery_info.address.upper()
        return self.async_show_menu(
            step_id="take_over",
            menu_options=["take_over_confirm", "take_over", "bluetooth_confirm"],
            description_placeholders={
                "name": bulb_title(address),
                "address": address,
            },
        )

    async def async_step_take_over_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Unpair the bulb from what set it up, then set it up here."""
        assert self._discovery_info is not None
        address = self._discovery_info.address.upper()
        if self._take_over_task is None:
            await self.async_set_unique_id(address, raise_on_progress=False)
            self._abort_if_unique_id_configured()
            self._take_over_task = self.hass.async_create_task(
                self._async_set_up_bulb(address, take_over=True)
            )
        if not self._take_over_task.done():
            return self.async_show_progress(
                step_id="take_over_confirm",
                progress_action="take_over",
                description_placeholders={
                    "name": bulb_title(address),
                    "address": address,
                },
                progress_task=self._take_over_task,
            )
        return self.async_show_progress_done(next_step_id="take_over_done")

    async def async_step_take_over_done(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add the bulb, or say what went wrong."""
        assert self._discovery_info is not None and self._take_over_task is not None
        address = self._discovery_info.address.upper()
        error = self._take_over_task.result()
        self._take_over_task = None
        if error:
            return await self.async_step_setup_failed(error=error)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=bulb_title(address),
            data={CONF_ADDRESS: address, CONF_SET_UP_HERE: True},
        )

    async def _async_blink(self) -> bool:
        """Blink the bulb. False if it did not answer."""
        assert self._discovery_info is not None
        address = self._discovery_info.address.upper()
        ble_device = bluetooth.async_ble_device_from_address(
            self.hass, address, connectable=True
        )
        if ble_device is None:
            return False

        device = LeproDevice(ble_device)
        try:
            await device.identify()
        except (LeproError, *BLEAK_EXCEPTIONS) as err:
            _LOGGER.debug("Could not blink %s: %s", address, err)
            return False
        finally:
            # Never keep the connection: the entry's own device will use it.
            await device.stop()
        return True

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

    async def _async_set_up_bulb(
        self, address: str, *, take_over: bool = False
    ) -> str | None:
        """Bond a new bulb, or one to unpair first (about 20 s).

        Returns the error, or None if the bulb is ready.
        """
        ble_device = bluetooth.async_ble_device_from_address(
            self.hass, address, connectable=True
        )
        if ble_device is None:
            return "cannot_connect"
        device = LeproDevice(ble_device)
        try:
            if take_over:
                await device.rebond()
            else:
                await device.bond()
        except LeproCommandError as err:
            _LOGGER.debug("%s refused to be set up: %s", address, err)
            return "setup_rejected"
        except (LeproError, *BLEAK_EXCEPTIONS) as err:
            _LOGGER.debug("Could not set up %s: %s", address, err)
            self._bond_unconfirmed = not take_over
            return "cannot_connect"
        finally:
            await device.stop()
        return None

    async def async_step_setup_failed(
        self, user_input: dict[str, Any] | None = None, error: str = "cannot_connect"
    ) -> ConfigFlowResult:
        """Report that the new bulb could not be set up, then try again."""
        assert self._discovery_info is not None
        if user_input is not None:
            return await self.async_step_bluetooth_confirm()
        address = self._discovery_info.address.upper()
        return self.async_show_form(
            step_id="setup_failed",
            errors={"base": error},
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
        data: dict[str, Any] = {CONF_ADDRESS: address}
        if self._is_new_bulb():
            if not self._new_bulb_confirmed:  # reset while the menu was open
                return await self.async_step_new_bulb()
            if error := await self._async_set_up_bulb(address):
                return await self.async_step_setup_failed(error=error)
            data[CONF_SET_UP_HERE] = True
        elif self._bond_unconfirmed:
            # Set up now: the bond had worked, only its reply was lost.
            data[CONF_SET_UP_HERE] = True
        return self.async_create_entry(title=bulb_title(address), data=data)
