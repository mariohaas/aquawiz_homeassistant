"""API client for AquaWiz."""
from __future__ import annotations

import asyncio
import logging
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Any
from math import floor, isfinite

import aiohttp
from homeassistant.util import dt as dt_util

from .const import API_AUTH_ENDPOINT, API_BASE_URL, API_QUERY_ENDPOINT
from .settings import WRITABLE_FIELDS, decode

_LOGGER = logging.getLogger(__name__)


def _nonnegative_number(value: Any) -> float | None:
    """Parse optional device fields without inventing zero readings."""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if isfinite(number) and number >= 0 else None


def _life_factor(raw: Any) -> int | None:
    """Convert field24 to the unitless integer shown by ReefManager."""
    value = _nonnegative_number(raw)
    return floor(value / 50 + 0.5) if value is not None else None


def _probe_status(life_factor: int | None) -> str | None:
    """Classify the displayed factor; 1000 is marked as a fault."""
    if life_factor is None:
        return None
    if life_factor < 100:
        return "warning"
    if life_factor >= 1000:
        return "error"
    return "good"


class AquaWizAPIError(Exception):
    """Exception to indicate a general API error."""


class AquaWizAuthError(AquaWizAPIError):
    """Exception to indicate an authentication error."""


class AquaWizAPI:
    """API client for AquaWiz."""

    def __init__(self) -> None:
        """Initialize the API client."""
        self._session: aiohttp.ClientSession | None = None
        self._access_token: str | None = None
        self._token_expires: datetime | None = None

    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create aiohttp session."""
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    async def close(self) -> None:
        """Close the API client session."""
        if self._session and not self._session.closed:
            await self._session.close()

    async def authenticate(self, username: str, password: str) -> dict[str, Any]:
        """Authenticate with the AquaWiz API."""
        session = await self._get_session()
        
        json_data = {
            "user": username,
            "password": password,
            "token": {
                "access_token": "",
            },
        }

        try:
            async with session.post(API_AUTH_ENDPOINT, json=json_data) as response:
                if response.status == 200:
                    data = await response.json()
                    self._access_token = data["access_token"]
                    # Handle token expiration - could be seconds or timestamp
                    expires_in = data.get("tokenExp", 3600)
                    
                    _LOGGER.debug("Token expiration raw value: %s (type: %s)", expires_in, type(expires_in))
                    
                    try:
                        # If expires_in is a large number, it might be a timestamp
                        if expires_in > 86400 * 365:  # More than 1 year in seconds
                            # Could be a timestamp in seconds or milliseconds
                            if expires_in > 1000000000000:  # Milliseconds timestamp
                                timestamp_seconds = expires_in / 1000
                                _LOGGER.debug("Treating as milliseconds timestamp: %s", timestamp_seconds)
                                self._token_expires = datetime.fromtimestamp(timestamp_seconds)
                            else:  # Seconds timestamp
                                _LOGGER.debug("Treating as seconds timestamp: %s", expires_in)
                                self._token_expires = datetime.fromtimestamp(expires_in)
                        else:
                            # Assume it's seconds from now
                            _LOGGER.debug("Treating as duration in seconds: %s", expires_in)
                            # Clamp the value to prevent overflow
                            expires_in = min(expires_in, 86400 * 30)  # Max 30 days
                            self._token_expires = datetime.now() + timedelta(seconds=expires_in)
                        
                        _LOGGER.debug("Token expires at: %s", self._token_expires)
                        
                    except (ValueError, OverflowError) as exc:
                        # Fallback to 1 hour if there's any issue
                        _LOGGER.warning("Invalid token expiration value: %s, error: %s, using 1 hour default", expires_in, exc)
                        self._token_expires = datetime.now() + timedelta(hours=1)
                    return data
                elif response.status == 401:
                    raise AquaWizAuthError("Invalid credentials")
                else:
                    text = await response.text()
                    raise AquaWizAPIError(f"Authentication failed: {response.status} - {text}")
        except aiohttp.ClientError as exc:
            raise AquaWizAPIError(f"Connection error: {exc}")

    async def _ensure_authenticated(self, username: str, password: str) -> None:
        """Ensure we have a valid authentication token."""
        if (
            self._access_token is None
            or self._token_expires is None
            or datetime.now() >= self._token_expires - timedelta(minutes=5)
        ):
            await self.authenticate(username, password)

    async def get_device_data(
        self, 
        username: str, 
        password: str, 
        device_id: str, 
        date: datetime | None = None
    ) -> dict[str, Any]:
        """Get device data from the AquaWiz API."""
        await self._ensure_authenticated(username, password)
        
        if date is None:
            date = dt_util.now().replace(hour=0, minute=0, second=0, microsecond=0)
        elif date.tzinfo is None:
            date = date.replace(tzinfo=dt_util.get_default_time_zone())

        # The graph endpoint accepts UTC instants, not local wall-clock time.
        date_str = date.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        
        session = await self._get_session()
        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:140.0) Gecko/20100101 Firefox/140.0",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9",
            "Authorization": f"Bearer {self._access_token}",
            "Origin": "https://www.aquawiz.net",
            "Connection": "keep-alive",
            "Referer": "https://www.aquawiz.net/",
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-site",
        }

        url = f"{API_QUERY_ENDPOINT}/{device_id}/graph?date={date_str}"
        
        try:
            async with session.get(url, headers=headers) as response:
                if response.status == 200:
                    return await response.json()
                elif response.status == 401:
                    # Token might be expired, try to re-authenticate once
                    await self.authenticate(username, password)
                    headers["Authorization"] = f"Bearer {self._access_token}"
                    async with session.get(url, headers=headers) as retry_response:
                        if retry_response.status == 200:
                            return await retry_response.json()
                        else:
                            text = await retry_response.text()
                            raise AquaWizAPIError(f"API request failed after retry: {retry_response.status} - {text}")
                else:
                    text = await response.text()
                    raise AquaWizAPIError(f"API request failed: {response.status} - {text}")
        except aiohttp.ClientError as exc:
            raise AquaWizAPIError(f"Connection error: {exc}")

    async def get_device_config(
        self,
        username: str,
        password: str,
        device_id: str,
    ) -> dict[str, Any]:
        """Get device configuration from the AquaWiz API."""
        await self._ensure_authenticated(username, password)

        session = await self._get_session()
        url = f"{API_BASE_URL}/KH/{device_id}/all_field"
        json_data = {
            "user": username,
            "password": "",
            "token": {
                "access_token": self._access_token,
            },
        }

        try:
            async with session.post(
                url, json=json_data,
                headers={"Authorization": f"Bearer {self._access_token}"},
                timeout=aiohttp.ClientTimeout(total=20),
            ) as response:
                if response.status == 200:
                    return await response.json()
                else:
                    text = await response.text()
                    raise AquaWizAPIError(f"Device config request failed: {response.status} - {text}")
        except (aiohttp.ClientError, TimeoutError, ValueError) as exc:
            raise AquaWizAPIError(f"Connection error: {exc}")

    async def write_device_config(
        self, username: str, password: str, device_id: str, fields: dict[str, str]
    ) -> None:
        """Submit one explicit cloud configuration request; never retry a write."""
        if not fields or not fields.keys() <= WRITABLE_FIELDS or any(
            not isinstance(value, str) or not value.isascii() or not value.isdecimal()
            for value in fields.values()
        ):
            raise AquaWizAPIError("Invalid writable settings")
        await self._ensure_authenticated(username, password)
        session = await self._get_session()
        body = {
            "user": username,
            "token": {"access_token": self._access_token},
            "serial": device_id.upper(),
            **fields,
        }
        try:
            async with session.post(
                f"{API_BASE_URL}/KH/start-config",
                json=body,
                headers={"Authorization": f"Bearer {self._access_token}"},
                timeout=aiohttp.ClientTimeout(total=20),
                allow_redirects=False,
            ) as response:
                if not 200 <= response.status < 300:
                    if response.status in (401, 403):
                        self._access_token = None
                    raise AquaWizAPIError(f"Cloud write not confirmed (HTTP {response.status})")
        except (aiohttp.ClientError, TimeoutError) as exc:
            raise AquaWizAPIError(
                "Cloud write outcome unknown; check the current settings before resubmitting"
            ) from exc

    def parse_device_config(self, config_response: dict[str, Any]) -> dict[str, Any]:
        """Parse device config response into usable values."""
        tolerance = _nonnegative_number(config_response.get("field15"))
        firmware = _nonnegative_number(config_response.get("field7"))
        serial = str(config_response.get("serial", ""))
        return {
            "ml_per_dkh": decode("ml_per_dkh", config_response, serial) or 0,
            "dosing_container_remaining": int(float(config_response.get("field14", 0))),
            "max_dosing_per_hour": decode("max_dosing_per_hour", config_response, serial) or 0,
            "target_kh": float(config_response.get("field8", 0)) / 1000,
            "kh_tolerance": tolerance / 1000 if tolerance is not None else None,
            "dosing_container_warning": _nonnegative_number(config_response.get("field16")),
            "firmware_version": str(int(firmware)) if firmware is not None and firmware.is_integer() else None,
        }

    async def get_local_day_data(
        self,
        username: str,
        password: str,
        device_id: str,
        day: date,
        timezone: tzinfo,
        now: datetime,
    ) -> dict[str, Any]:
        """Fetch and deduplicate the measurements of one local calendar day.

        The graph endpoint appears to cover 24 hours from the supplied instant.
        A 25-hour local day needs a second window; a 23-hour day needs filtering.
        Do the arithmetic in UTC so repeated local hours stay distinct.
        """
        start = datetime.combine(day, time.min, timezone).astimezone(UTC)
        end = datetime.combine(day + timedelta(days=1), time.min, timezone).astimezone(UTC)
        now_utc = now.astimezone(UTC)
        points: dict[int, list[Any]] = {}
        window = start

        while window < end and window <= now_utc:
            response = await self.get_device_data(username, password, device_id, window)
            results = response.get("results")
            if not isinstance(results, list):
                raise AquaWizAPIError("Graph response is missing its results list")
            for point in results:
                try:
                    timestamp = datetime.fromtimestamp(point[0] / 1000, UTC)
                except (IndexError, TypeError, ValueError, OverflowError, OSError) as exc:
                    raise AquaWizAPIError("Invalid graph measurement timestamp") from exc
                if start <= timestamp < end and timestamp <= now_utc:
                    points[point[0]] = point
            window += timedelta(days=1)

        return {
            "device": device_id,
            "sample_size": len(points),
            "results": [points[key] for key in sorted(points)],
        }

    async def get_historical_data(
        self,
        username: str,
        password: str,
        device_id: str,
        start_date: datetime,
        end_date: datetime | None = None,
    ) -> list[dict[str, Any]]:
        """Get historical data for a date range."""
        now = dt_util.now()
        timezone = dt_util.get_default_time_zone()
        if end_date is None:
            end_date = now

        def local_date(value: datetime) -> date:
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone)
            return value.astimezone(timezone).date()

        all_data = []
        current_date = local_date(start_date)
        last_date = local_date(end_date)
        
        while current_date <= last_date:
            try:
                data = await self.get_local_day_data(
                    username, password, device_id, current_date, timezone, now
                )
                all_data.append(data)
                
                # Rate limiting - wait between requests
                await asyncio.sleep(0.5)
                
            except AquaWizAPIError as exc:
                _LOGGER.warning("Failed to get data for %s: %s", current_date, exc)
            
            current_date += timedelta(days=1)
        
        return all_data

    def parse_sensor_data(self, api_response: dict[str, Any], ml_per_dkh: float = 0) -> list[dict[str, Any]]:
        """Parse API response into sensor data points."""
        results = api_response.get("results", [])
        parsed_data = []

        for result in results:
            if len(result) >= 2:
                timestamp_ms = result[0]
                data_fields = result[1]

                timestamp = datetime.fromtimestamp(timestamp_ms / 1000, UTC)

                # Parse the fields based on the API documentation
                alkalinity = data_fields.get("field22", 0) / 1000  # dKH
                dkh_dosed = data_fields.get("field26", 0) / 1000  # dKH adjusted
                dosing = dkh_dosed * ml_per_dkh  # actual ml dosed
                ph = data_fields.get("field27", 0) / 1000
                ph_o = data_fields.get("field28", 0) / 1000

                # Calculate delta pH and round to 3 decimal places
                delta_ph = round(ph - ph_o, 3) if ph > 0 and ph_o > 0 else 0

                life_factor = _life_factor(data_fields.get("field24"))
                parsed_data.append({
                    "timestamp": timestamp,
                    "alkalinity": alkalinity,
                    "dkh_dosed": dkh_dosed,
                    "dosing": dosing,
                    "ph": ph,
                    "ph_o": ph_o,
                    "delta_ph": delta_ph,
                    "life_factor": life_factor,
                    "probe_status": _probe_status(life_factor),
                })

        return parsed_data
