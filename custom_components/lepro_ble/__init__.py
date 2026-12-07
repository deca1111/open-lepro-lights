"""Open Lepro Lights: local Bluetooth control of Lepro bulbs."""

from __future__ import annotations

from lepro_ble import LeproDevice

from homeassistant.components import bluetooth
from homeassistant.components.bluetooth.match import ADDRESS, BluetoothCallbackMatcher
from homeassistant.const import CONF_ADDRESS, EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady

from .coordinator import LeproConfigEntry, LeproCoordinator, LeproData

PLATFORMS: list[Platform] = [Platform.LIGHT]


async def async_setup_entry(hass: HomeAssistant, entry: LeproConfigEntry) -> bool:
    """Set up a Lepro bulb from a config entry."""
    address: str = entry.data[CONF_ADDRESS].upper()
    ble_device = bluetooth.async_ble_device_from_address(hass, address, True)
    if ble_device is None:
        raise ConfigEntryNotReady(f"Could not find the Lepro bulb {address}")

    device = LeproDevice(ble_device)
    coordinator = LeproCoordinator(hass, entry, device)

    @callback
    def _async_update_ble(
        service_info: bluetooth.BluetoothServiceInfoBleak,
        change: bluetooth.BluetoothChange,
    ) -> None:
        """Advertisement: connect through this path next time; available."""
        device.set_ble_device(service_info.device)
        coordinator.async_set_available(True)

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
