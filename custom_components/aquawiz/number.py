"""Cloud-backed numeric settings and a local KH calibration reference."""
from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.exceptions import HomeAssistantError

from .const import CONF_DEVICE_ID
from .control import AquaWizControl
from .settings import SETTINGS, decode, encode_changes, maximum, supports_writes, validate_calibration


async def async_setup_entry(hass, entry, async_add_entities):
    """Add controls only for known device models."""
    if not supports_writes(entry.data[CONF_DEVICE_ID]):
        return
    coordinator = entry.runtime_data
    async_add_entities([
        *(AquaWizSettingNumber(coordinator, entry, setting) for setting in SETTINGS),
        AquaWizCalibrationReference(coordinator, entry),
    ])


class AquaWizSettingNumber(AquaWizControl, NumberEntity):
    """A number showing the readback from the AquaWiz cloud."""

    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator, entry, setting):
        super().__init__(coordinator, entry, setting.key)
        self.setting = setting
        self._attr_native_min_value = setting.minimum
        self._attr_native_max_value = maximum(setting, self.serial)
        self._attr_native_step = setting.step
        self._attr_native_unit_of_measurement = setting.unit
        self._attr_icon = setting.icon

    @property
    def native_value(self):
        return decode(self.setting.key, self.coordinator.kh_settings, self.serial)

    @property
    def available(self):
        if not super().available or self.native_value is None:
            return False
        try:
            encode_changes(
                self.setting.key, self.native_value, self.coordinator.kh_settings, self.serial
            )
        except ValueError:
            return False
        return True

    async def async_set_native_value(self, value: float):
        await self.coordinator.async_write_setting(self.setting.key, value)


class AquaWizCalibrationReference(AquaWizControl, NumberEntity):
    """Staged value only; entering a reference never calibrates the device."""

    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 2
    _attr_native_max_value = 20
    _attr_native_step = .001
    _attr_native_unit_of_measurement = "dKH"
    _attr_icon = "mdi:test-tube"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, "kh_calibration_reference")

    @property
    def native_value(self):
        return self.coordinator.calibration_reference

    async def async_set_native_value(self, value: float):
        try:
            if validate_calibration(value) == "0":
                raise ValueError("Reference must be positive")
        except ValueError as exc:
            raise HomeAssistantError("Enter a measured KH from 2 to 20 dKH.") from exc
        self.coordinator.calibration_reference = value
        self.coordinator.async_update_listeners()
