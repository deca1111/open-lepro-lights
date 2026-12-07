"""Polling coordinator of one Lepro bulb."""

from __future__ import annotations

from dataclasses import dataclass
import logging

from lepro_ble import BLEAK_EXCEPTIONS, LeproDevice, LeproError, LeproState

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import UPDATE_INTERVAL

_LOGGER = logging.getLogger(__name__)

type LeproConfigEntry = ConfigEntry[LeproData]


@dataclass
class LeproData:
    """Runtime data of a config entry."""

    device: LeproDevice
    coordinator: LeproCoordinator


class LeproCoordinator(DataUpdateCoordinator[LeproState]):
    """Poll the bulb now and then; availability follows its advertisements.

    A failed poll is transient (the bulb takes one connection at a time, and
    the phone app may hold it): the last state is kept and the bulb stays
    available. Only Home Assistant's Bluetooth tracking, through
    `async_set_available`, makes it unavailable, when advertisements stop.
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
        self._available = True

    @property
    def available(self) -> bool:
        """Whether the bulb is still advertising."""
        return self._available

    @callback
    def async_set_available(self, available: bool) -> None:
        """Record an availability change and tell the entities."""
        if available == self._available:
            return
        self._available = available
        if available:
            # The bulb may have been power cycled: catch up on its state.
            self.hass.async_create_task(self.async_request_refresh())
        _LOGGER.debug(
            "%s: %s", self.device.address, "available" if available else "unavailable"
        )
        self.async_update_listeners()

    async def _async_update_data(self) -> LeproState:
        try:
            return await self.device.update()
        except (LeproError, *BLEAK_EXCEPTIONS) as err:
            _LOGGER.debug(
                "%s: poll failed, keeping the last state: %r", self.device.address, err
            )
            return self.data if self.data is not None else self.device.state
