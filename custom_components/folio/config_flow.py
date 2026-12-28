"""Set up a Folio server."""

import voluptuous as vol
from aiohttp import ClientError
from homeassistant import config_entries
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import DOMAIN


class FolioFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_zeroconf(self, discovery_info):
        self.discovered_url = f"http://{discovery_info.host}:{discovery_info.port}"
        return await self.async_step_user()

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input:
            url = user_input["url"].rstrip("/")
            try:
                async with async_get_clientsession(self.hass).get(
                    url + "/api/home-assistant/displays",
                    headers={"Authorization": "Bearer " + user_input["token"]},
                    timeout=10,
                ) as response:
                    response.raise_for_status()
                    await response.json()
                await self.async_set_unique_id(url)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title="Folio", data={"url": url, "token": user_input["token"]}
                )
            except (ClientError, TimeoutError, ValueError):
                errors["base"] = "cannot_connect"
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required("url", default=getattr(self, "discovered_url", "")): str,
                    vol.Required("token"): str,
                }
            ),
            errors=errors,
        )
