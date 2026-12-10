"""Constants for DITRA-HEAT."""

from datetime import timedelta

DOMAIN = "ditra_heat"
SCAN_INTERVAL = timedelta(seconds=60)

# Mark the thermostat unavailable only after this many failed polls in a row.
# One slow cloud reply should not blank out the entity.
MAX_CONSECUTIVE_FAILURES = 3
