"""DataUpdateCoordinator for AquaWiz."""
from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .diagnostics import numeric_settings, recent_measurements
from .api import AquaWizAPI, AquaWizAPIError
from .settings import decode, encode_changes, matches
from .const import CONF_DEVICE_ID, CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)


class AquaWizDataUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Class to manage fetching AquaWiz data from the API."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize."""
        self.api = AquaWizAPI()
        self.entry = entry
        self._username = entry.data[CONF_USERNAME]
        self._password = entry.data[CONF_PASSWORD]
        self._device_id = entry.data[CONF_DEVICE_ID]
        self._cloud_lock = asyncio.Lock()
        self.calibration_reference: float | None = None
        self._last_successful_update: datetime | None = None
        self._historical_backfill_done = False
        self.kh_settings: dict[str, float] = {}
        self.settings_read_utc: str | None = None
        self.diagnostic_samples: dict[str, dict[str, float]] = {}
        self._ml_per_dkh: float = 0
        self._measurement_day: date | None = None
        self._daily_measurements: dict[datetime, dict[str, Any]] = {}
        self._last_measurement: dict[str, Any] | None = None

        update_interval = timedelta(
            seconds=entry.options.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL)
        )

        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=update_interval,
        )

    async def _async_update_data(self) -> dict[str, Any]:
        """Serialize polling with explicit configuration writes."""
        async with self._cloud_lock:
            return await self._async_poll_data()

    async def _async_poll_data(self) -> dict[str, Any]:
        """Update data via library."""
        try:
            # Fetch device config for dosing calculation and config sensors
            settings = {}
            settings_read = None
            config_data: dict[str, Any] = {}
            try:
                raw_config = await self.api.get_device_config(
                    self._username, self._password, self._device_id
                )
                if not isinstance(raw_config, dict):
                    raise AquaWizAPIError("Invalid cloud settings")
                settings = numeric_settings(raw_config)
                settings_read = dt_util.utcnow().isoformat()
                factor = decode("ml_per_dkh", raw_config, str(raw_config.get("serial", self._device_id)))
                config_data = self.api.parse_device_config(
                    {**raw_config, "serial": raw_config.get("serial", self._device_id)}
                ).copy()
                self._ml_per_dkh = config_data.pop("ml_per_dkh", 0)
                if factor is not None and factor >= 0:
                    config_data["ml_per_dkh"] = factor
            except AquaWizAPIError as exc:
                _LOGGER.warning("Failed to fetch device config: %s", exc)

            self.kh_settings = settings
            self.settings_read_utc = settings_read

            # Use Home Assistant's configured timezone, not the host timezone.
            now = dt_util.now()
            timezone = dt_util.get_default_time_zone()
            today = now.astimezone(timezone).date()
            current_data = await self.api.get_local_day_data(
                self._username, self._password, self._device_id, today, timezone, now
            )
            self.diagnostic_samples = recent_measurements(self.diagnostic_samples, current_data)
            parsed_data = self.api.parse_sensor_data(current_data, self._ml_per_dkh)
            if self._measurement_day != today:
                self._daily_measurements.clear()
                self._measurement_day = today
            # Preserve already received points if a later successful response is
            # temporarily incomplete. Repeated timestamps must not double dose.
            for point in parsed_data:
                if point["timestamp"].astimezone(timezone).date() == today:
                    old = self._daily_measurements.get(point["timestamp"])
                    if (old is not None and old.get("dkh_dosed") == point.get("dkh_dosed")
                            and old.get("dose_factor", 0) > 0):
                        point = {**point, "dosing": old["dosing"], "dose_factor": old["dose_factor"]}
                    else:
                        point = {**point, "dose_factor": self._ml_per_dkh}
                    self._daily_measurements[point["timestamp"]] = point

            candidates = list(self._daily_measurements.values())
            if not candidates:
                # After midnight, yesterday may contain the latest real reading.
                # Also works on a fresh startup before today's first measurement.
                try:
                    previous_data = await self.api.get_local_day_data(
                        self._username, self._password, self._device_id,
                        today - timedelta(days=1), timezone, now,
                    )
                    self.diagnostic_samples = recent_measurements(
                        self.diagnostic_samples, previous_data
                    )
                    candidates = self.api.parse_sensor_data(previous_data, self._ml_per_dkh)
                except AquaWizAPIError as exc:
                    _LOGGER.debug("Could not retrieve previous day's measurements: %s", exc)

            if candidates:
                latest = max(candidates, key=lambda point: point["timestamp"])
                if self._last_measurement is None or latest["timestamp"] >= self._last_measurement["timestamp"]:
                    old = self._last_measurement
                    if (old is not None and latest["timestamp"] == old["timestamp"]
                            and latest.get("dkh_dosed") == old.get("dkh_dosed")
                            and old.get("dose_factor", 0) > 0):
                        latest = {**latest, "dosing": old["dosing"], "dose_factor": old["dose_factor"]}
                    else:
                        latest = {**latest, "dose_factor": latest.get("dose_factor", self._ml_per_dkh)}
                    self._last_measurement = latest.copy()

            # If this is the first successful update, try to backfill historical data
            if not self._historical_backfill_done:
                await self._backfill_historical_data()
                self._historical_backfill_done = True

            self._last_successful_update = dt_util.utcnow()

            # Never give a retained reading a new measurement timestamp.
            latest_data = (self._last_measurement or {}).copy()
            latest_data.update(config_data)
            # A successful empty calendar day has no reported dosing yet.
            # Yesterday's retained reading must never enter today's sum.
            latest_data["dosing_today"] = (
                round(sum(p["dkh_dosed"] * p["dose_factor"]
                          for p in self._daily_measurements.values()), 2)
                if all(p["dkh_dosed"] == 0 or p["dose_factor"] > 0
                       for p in self._daily_measurements.values())
                else None
            )
            return {
                "data": latest_data,
                "device_id": self._device_id,
                "last_update": self._last_successful_update,
            }

        except AquaWizAPIError as exc:
            raise UpdateFailed(f"Error communicating with API: {exc}")

    async def async_write_setting(self, key: str, value: float) -> None:
        """Read fresh values, send exactly one write and verify cloud readback."""
        async with self._cloud_lock:
            try:
                current = await self.api.get_device_config(
                    self._username, self._password, self._device_id
                )
                if not isinstance(current, dict):
                    raise ValueError("Invalid cloud settings")
                fields = encode_changes(key, value, current, self._device_id)
            except (AquaWizAPIError, ValueError, TimeoutError, KeyError, TypeError) as exc:
                raise HomeAssistantError(
                    "Cloud settings could not be validated. No change was sent."
                ) from exc

            if matches(current, fields):
                try:
                    self._publish_cloud_config(current)
                except (ValueError, KeyError, TypeError, OverflowError) as exc:
                    self._invalidate_cloud_settings()
                    raise HomeAssistantError(
                        "Cloud settings could not be decoded. No change was sent."
                    ) from exc
                if key == "kh_calibration" and value != 0:
                    raise HomeAssistantError(
                        "This KH reference is already stored in the cloud. "
                        "Wait for the next measurement or disable calibration first."
                    )
                return

            try:
                await self.api.write_device_config(
                    self._username, self._password, self._device_id, fields
                )
            except (AquaWizAPIError, TimeoutError) as exc:
                self._invalidate_cloud_settings()
                raise HomeAssistantError(
                    "Cloud write not confirmed. Check the settings before trying again."
                ) from exc

            try:
                readback = await self.api.get_device_config(
                    self._username, self._password, self._device_id
                )
                if not isinstance(readback, dict):
                    raise ValueError("Invalid cloud readback")
                if str(readback.get("serial", self._device_id)).upper() != self._device_id.upper():
                    raise ValueError("Controller serial does not match")
                self._publish_cloud_config(readback)
            except (AquaWizAPIError, ValueError, TimeoutError, KeyError, TypeError) as exc:
                self._invalidate_cloud_settings()
                raise HomeAssistantError(
                    "Request sent, but cloud readback failed. Do not retry automatically; "
                    "check the settings after the next measurement."
                ) from exc

            if not matches(readback, fields):
                # Field14 may change during dosing; never pretend the whole write succeeded.
                raise HomeAssistantError(
                    "Request sent, but the cloud has not confirmed every requested value. "
                    "Wait for synchronization and check again."
                )

    def _invalidate_cloud_settings(self) -> None:
        """Disable controls until a new successful settings read."""
        self.kh_settings = {}
        self.settings_read_utc = None
        self.async_update_listeners()

    def _publish_cloud_config(self, raw: dict[str, Any]) -> None:
        """Publish only real readback, retaining measurement data and timestamp."""
        self.kh_settings = numeric_settings(raw)
        self.settings_read_utc = dt_util.utcnow().isoformat()
        serial = str(raw.get("serial", self._device_id))
        factor = decode("ml_per_dkh", raw, serial)
        config = self.api.parse_device_config({**raw, "serial": serial})
        for key in ("target_kh", "max_dosing_per_hour", "dosing_container_remaining",
                    "kh_tolerance", "dosing_container_warning"):
            config[key] = decode(key, raw, serial)
        if factor is None:
            config["ml_per_dkh"] = None
        else:
            config["ml_per_dkh"] = factor
            self._ml_per_dkh = factor
        if self.last_update_success and self.data is not None:
            self.async_set_updated_data({
                **self.data, "data": {**self.data.get("data", {}), **config}
            })
        else:
            self.async_update_listeners()

    async def _backfill_historical_data(self) -> None:
        """Backfill historical data if Home Assistant was offline."""
        try:
            # Look back up to 7 days for historical data
            start_date = dt_util.now() - timedelta(days=7)
            
            _LOGGER.info("Starting historical data backfill for device %s", self._device_id)
            
            historical_data = await self.api.get_historical_data(
                self._username,
                self._password,
                self._device_id,
                start_date,
            )
            
            all_parsed_data = []
            for daily_data in historical_data:
                parsed_data = self.api.parse_sensor_data(daily_data, self._ml_per_dkh)
                all_parsed_data.extend(parsed_data)
            
            if all_parsed_data:
                # Store historical data points in Home Assistant's recorder
                await self._store_historical_data(all_parsed_data)
                _LOGGER.info(
                    "Backfilled %d historical data points for device %s",
                    len(all_parsed_data),
                    self._device_id,
                )
            
        except Exception as exc:
            _LOGGER.warning("Failed to backfill historical data: %s", exc)

    async def _store_historical_data(self, data_points: list[dict[str, Any]]) -> None:
        """Store historical data points in Home Assistant."""
        from homeassistant.components.recorder import get_instance
        from homeassistant.components.recorder.models import StatisticData, StatisticMetaData
        from homeassistant.components.recorder.statistics import (
            async_add_external_statistics,
        )
        
        if not data_points:
            return
            
        recorder_instance = get_instance(self.hass)
        if not recorder_instance:
            _LOGGER.warning("Recorder not available for historical data storage")
            return

        # Create statistics metadata for each sensor
        statistics_meta = [
            StatisticMetaData(
                source=DOMAIN,
                statistic_id=f"{DOMAIN}:{self._device_id}_alkalinity",
                name="Alkalinity",
                unit_of_measurement="dKH",
                has_mean=True,
                has_sum=False,
            ),
            StatisticMetaData(
                source=DOMAIN,
                statistic_id=f"{DOMAIN}:{self._device_id}_ph",
                name="pH",
                unit_of_measurement="pH",
                has_mean=True,
                has_sum=False,
            ),
            StatisticMetaData(
                source=DOMAIN,
                statistic_id=f"{DOMAIN}:{self._device_id}_ph_o",
                name="pH(O)",
                unit_of_measurement="pH",
                has_mean=True,
                has_sum=False,
            ),
            StatisticMetaData(
                source=DOMAIN,
                statistic_id=f"{DOMAIN}:{self._device_id}_dosing",
                name="Dosing",
                unit_of_measurement="ml",
                has_mean=True,
                has_sum=True,
            ),
            StatisticMetaData(
                source=DOMAIN,
                statistic_id=f"{DOMAIN}:{self._device_id}_dkh_dosed",
                name="dKH Dosed",
                unit_of_measurement="dKH",
                has_mean=True,
                has_sum=False,
            ),
            StatisticMetaData(
                source=DOMAIN,
                statistic_id=f"{DOMAIN}:{self._device_id}_delta_ph",
                name="ΔpH",
                unit_of_measurement="pH",
                has_mean=True,
                has_sum=False,
            ),
        ]

        # Create statistics data for each sensor
        for meta in statistics_meta:
            # Extract sensor key: everything after "{device_id}_"
            prefix = f"{DOMAIN}:{self._device_id}_"
            sensor_key = meta["statistic_id"][len(prefix):]

            statistics_data = []
            for point in data_points:
                if sensor_key in point and point[sensor_key] is not None:
                    stat_data = StatisticData(
                        start=point["timestamp"],
                        mean=point[sensor_key],
                    )
                    if meta["has_sum"] and sensor_key == "dosing":
                        stat_data["sum"] = point[sensor_key]
                    statistics_data.append(stat_data)
            
            if statistics_data:
                async_add_external_statistics(
                    self.hass, meta, statistics_data
                )

    async def async_shutdown(self) -> None:
        """Shutdown the coordinator."""
        await self.api.close()

    def update_options(self) -> None:
        """Update coordinator options."""
        update_interval = timedelta(
            seconds=self.entry.options.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL)
        )
        self.update_interval = update_interval
