# Schluter DITRA-HEAT (auto re-login)

Home Assistant custom integration for the Schluter DITRA-HEAT-E-WiFi floor thermostat.

Replaces the built-in `schluter` integration, which signs in once at startup and never
signs in again. When the Schluter cloud expires that session, every poll gets HTTP 401
and the thermostat stays unavailable until Home Assistant restarts.

## What this version does differently
- On HTTP 401, signs in again and retries the call once.
- Set up in the UI (Settings > Devices & services). No YAML, no password in configuration.yaml.
- Wrong or changed password raises a Repairs re-auth prompt.
- One slow cloud reply does not blank the entity: it goes unavailable after 3 failed polls in a row.
- A thermostat missing from one response keeps its last reading until it is missing 3 polls in a row.
- The cloud `Online` flag is an attribute only. It does not make the entity unavailable (same as the built-in integration).
- Extra attributes: `load_measured_watt`, `kwh_charge`, `manual_temperature`, `regulation_mode`, `online`.

Setting a temperature sends a manual hold (regulation mode 3), the same as the built-in integration.

## Install (HACS)
HACS > Integrations > Custom repositories > add this repo URL as type Integration > Download > restart.
Then Settings > Devices & services > Add integration > "Schluter DITRA-HEAT (auto re-login)".

Remove any `schluter:` block from configuration.yaml first.

## Tests
`tests/test_api.py` runs the client against a fake Schluter server, including session expiry,
concurrent 401s, bad password, timeouts and HTTP 500.
