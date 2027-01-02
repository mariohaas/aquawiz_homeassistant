"""Explicit KH calibration actions."""
from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError

from .const import CONF_DEVICE_ID
from .control import AquaWizControl
from .settings import supports_writes


async def async_setup_entry(hass, entry, async_add_entities):
    if supports_writes(entry.data[CONF_DEVICE_ID]):
        async_add_entities([
            AquaWizCalibrationButton(entry.runtime_data, entry),
            AquaWizDisableCalibrationButton(entry.runtime_data, entry),
        ])


class AquaWizCalibrationButton(AquaWizControl, ButtonEntity):
    _attr_icon = "mdi:flask-check-outline"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, "kh_calibrate")

    @property
    def available(self):
        return super().available and self.coordinator.calibration_reference is not None

    async def async_press(self):
        value = self.coordinator.calibration_reference
        if value is None:
            raise HomeAssistantError("Enter a measured KH reference first.")
        # Consume the staged reference before awaiting: prevents a double-click
        # and requires a deliberate new entry for every calibration request.
        self.coordinator.calibration_reference = None
        self.coordinator.async_update_listeners()
        await self.coordinator.async_write_setting("kh_calibration", value)


class AquaWizDisableCalibrationButton(AquaWizControl, ButtonEntity):
    _attr_icon = "mdi:flask-remove-outline"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, "kh_calibration_disable")

    async def async_press(self):
        self.coordinator.calibration_reference = None
        self.coordinator.async_update_listeners()
        await self.coordinator.async_write_setting("kh_calibration", 0)
