"""Polling coordinator of one Lepro bulb."""

from __future__ import annotations

from dataclasses import dataclass
import logging

from lepro_ble import BLEAK_EXCEPTIONS, LeproDevice, LeproError, LeproState

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import UNKNOWN_STATE_UPDATE_INTERVAL, UPDATE_INTERVAL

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
        self._available = True
        # Firmware version written to the device registry (None: not yet).
        self._sw_version: str | None = None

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
            self.config_entry.async_create_background_task(
                self.hass,
                self.async_request_refresh(),
                f"lepro_ble refresh {self.device.address}",
            )
        _LOGGER.debug(
            "%s: %s", self.device.address, "available" if available else "unavailable"
        )
        self.async_update_listeners()

    @callback
    def async_set_updated_data(self, data: LeproState) -> None:
        """A command or report changed the state (device callback)."""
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
        self._async_device_changed()
        return state

    @callback
    def _async_device_changed(self) -> None:
        """Follow what the device learnt: known state, firmware version."""
        self.update_interval = (
            UPDATE_INTERVAL if self.device.state_known else UNKNOWN_STATE_UPDATE_INTERVAL
        )
        version = self.device.firmware_version
        if version is None or version == self._sw_version:
            return
        registry = dr.async_get(self.hass)
        entry = registry.async_get_device(
            connections={(dr.CONNECTION_BLUETOOTH, self.device.address)}
        )
        if entry is None:
            return  # not created yet: the entity's DeviceInfo carries it
        self._sw_version = version
        if entry.sw_version != version:
            registry.async_update_device(entry.id, sw_version=version)
