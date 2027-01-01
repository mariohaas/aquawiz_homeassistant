"""Sensor platform for AquaWiz integration."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_USERNAME, UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import AquaWizConfigEntry
from .const import (
    ATTR_ALKALINITY,
    ATTR_DELTA_PH,
    ATTR_DKH_DOSED,
    ATTR_DOSING,
    ATTR_DOSING_CONTAINER_REMAINING,
    ATTR_DOSING_TODAY,
    ATTR_MAX_DOSING_PER_HOUR,
    ATTR_ML_PER_DKH,
    ATTR_PH,
    ATTR_PH_O,
    ATTR_TARGET_KH,
    ATTR_KH_TOLERANCE,
    ATTR_DOSING_CONTAINER_WARNING,
    ATTR_LIFE_FACTOR,
    ATTR_PROBE_STATUS,
    ATTR_FIRMWARE_VERSION,
    CONF_DEVICE_ID,
    DOMAIN,
)
from .coordinator import AquaWizDataUpdateCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AquaWizConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up AquaWiz sensor entities."""
    coordinator = entry.runtime_data

    sensors = [
        AquaWizAlkalinitySensor(coordinator, entry),
        AquaWizPhSensor(coordinator, entry),
        AquaWizPhOSensor(coordinator, entry),
        AquaWizDosingSensor(coordinator, entry),
        AquaWizDosingTodaySensor(coordinator, entry),
        AquaWizDkhDosedSensor(coordinator, entry),
        AquaWizDeltaPhSensor(coordinator, entry),
        AquaWizDosingContainerSensor(coordinator, entry),
        AquaWizMaxDosingPerHourSensor(coordinator, entry),
        AquaWizTargetKhSensor(coordinator, entry),
        AquaWizDoseFactorSensor(coordinator, entry),
        AquaWizKHToleranceSensor(coordinator, entry),
        AquaWizContainerWarningSensor(coordinator, entry),
        AquaWizLifeFactorSensor(coordinator, entry),
        AquaWizProbeStatusSensor(coordinator, entry),
        AquaWizFirmwareSensor(coordinator, entry),
    ]

    async_add_entities(sensors)


class AquaWizSensorEntity(CoordinatorEntity[AquaWizDataUpdateCoordinator], SensorEntity):
    """Base class for AquaWiz sensors."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: AquaWizDataUpdateCoordinator,
        entry: ConfigEntry,
        sensor_type: str,
        name: str | None,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        
        self._sensor_type = sensor_type
        self._device_id = entry.data[CONF_DEVICE_ID]
        self._username = entry.data[CONF_USERNAME]
        
        self._attr_unique_id = f"{self._device_id}_{sensor_type}"
        if name is not None:
            self._attr_name = name
        
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._device_id)},
            name=f"AquaWiz {self._device_id}",
            manufacturer="AquaWiz",
            model="Alkalinity Monitor",
            sw_version=(coordinator.data or {}).get("data", {}).get(ATTR_FIRMWARE_VERSION),
            configuration_url="https://www.aquawiz.net",
        )

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        return self.coordinator.last_update_success and self.coordinator.data is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return extra state attributes."""
        attrs = {}
        if self.coordinator.data:
            data = self.coordinator.data.get("data", {})
            if "timestamp" in data:
                timestamp = data["timestamp"]
                # Preserve the existing local wall-clock attribute for automation
                # compatibility; expose an unambiguous UTC timestamp as well.
                attrs["last_measurement"] = dt_util.as_local(timestamp).replace(tzinfo=None).isoformat()
                attrs["last_measurement_utc"] = timestamp.isoformat()
        return attrs


class AquaWizAlkalinitySensor(AquaWizSensorEntity):
    """Alkalinity sensor for AquaWiz."""

    def __init__(
        self, coordinator: AquaWizDataUpdateCoordinator, entry: ConfigEntry
    ) -> None:
        """Initialize the alkalinity sensor."""
        super().__init__(coordinator, entry, ATTR_ALKALINITY, "Alkalinity")
        
        self._attr_native_unit_of_measurement = "dKH"
        self._attr_device_class = SensorDeviceClass.PH
        self._attr_state_class = SensorStateClass.MEASUREMENT
        self._attr_icon = "mdi:test-tube"

    @property
    def native_value(self) -> float | None:
        """Return the state of the sensor."""
        if not self.coordinator.data:
            return None
        data = self.coordinator.data.get("data", {})
        return data.get(ATTR_ALKALINITY)


class AquaWizPhSensor(AquaWizSensorEntity):
    """pH sensor for AquaWiz."""

    def __init__(
        self, coordinator: AquaWizDataUpdateCoordinator, entry: ConfigEntry
    ) -> None:
        """Initialize the pH sensor."""
        super().__init__(coordinator, entry, ATTR_PH, "pH")
        
        self._attr_device_class = SensorDeviceClass.PH
        self._attr_state_class = SensorStateClass.MEASUREMENT
        self._attr_icon = "mdi:ph"

    @property
    def native_value(self) -> float | None:
        """Return the state of the sensor."""
        if not self.coordinator.data:
            return None
        data = self.coordinator.data.get("data", {})
        return data.get(ATTR_PH)


class AquaWizPhOSensor(AquaWizSensorEntity):
    """pH(O) sensor for AquaWiz."""

    def __init__(
        self, coordinator: AquaWizDataUpdateCoordinator, entry: ConfigEntry
    ) -> None:
        """Initialize the pH(O) sensor."""
        super().__init__(coordinator, entry, ATTR_PH_O, "pH(O)")
        
        self._attr_device_class = SensorDeviceClass.PH
        self._attr_state_class = SensorStateClass.MEASUREMENT
        self._attr_icon = "mdi:ph"

    @property
    def native_value(self) -> float | None:
        """Return the state of the sensor."""
        if not self.coordinator.data:
            return None
        data = self.coordinator.data.get("data", {})
        return data.get(ATTR_PH_O)


class AquaWizDosingSensor(AquaWizSensorEntity):
    """Dosing sensor for AquaWiz."""

    def __init__(
        self, coordinator: AquaWizDataUpdateCoordinator, entry: ConfigEntry
    ) -> None:
        """Initialize the dosing sensor."""
        super().__init__(coordinator, entry, ATTR_DOSING, "Dosing")
        
        self._attr_native_unit_of_measurement = UnitOfVolume.MILLILITERS
        self._attr_device_class = SensorDeviceClass.VOLUME
        self._attr_state_class = SensorStateClass.TOTAL_INCREASING
        self._attr_icon = "mdi:eyedropper-variant"

    @property
    def native_value(self) -> float | None:
        """Return the state of the sensor."""
        if not self.coordinator.data:
            return None
        data = self.coordinator.data.get("data", {})
        return data.get(ATTR_DOSING)


class AquaWizDosingTodaySensor(AquaWizSensorEntity):
    """Total dosing today sensor for AquaWiz."""

    def __init__(
        self, coordinator: AquaWizDataUpdateCoordinator, entry: ConfigEntry
    ) -> None:
        """Initialize the dosing today sensor."""
        super().__init__(coordinator, entry, ATTR_DOSING_TODAY, "Dosing Today")

        self._attr_native_unit_of_measurement = UnitOfVolume.MILLILITERS
        self._attr_device_class = SensorDeviceClass.VOLUME
        self._attr_state_class = SensorStateClass.TOTAL_INCREASING
        self._attr_icon = "mdi:calendar-today"

    @property
    def native_value(self) -> float | None:
        """Return the state of the sensor."""
        if not self.coordinator.data:
            return None
        data = self.coordinator.data.get("data", {})
        return data.get(ATTR_DOSING_TODAY)


class AquaWizDeltaPhSensor(AquaWizSensorEntity):
    """Delta pH sensor for AquaWiz."""

    def __init__(
        self, coordinator: AquaWizDataUpdateCoordinator, entry: ConfigEntry
    ) -> None:
        """Initialize the delta pH sensor."""
        super().__init__(coordinator, entry, ATTR_DELTA_PH, "ΔpH")
        
        self._attr_device_class = SensorDeviceClass.PH
        self._attr_state_class = SensorStateClass.MEASUREMENT
        self._attr_icon = "mdi:delta"

    @property
    def native_value(self) -> float | None:
        """Return the state of the sensor."""
        if not self.coordinator.data:
            return None
        data = self.coordinator.data.get("data", {})
        return data.get(ATTR_DELTA_PH)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return extra state attributes."""
        attrs = super().extra_state_attributes
        if self.coordinator.data:
            data = self.coordinator.data.get("data", {})
            ph = data.get(ATTR_PH)
            ph_o = data.get(ATTR_PH_O)
            if ph is not None and ph_o is not None:
                attrs["ph"] = ph
                attrs["ph_o"] = ph_o
                attrs["calculation"] = "pH - pH(O)"
        return attrs


class AquaWizDkhDosedSensor(AquaWizSensorEntity):
    """dKH dosed sensor for AquaWiz."""

    def __init__(
        self, coordinator: AquaWizDataUpdateCoordinator, entry: ConfigEntry
    ) -> None:
        """Initialize the dKH dosed sensor."""
        super().__init__(coordinator, entry, ATTR_DKH_DOSED, "dKH Dosed")

        self._attr_native_unit_of_measurement = "dKH"
        self._attr_state_class = SensorStateClass.MEASUREMENT
        self._attr_icon = "mdi:test-tube"

    @property
    def native_value(self) -> float | None:
        """Return the state of the sensor."""
        if not self.coordinator.data:
            return None
        data = self.coordinator.data.get("data", {})
        return data.get(ATTR_DKH_DOSED)


class AquaWizDosingContainerSensor(AquaWizSensorEntity):
    """Dosing container remaining sensor for AquaWiz."""

    def __init__(
        self, coordinator: AquaWizDataUpdateCoordinator, entry: ConfigEntry
    ) -> None:
        """Initialize the dosing container sensor."""
        super().__init__(coordinator, entry, ATTR_DOSING_CONTAINER_REMAINING, "Dosing Container Remaining")

        self._attr_native_unit_of_measurement = UnitOfVolume.MILLILITERS
        self._attr_device_class = SensorDeviceClass.VOLUME
        self._attr_state_class = SensorStateClass.MEASUREMENT
        self._attr_icon = "mdi:beaker-outline"

    @property
    def native_value(self) -> float | None:
        """Return the state of the sensor."""
        if not self.coordinator.data:
            return None
        data = self.coordinator.data.get("data", {})
        return data.get(ATTR_DOSING_CONTAINER_REMAINING)


class AquaWizMaxDosingPerHourSensor(AquaWizSensorEntity):
    """Maximum single dose; retain legacy unique ID for compatibility."""

    def __init__(
        self, coordinator: AquaWizDataUpdateCoordinator, entry: ConfigEntry
    ) -> None:
        """Initialize the max dosing per hour sensor."""
        super().__init__(coordinator, entry, ATTR_MAX_DOSING_PER_HOUR, None)
        self._attr_translation_key = ATTR_MAX_DOSING_PER_HOUR

        self._attr_native_unit_of_measurement = UnitOfVolume.MILLILITERS
        self._attr_state_class = SensorStateClass.MEASUREMENT
        self._attr_icon = "mdi:speedometer"

    @property
    def native_value(self) -> float | None:
        """Return the state of the sensor."""
        if not self.coordinator.data:
            return None
        data = self.coordinator.data.get("data", {})
        return data.get(ATTR_MAX_DOSING_PER_HOUR)


class AquaWizTargetKhSensor(AquaWizSensorEntity):
    """Target KH sensor for AquaWiz."""

    def __init__(
        self, coordinator: AquaWizDataUpdateCoordinator, entry: ConfigEntry
    ) -> None:
        """Initialize the target KH sensor."""
        super().__init__(coordinator, entry, ATTR_TARGET_KH, "Target KH")

        self._attr_native_unit_of_measurement = "dKH"
        self._attr_state_class = SensorStateClass.MEASUREMENT
        self._attr_icon = "mdi:target"

    @property
    def native_value(self) -> float | None:
        """Return the state of the sensor."""
        if not self.coordinator.data:
            return None
        data = self.coordinator.data.get("data", {})
        return data.get(ATTR_TARGET_KH)



class AquaWizDoseFactorSensor(AquaWizSensorEntity):
    """Report the configured volume per dKH, independent of actual dosing."""

    _attr_native_unit_of_measurement = "mL/dKH"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:eyedropper"

    def __init__(self, coordinator: AquaWizDataUpdateCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, ATTR_ML_PER_DKH, "Dosiermenge pro dKH")

    @property
    def native_value(self) -> float | None:
        return (self.coordinator.data or {}).get("data", {}).get(ATTR_ML_PER_DKH)


class AquaWizDiagnosticSensor(AquaWizSensorEntity):
    """Read-only diagnostic value with a translated name."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, entry, sensor_type):
        super().__init__(coordinator, entry, sensor_type, None)
        self._attr_translation_key = sensor_type

    @property
    def native_value(self) -> float | int | str | None:
        return (self.coordinator.data or {}).get("data", {}).get(self._sensor_type)


class AquaWizKHToleranceSensor(AquaWizDiagnosticSensor):
    _attr_native_unit_of_measurement = "dKH"
    _attr_icon = "mdi:plus-minus-variant"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, ATTR_KH_TOLERANCE)


class AquaWizContainerWarningSensor(AquaWizDiagnosticSensor):
    _attr_native_unit_of_measurement = UnitOfVolume.MILLILITERS
    _attr_device_class = SensorDeviceClass.VOLUME
    _attr_icon = "mdi:beaker-alert-outline"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, ATTR_DOSING_CONTAINER_WARNING)


class AquaWizLifeFactorSensor(AquaWizDiagnosticSensor):
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0
    _attr_icon = "mdi:heart-pulse"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, ATTR_LIFE_FACTOR)


class AquaWizProbeStatusSensor(AquaWizDiagnosticSensor):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["warning", "good", "error"]
    _attr_icon = "mdi:flask-outline"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, ATTR_PROBE_STATUS)


class AquaWizFirmwareSensor(AquaWizDiagnosticSensor):
    _attr_icon = "mdi:chip"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, ATTR_FIRMWARE_VERSION)
