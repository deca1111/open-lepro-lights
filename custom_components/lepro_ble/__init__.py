"""Open Lepro Lights: local Bluetooth control of Lepro bulbs."""

from __future__ import annotations

import logging

from lepro_ble import BLEAK_EXCEPTIONS, LeproDevice, LeproError, is_set_up

from homeassistant.components import bluetooth
from homeassistant.components.bluetooth.match import ADDRESS, BluetoothCallbackMatcher
from homeassistant.const import CONF_ADDRESS, EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady

from .const import CONF_SET_UP_HERE
from .coordinator import LeproConfigEntry, LeproCoordinator, LeproData

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.LIGHT]


async def async_setup_entry(hass: HomeAssistant, entry: LeproConfigEntry) -> bool:
    """Set up a Lepro bulb from a config entry."""
    address: str = entry.data[CONF_ADDRESS].upper()
    ble_device = bluetooth.async_ble_device_from_address(hass, address, True)
    if ble_device is None:
        raise ConfigEntryNotReady(f"Could not find the Lepro bulb {address}")

    device = LeproDevice(ble_device)
    setup_time = bluetooth.MONOTONIC_TIME()
    coordinator = LeproCoordinator(hass, entry, device)

    @callback
    def _async_update_ble(
        service_info: bluetooth.BluetoothServiceInfoBleak,
        change: bluetooth.BluetoothChange,
    ) -> None:
        """Advertisement: connect through this path next time; available."""
        device.set_ble_device(service_info.device)
        coordinator.async_set_available(True)
        if (
            entry.data.get(CONF_SET_UP_HERE)
            and is_set_up(service_info.manufacturer_data) is False
            # Not the replayed one from before the config flow set it up.
            and service_info.time > setup_time
        ):
            # Reset at the switch: whoever sets it up next owns it, so removing
            # this entry must not reset it again.
            data = {k: v for k, v in entry.data.items() if k != CONF_SET_UP_HERE}
            hass.config_entries.async_update_entry(entry, data=data)

    @callback
    def _async_unavailable(service_info: bluetooth.BluetoothServiceInfoBleak) -> None:
        """Advertisements stopped: unavailable."""
        coordinator.async_set_available(False)

    entry.async_on_unload(
        bluetooth.async_register_callback(
            hass,
            _async_update_ble,
            BluetoothCallbackMatcher({ADDRESS: address}),
            bluetooth.BluetoothScanningMode.PASSIVE,
        )
    )
    entry.async_on_unload(
        bluetooth.async_track_unavailable(hass, _async_unavailable, address, True)
    )

    # Commands and reports update the coordinator: the entity reads only that.
    entry.async_on_unload(device.register_callback(coordinator.async_set_updated_data))
    entry.async_on_unload(coordinator.async_clear_issue)

    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = LeproData(device, coordinator)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    async def _async_stop(event: Event) -> None:
        """Disconnect when Home Assistant stops."""
        await device.stop()

    entry.async_on_unload(
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _async_stop)
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: LeproConfigEntry) -> bool:
    """Unload a config entry."""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.device.stop()
    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: LeproConfigEntry) -> None:
    """Reset a bulb that was set up here: it blinks blue, ready to be reused.

    Best effort: a bulb that cannot be reached is removed all the same.
    """
    if not entry.data.get(CONF_SET_UP_HERE):
        return
    address: str = entry.data[CONF_ADDRESS].upper()
    info = bluetooth.async_last_service_info(hass, address, True)
    if info is not None and is_set_up(info.manufacturer_data) is False:
        return  # already reset
    ble_device = bluetooth.async_ble_device_from_address(hass, address, True)
    if ble_device is not None:
        device = LeproDevice(ble_device)
        try:
            await device.unbond()
        except (LeproError, *BLEAK_EXCEPTIONS) as err:
            _LOGGER.debug("Could not reset %s: %s", address, err)
        else:
            return
        finally:
            await device.stop()
    _LOGGER.warning(
        "The bulb %s was removed but could not be reached to reset it. To use it "
        "elsewhere, switch it off and on 3 or 4 times until it blinks blue",
        address,
    )
