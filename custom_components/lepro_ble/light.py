"""Light entity of a Lepro bulb."""

from __future__ import annotations

from collections.abc import Awaitable
from typing import Any

from lepro_ble import BLEAK_EXCEPTIONS, LeproCommandError, LeproError

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_HS_COLOR,
    ColorMode,
    LightEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MAX_KELVIN, MIN_KELVIN
from .coordinator import LeproConfigEntry, LeproCoordinator

PARALLEL_UPDATES = 1

# Ranges of the bulb: brightness / value 10-1000, colour temperature 0-1000
# (0 = warm), saturation 0-1000, hue 0-360.
_DEV_MIN_BRIGHTNESS = 10
_DEV_MAX = 1000


def ha_to_dev_brightness(brightness: int) -> int:
    """Home Assistant brightness (1-255) to the bulb's (10-1000)."""
    brightness = min(255, max(1, brightness))
    return round(
        _DEV_MIN_BRIGHTNESS
        + (brightness - 1) * (_DEV_MAX - _DEV_MIN_BRIGHTNESS) / 254
    )


def dev_to_ha_brightness(value: int) -> int:
    """The bulb's brightness (10-1000) to Home Assistant's (1-255)."""
    value = min(_DEV_MAX, max(_DEV_MIN_BRIGHTNESS, value))
    return round(1 + (value - _DEV_MIN_BRIGHTNESS) * 254 / (_DEV_MAX - _DEV_MIN_BRIGHTNESS))


# Provisional linear mapping, to be checked on the hardware.
def kelvin_to_dev(kelvin: int) -> int:
    """Kelvin (2700-6500) to the bulb's colour temperature (0-1000)."""
    kelvin = min(MAX_KELVIN, max(MIN_KELVIN, kelvin))
    return round((kelvin - MIN_KELVIN) * _DEV_MAX / (MAX_KELVIN - MIN_KELVIN))


def dev_to_kelvin(temp: int) -> int:
    """The bulb's colour temperature (0-1000) to Kelvin (2700-6500)."""
    temp = min(_DEV_MAX, max(0, temp))
    return round(MIN_KELVIN + temp * (MAX_KELVIN - MIN_KELVIN) / _DEV_MAX)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LeproConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the light of a Lepro bulb."""
    async_add_entities([LeproLight(entry)])


class LeproLight(CoordinatorEntity[LeproCoordinator], LightEntity):
    """A Lepro bulb: white (colour temperature) or colour (hue/saturation)."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_supported_color_modes = {ColorMode.COLOR_TEMP, ColorMode.HS}
    _attr_min_color_temp_kelvin = MIN_KELVIN
    _attr_max_color_temp_kelvin = MAX_KELVIN

    def __init__(self, entry: LeproConfigEntry) -> None:
        super().__init__(entry.runtime_data.coordinator)
        self._device = entry.runtime_data.device
        address = self._device.address
        self._attr_unique_id = address
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_BLUETOOTH, address)},
            manufacturer="Lepro",
            # The bulb does not say which model it is.
            model="Bluetooth bulb",
            name=entry.title,
            sw_version=self._device.firmware_version,
        )

    @property
    def available(self) -> bool:
        """Available while the bulb advertises and answers commands."""
        return self.coordinator.available

    @property
    def _state_known(self) -> bool:
        """False until the bulb's state has been read (or fully set)."""
        return self._device.state_known

    @property
    def is_on(self) -> bool | None:
        # Unknown, not "off": the bulb may well be on (toggle then turns on).
        if not self._state_known:
            return None
        return self.coordinator.data.on

    @property
    def color_mode(self) -> ColorMode:
        return ColorMode.HS if self.coordinator.data.colour else ColorMode.COLOR_TEMP

    @property
    def brightness(self) -> int | None:
        if not self._state_known:
            return None
        data = self.coordinator.data
        return dev_to_ha_brightness(data.val if data.colour else data.bright)

    @property
    def color_temp_kelvin(self) -> int | None:
        if not self._state_known:
            return None
        return dev_to_kelvin(self.coordinator.data.temp)

    @property
    def hs_color(self) -> tuple[float, float] | None:
        if not self._state_known:
            return None
        data = self.coordinator.data
        return (data.hue, data.sat / 10)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on, optionally changing brightness, colour or temperature."""
        data = self.coordinator.data
        brightness = kwargs.get(ATTR_BRIGHTNESS)
        if (hs := kwargs.get(ATTR_HS_COLOR)) is not None:
            val = data.val if brightness is None else ha_to_dev_brightness(brightness)
            command = self._device.set_colour(round(hs[0]), round(hs[1] * 10), val)
        elif (kelvin := kwargs.get(ATTR_COLOR_TEMP_KELVIN)) is not None:
            bright = (
                data.bright if brightness is None else ha_to_dev_brightness(brightness)
            )
            command = self._device.set_white(bright, kelvin_to_dev(kelvin))
        elif brightness is not None:
            # Keep the current mode: setting a mode's brightness also powers on.
            level = ha_to_dev_brightness(brightness)
            if data.colour:
                command = self._device.set_colour(data.hue, data.sat, level)
            else:
                command = self._device.set_white(level, data.temp)
        else:
            command = self._device.turn_on()
        await self._send(command)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._send(self._device.turn_off())

    async def _send(self, command: Awaitable[None]) -> None:
        """Run a command, and say why it failed."""
        try:
            await command
        except LeproCommandError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="refused",
                translation_placeholders={"name": self._name, "error": str(err)},
            ) from err
        except (LeproError, *BLEAK_EXCEPTIONS) as err:
            self.coordinator.async_command_failed()
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="unreachable",
                translation_placeholders={"name": self._name},
            ) from err

    @property
    def _name(self) -> str:
        return self.coordinator.config_entry.title
