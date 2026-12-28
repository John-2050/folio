"""Battery sensor for Folio displays."""

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import PERCENTAGE

from . import DOMAIN
from .entity import FolioEntity


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([Battery(coordinator, key) for key in coordinator.data])


class Battery(FolioEntity, SensorEntity):
    _attr_name = "Battery"
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = PERCENTAGE

    def __init__(self, coordinator, key):
        super().__init__(coordinator, key, "battery")

    @property
    def native_value(self):
        row = self.coordinator.data[self.key]
        return (
            row.get("battery") if row.get("battery") is not None else row.get("estimated_battery")
        )
