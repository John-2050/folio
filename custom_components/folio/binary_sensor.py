"""Availability of Folio displays."""

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity

from . import DOMAIN
from .entity import FolioEntity


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([Online(coordinator, key) for key in coordinator.data])


class Online(FolioEntity, BinarySensorEntity):
    _attr_name = "Online"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, coordinator, key):
        super().__init__(coordinator, key, "online")

    @property
    def is_on(self):
        return self.coordinator.data[self.key]["online"]
