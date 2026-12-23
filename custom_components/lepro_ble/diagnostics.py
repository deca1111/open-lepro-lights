"""Diagnostics of a Lepro bulb, for bug reports."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.bluetooth import async_last_service_info
from homeassistant.core import HomeAssistant

from .coordinator import LeproConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: LeproConfigEntry
) -> dict[str, Any]:
    """Return the bulb's firmware, device information, state and last advertisement.

    Nothing is redacted: the address is public over the air.
    """
    device = entry.runtime_data.device
    coordinator = entry.runtime_data.coordinator
    info = async_last_service_info(hass, device.address, connectable=True)
    return {
        "address": device.address,
        "firmware_version": device.firmware_version,
        # Raw 0x1001 device information: tells other Lepro models apart.
        "device_info": None
        if device.device_info_raw is None
        else device.device_info_raw.hex(),
        "available": coordinator.available,
        "state": asdict(coordinator.data),
        "advertisement": None
        if info is None
        else {
            "name": info.name,
            "rssi": info.rssi,
            "service_uuids": list(info.service_uuids),
            "manufacturer_data": {
                str(company): data.hex()
                for company, data in info.manufacturer_data.items()
            },
        },
    }
