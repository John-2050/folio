"""Common Folio display entity."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import DOMAIN


class FolioEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, key, kind):
        super().__init__(coordinator)
        self.key = key
        self._attr_unique_id = f"{key}_{kind}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, key)},
            name=coordinator.data[key]["name"],
            manufacturer="Folio",
            model="E-paper display",
        )

    @property
    def available(self):
        return super().available and self.key in self.coordinator.data
