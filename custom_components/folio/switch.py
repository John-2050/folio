"""Configure automatic refresh on a Folio display."""

from homeassistant.components.switch import SwitchEntity
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import DOMAIN
from .entity import FolioEntity


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([Automatic(coordinator, key, entry) for key in coordinator.data])


class Automatic(FolioEntity, SwitchEntity):
    _attr_name = "Automatic refresh"

    def __init__(self, coordinator, key, entry):
        super().__init__(coordinator, key, "automatic")
        self.entry = entry

    @property
    def is_on(self):
        return self.coordinator.data[self.key]["automatic"]

    async def change(self, value):
        async with async_get_clientsession(self.hass).post(
            self.entry.data["url"] + "/api/home-assistant/displays/" + self.key + "/settings",
            headers={"Authorization": "Bearer " + self.entry.data["token"]},
            json={"automatic": value},
            timeout=10,
        ) as response:
            response.raise_for_status()
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self, **kwargs):
        await self.change(True)

    async def async_turn_off(self, **kwargs):
        await self.change(False)
