"""Config flow of the Open Lepro Lights integration.

Placeholder: Home Assistant only sets up config entries of an integration
that has a config flow. The discovery and user steps come later.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigFlow

from .const import DOMAIN


class LeproConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a Lepro bulb."""

    VERSION = 1
