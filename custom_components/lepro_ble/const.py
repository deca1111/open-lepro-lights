"""Constants of the Open Lepro Lights integration."""

from datetime import timedelta

DOMAIN = "lepro_ble"

# The bulb never pushes its state: poll it to catch changes made elsewhere
# (the Lepro app, a wall switch).
UPDATE_INTERVAL = timedelta(minutes=5)
# Sooner while the state is unknown (the first poll failed): the entity
# shows "unknown" until then.
UNKNOWN_STATE_UPDATE_INTERVAL = timedelta(seconds=60)

# Colour temperature range of the bulb, mapped onto its 0-1000 scale.
MIN_KELVIN = 2700
MAX_KELVIN = 6500

# Advertised Bluetooth name of the bulbs (same as the manifest matcher).
LOCAL_NAME = "LP"
