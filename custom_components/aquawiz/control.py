"""Common settings controls attached to the existing device."""
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_DEVICE_ID, DOMAIN
from .coordinator import AquaWizDataUpdateCoordinator


class AquaWizControl(CoordinatorEntity[AquaWizDataUpdateCoordinator]):
    """Configuration entity for the already registered AquaWiz."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG
    _attr_should_poll = False

    def __init__(self, coordinator, entry, key):
        super().__init__(coordinator)
        self.serial = entry.data[CONF_DEVICE_ID]
        self._attr_unique_id = f"{self.serial}_control_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, self.serial)})

    @property
    def available(self):
        return super().available and self.coordinator.settings_read_utc is not None
