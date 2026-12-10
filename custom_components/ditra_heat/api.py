"""Async client for the Schluter DITRA-HEAT-E-WiFi cloud API.

Same endpoints as the py-schluter library used by the built-in integration,
with one key difference: when the cloud expires the session (HTTP 401), the
client signs in again and retries the call once.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import aiohttp

_LOGGER = logging.getLogger(__name__)

API_BASE_URL = "https://ditra-heat-e-wifi.schluter.com"
API_AUTH_URL = f"{API_BASE_URL}/api/authenticate/user"
API_THERMOSTATS_URL = f"{API_BASE_URL}/api/thermostats"
API_THERMOSTAT_URL = f"{API_BASE_URL}/api/thermostat"
API_APPLICATION_ID = 7

# Schluter regulation mode 3 = manual temperature hold. Same value the
# built-in integration sends, so behavior stays identical.
REGULATION_MODE_MANUAL = 3

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=15)


class DitraHeatError(Exception):
    """Base error."""


class DitraHeatConnectionError(DitraHeatError):
    """Cloud unreachable, timed out, or returned an unexpected response."""


class DitraHeatAuthError(DitraHeatError):
    """Email or password rejected."""


class DitraHeatApi:
    """Schluter cloud client with automatic re-login."""

    def __init__(
        self, session: aiohttp.ClientSession, email: str, password: str
    ) -> None:
        self._session = session
        self._email = email
        self._password = password
        self._session_id: str | None = None
        self._login_lock = asyncio.Lock()

    @property
    def session_id(self) -> str | None:
        """Current cloud session ID (for diagnostics/tests)."""
        return self._session_id

    async def async_login(self) -> str:
        """Sign in and store a fresh session ID."""
        payload = {
            "Email": self._email,
            "Password": self._password,
            "Application": API_APPLICATION_ID,
        }
        try:
            async with self._session.post(
                API_AUTH_URL, json=payload, timeout=REQUEST_TIMEOUT
            ) as resp:
                if resp.status in (401, 403):
                    raise DitraHeatAuthError(f"Sign-in rejected (HTTP {resp.status})")
                if resp.status >= 400:
                    raise DitraHeatConnectionError(f"Sign-in failed (HTTP {resp.status})")
                data = await resp.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise DitraHeatConnectionError(f"Sign-in request failed: {err}") from err

        if not isinstance(data, dict):
            raise DitraHeatConnectionError("Sign-in returned an unexpected response")

        error_code = data.get("ErrorCode")
        if error_code == 1:
            raise DitraHeatAuthError("Email not recognized")
        if error_code == 2:
            raise DitraHeatAuthError("Wrong password")
        session_id = data.get("SessionId")
        if error_code not in (0, None) or not session_id:
            raise DitraHeatConnectionError(
                f"Sign-in failed (ErrorCode={error_code})"
            )

        self._session_id = session_id
        _LOGGER.debug("Signed in to Schluter cloud")
        return session_id

    async def _async_ensure_session(self, stale_id: str | None = None) -> str:
        """Return a valid session ID, signing in if needed.

        stale_id: the ID that just got a 401. If another task already replaced
        it, reuse the new one instead of signing in twice.
        """
        async with self._login_lock:
            if self._session_id is not None and self._session_id != stale_id:
                return self._session_id
            self._session_id = None
            return await self.async_login()

    async def _async_request(
        self,
        method: str,
        url: str,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> Any:
        """Call the API with the session ID; on 401 sign in again and retry once."""
        session_id = await self._async_ensure_session()

        for attempt in (1, 2):
            query = {"sessionId": session_id, **(params or {})}
            try:
                async with self._session.request(
                    method, url, params=query, json=json, timeout=REQUEST_TIMEOUT
                ) as resp:
                    if resp.status == 401:
                        if attempt == 1:
                            _LOGGER.info(
                                "Schluter session expired (HTTP 401); signing in again"
                            )
                            session_id = await self._async_ensure_session(
                                stale_id=session_id
                            )
                            continue
                        raise DitraHeatAuthError(
                            "Still unauthorized after a fresh sign-in"
                        )
                    if resp.status >= 400:
                        raise DitraHeatConnectionError(
                            f"{method.upper()} {url} failed (HTTP {resp.status})"
                        )
                    return await resp.json(content_type=None)
            except (aiohttp.ClientError, asyncio.TimeoutError) as err:
                raise DitraHeatConnectionError(f"Request failed: {err}") from err

        raise DitraHeatConnectionError("Unreachable")  # pragma: no cover

    async def async_get_thermostats(self) -> dict[str, dict[str, Any]]:
        """Return raw thermostat records keyed by serial number."""
        data = await self._async_request("get", API_THERMOSTATS_URL)
        if not isinstance(data, dict) or "Groups" not in data:
            raise DitraHeatConnectionError("Thermostat list had an unexpected shape")
        result: dict[str, dict[str, Any]] = {}
        for group in data.get("Groups") or []:
            for thermostat in group.get("Thermostats") or []:
                serial = thermostat.get("SerialNumber")
                if serial:
                    result[str(serial)] = thermostat
        return result

    async def async_set_temperature(self, serial: str, temp_c: float) -> bool:
        """Set a manual hold temperature in Celsius."""
        payload = {
            "ManualTemperature": int(round(temp_c * 100)),
            "RegulationMode": REGULATION_MODE_MANUAL,
            "VacationEnabled": False,
        }
        data = await self._async_request(
            "post", API_THERMOSTAT_URL, params={"serialnumber": serial}, json=payload
        )
        return bool(isinstance(data, dict) and data.get("Success"))
