"""Errors raised by lepro-ble."""

from __future__ import annotations

from bleak_retry_connector import BLEAK_RETRY_EXCEPTIONS


class LeproError(Exception):
    """Base class of the lepro-ble errors."""


class LeproConnectionError(LeproError):
    """The bulb could not be reached or did not answer in time (transient)."""


class LeproCommandError(LeproError):
    """The bulb rejected a command (acknowledgement status other than 0)."""


# Exceptions the Bluetooth stack may raise while connecting or writing.
BLEAK_EXCEPTIONS: tuple[type[Exception], ...] = (*BLEAK_RETRY_EXCEPTIONS, OSError)
