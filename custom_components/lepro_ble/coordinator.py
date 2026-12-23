"""Polling coordinator of one Lepro bulb."""

from __future__ import annotations

from dataclasses import dataclass
import logging

from lepro_ble import BLEAK_EXCEPTIONS, LeproDevice, LeproError, LeproState

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import (
    DOMAIN,
    ONE_CONNECTION_URL,
    UNKNOWN_STATE_UPDATE_INTERVAL,
    UNREACHABLE_UPDATE_INTERVAL,
    UPDATE_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

type LeproConfigEntry = ConfigEntry[LeproData]


@dataclass
class LeproData:
    """Runtime data of a config entry."""

    device: LeproDevice
    coordinator: LeproCoordinator


class LeproCoordinator(DataUpdateCoordinator[LeproState]):
    """Poll the bulb now and then, and tell whether it can be controlled.

    A bulb takes one connection at a time, and the phone app may hold it. It
    is unavailable when its advertisements stop (`async_set_available`), or
    when a command could not reach it (`async_command_failed`): a repair issue
    then says why, and the bulb is polled every 30 s until it answers.
    A failed poll alone is transient: the last state is kept.
    While the state is still unknown (no successful read yet), the bulb is
    polled every minute instead of every 5 minutes.
    """

    config_entry: LeproConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: LeproConfigEntry, device: LeproDevice
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=device.address,
            update_interval=UPDATE_INTERVAL,
        )
        self.device = device
        # Setup only runs once the bulb has been seen advertising.
        self._advertising = True
        # False from a command that could not reach the bulb to its next answer.
        self._reachable = True
        self._issue_id = f"unreachable_{device.address}"
        # Firmware version written to the device registry (None: not yet).
        self._sw_version: str | None = None

    @property
    def available(self) -> bool:
        """Whether the bulb is still advertising, and answers commands."""
        return self._advertising and self._reachable

    @callback
    def async_set_available(self, available: bool) -> None:
        """Advertisements stopped or came back: tell the entities."""
        if available == self._advertising:
            return
        self._advertising = available
        if available:
            # The bulb may have been power cycled: catch up on its state.
            self._async_refresh_soon()
        _LOGGER.debug(
            "%s: %s", self.device.address, "available" if available else "unavailable"
        )
        self.async_update_listeners()

    @callback
    def _async_refresh_soon(self) -> None:
        self.config_entry.async_create_background_task(
            self.hass,
            self.async_request_refresh(),
            f"lepro_ble refresh {self.device.address}",
        )

    @callback
    def async_command_failed(self) -> None:
        """A command could not reach the bulb: say so, and keep trying."""
        if not self._reachable:
            return
        self._reachable = False
        _LOGGER.debug("%s: not reachable", self.device.address)
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            self._issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="unreachable",
            translation_placeholders={"name": self.config_entry.title},
            learn_more_url=ONE_CONNECTION_URL,
        )
        self.async_update_listeners()
        self._async_refresh_soon()

    @callback
    def _async_answered(self) -> None:
        """The bulb answered: it can be controlled."""
        if self._reachable:
            return
        self._reachable = True
        _LOGGER.debug("%s: reachable again", self.device.address)
        self.async_clear_issue()

    @callback
    def async_clear_issue(self) -> None:
        """Withdraw the repair issue, if any."""
        ir.async_delete_issue(self.hass, DOMAIN, self._issue_id)

    @callback
    def async_set_updated_data(self, data: LeproState) -> None:
        """A command or report changed the state (device callback)."""
        self._async_answered()
        self._async_device_changed()
        super().async_set_updated_data(data)

    async def _async_update_data(self) -> LeproState:
        try:
            state = await self.device.update()
        except (LeproError, *BLEAK_EXCEPTIONS) as err:
            _LOGGER.debug(
                "%s: poll failed, keeping the last state: %r", self.device.address, err
            )
            state = self.data if self.data is not None else self.device.state
        else:
            self._async_answered()
        self._async_device_changed()
        return state

    @callback
    def _async_device_changed(self) -> None:
        """Follow what the device learnt: known state, firmware version."""
        if not self._reachable:
            self.update_interval = UNREACHABLE_UPDATE_INTERVAL
        elif self.device.state_known:
            self.update_interval = UPDATE_INTERVAL
        else:
            self.update_interval = UNKNOWN_STATE_UPDATE_INTERVAL
        version = self.device.firmware_version
        if version is None or version == self._sw_version:
            return
        registry = dr.async_get(self.hass)
        # One device per entry. None yet: the entity's DeviceInfo carries it.
        for device in dr.async_entries_for_config_entry(
            registry, self.config_entry.entry_id
        ):
            self._sw_version = version
            if device.sw_version != version:
                registry.async_update_device(device.id, sw_version=version)
