"""Refresh a Folio display."""

from homeassistant.components.button import ButtonEntity
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import DOMAIN
from .entity import FolioEntity


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([Refresh(coordinator, key, entry) for key in coordinator.data])


class Refresh(FolioEntity, ButtonEntity):
    _attr_name = "Refresh"

    def __init__(self, coordinator, key, entry):
        super().__init__(coordinator, key, "refresh")
        self.entry = entry

    async def async_press(self):
        session = async_get_clientsession(self.hass)
        async with session.post(
            self.entry.data["url"] + "/api/home-assistant/displays/" + self.key + "/refresh",
            headers={"Authorization": "Bearer " + self.entry.data["token"]},
            timeout=10,
        ) as response:
            response.raise_for_status()
