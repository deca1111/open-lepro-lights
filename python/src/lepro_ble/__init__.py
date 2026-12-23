"""Local Bluetooth control of Lepro B1 bulbs."""

from .device import LeproDevice
from .exceptions import (
    BLEAK_EXCEPTIONS,
    LeproCommandError,
    LeproConnectionError,
    LeproError,
)
from .models import LeproState
from .protocol import ADVERTISED_NAME, ADVERTISED_SERVICE_UUID, is_set_up

__version__ = "0.3.2"

__all__ = [
    "ADVERTISED_NAME",
    "ADVERTISED_SERVICE_UUID",
    "BLEAK_EXCEPTIONS",
    "LeproCommandError",
    "LeproConnectionError",
    "LeproDevice",
    "LeproError",
    "LeproState",
    "is_set_up",
]
