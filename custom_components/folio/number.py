"""Set a display's manual refresh interval."""

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import DOMAIN
from .entity import FolioEntity


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([Interval(coordinator, key, entry) for key in coordinator.data])


class Interval(FolioEntity, NumberEntity):
    _attr_name = "Refresh interval"
    _attr_native_min_value = 1
    _attr_native_max_value = 1440
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "min"
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator, key, entry):
        super().__init__(coordinator, key, "interval")
        self.entry = entry

    @property
    def native_value(self):
        return self.coordinator.data[self.key]["interval"] / 60

    async def async_set_native_value(self, value):
        async with async_get_clientsession(self.hass).post(
            self.entry.data["url"] + "/api/home-assistant/displays/" + self.key + "/settings",
            headers={"Authorization": "Bearer " + self.entry.data["token"]},
            json={"interval": int(value * 60)},
            timeout=10,
        ) as response:
            response.raise_for_status()
        await self.coordinator.async_request_refresh()
