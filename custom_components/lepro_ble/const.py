"""Constants of the Open Lepro Lights integration."""

from datetime import timedelta

DOMAIN = "lepro_ble"

# Entry data: True if this integration set the bulb up. Only then does removing
# the entry reset it: a bulb set up with the Lepro app must keep working there.
CONF_SET_UP_HERE = "set_up_here"

# The bulb never pushes its state: poll it to catch changes made elsewhere
# (the Lepro app, a wall switch).
UPDATE_INTERVAL = timedelta(minutes=5)
# Sooner while the state is unknown (the first poll failed): the entity
# shows "unknown" until then.
UNKNOWN_STATE_UPDATE_INTERVAL = timedelta(seconds=60)

# After a command could not reach the bulb: until it answers again.
UNREACHABLE_UPDATE_INTERVAL = timedelta(seconds=30)

# Where the "not reachable" repair issue sends the user.
ONE_CONNECTION_URL = (
    "https://github.com/deca1111/open-lepro-lights#one-connection-at-a-time"
)

# Colour temperature range of the bulb, mapped onto its 0-1000 scale.
MIN_KELVIN = 2700
MAX_KELVIN = 6500
