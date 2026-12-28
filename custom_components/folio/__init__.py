"""Folio local display integration."""

from datetime import timedelta

from aiohttp import ClientError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

DOMAIN = "folio"
PLATFORMS = ["sensor", "binary_sensor", "button", "number", "switch"]


async def async_setup_entry(hass, entry):
    session = async_get_clientsession(hass)

    async def fetch():
        try:
            async with session.get(
                entry.data["url"] + "/api/home-assistant/displays",
                headers={"Authorization": "Bearer " + entry.data["token"]},
                timeout=10,
            ) as response:
                response.raise_for_status()
                data = await response.json()
                return {item["id"]: item for item in data["displays"]}
        except (ClientError, TimeoutError, ValueError) as exc:
            raise UpdateFailed("Could not reach Folio") from exc

    coordinator = DataUpdateCoordinator(
        hass,
        logger=__import__("logging").getLogger(__name__),
        name="Folio",
        update_method=fetch,
        update_interval=timedelta(seconds=60),
    )
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    if await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data[DOMAIN].pop(entry.entry_id, None)
        return True
    return False
