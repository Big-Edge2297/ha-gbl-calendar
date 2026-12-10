"""Config flow for the GBL Basketball Calendar integration."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .api import GblApiError, GblClient, Team
from .const import (
    ALL_COMPETITIONS,
    CONF_COMPETITIONS,
    CONF_NAME_LANGUAGE,
    CONF_TEAM_ID,
    CONF_TEAM_NAME,
    DEFAULT_COMPETITIONS,
    DEFAULT_NAME_LANGUAGE,
    DOMAIN,
    NameLanguage,
)
from .coordinator import GblCalendarConfigEntry

COMPETITION_SELECTOR = SelectSelector(
    SelectSelectorConfig(
        options=ALL_COMPETITIONS,
        multiple=True,
        mode=SelectSelectorMode.LIST,
        translation_key=CONF_COMPETITIONS,
    )
)

LANGUAGE_SELECTOR = SelectSelector(
    SelectSelectorConfig(
        options=[language.value for language in NameLanguage],
        mode=SelectSelectorMode.LIST,
        translation_key=CONF_NAME_LANGUAGE,
    )
)


def _ordered(selected: list[str]) -> list[str]:
    """Keep the stored selection in a stable order."""
    return [competition for competition in ALL_COMPETITIONS if competition in selected]


def _options_schema(competitions: list[str], language: str) -> dict[Any, Any]:
    """Return the fields shared by setup and the options."""
    return {
        vol.Required(CONF_COMPETITIONS, default=competitions): COMPETITION_SELECTOR,
        vol.Required(CONF_NAME_LANGUAGE, default=language): LANGUAGE_SELECTOR,
    }


class GblCalendarConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the setup of a GBL team calendar."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the flow."""
        self._teams: list[Team] = []

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask which team to follow and which games to include."""
        if not self._teams:
            client = GblClient(async_get_clientsession(self.hass))
            try:
                index = await client.async_get_index()
            except GblApiError:
                return self.async_abort(reason="cannot_connect")
            self._teams = sorted(index.teams, key=lambda team: team.display_name())

        errors: dict[str, str] = {}
        if user_input is not None:
            team = next(
                (t for t in self._teams if t.team_id == user_input[CONF_TEAM_ID]),
                None,
            )
            selected = _ordered(user_input[CONF_COMPETITIONS])
            if team is None:
                errors[CONF_TEAM_ID] = "unknown_team"
            elif not selected:
                errors[CONF_COMPETITIONS] = "no_competitions"
            else:
                await self.async_set_unique_id(team.team_id)
                self._abort_if_unique_id_configured()
                name = team.display_name()
                return self.async_create_entry(
                    title=f"{name} GBL",
                    data={CONF_TEAM_ID: team.team_id, CONF_TEAM_NAME: name},
                    options={
                        CONF_COMPETITIONS: selected,
                        CONF_NAME_LANGUAGE: user_input[CONF_NAME_LANGUAGE],
                    },
                )

        defaults = user_input or {}
        team_selector = SelectSelector(
            SelectSelectorConfig(
                options=[
                    SelectOptionDict(value=team.team_id, label=team.display_name())
                    for team in self._teams
                ],
                mode=SelectSelectorMode.DROPDOWN,
            )
        )
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_TEAM_ID, default=defaults.get(CONF_TEAM_ID, vol.UNDEFINED)
                ): team_selector,
                **_options_schema(
                    defaults.get(CONF_COMPETITIONS, DEFAULT_COMPETITIONS),
                    defaults.get(CONF_NAME_LANGUAGE, DEFAULT_NAME_LANGUAGE),
                ),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: GblCalendarConfigEntry,
    ) -> GblCalendarOptionsFlow:
        """Return the options flow."""
        return GblCalendarOptionsFlow()


class GblCalendarOptionsFlow(OptionsFlow):
    """Change which games are shown and how team names are written."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the options."""
        errors: dict[str, str] = {}
        if user_input is not None:
            selected = _ordered(user_input[CONF_COMPETITIONS])
            if selected:
                return self.async_create_entry(
                    data={
                        CONF_COMPETITIONS: selected,
                        CONF_NAME_LANGUAGE: user_input[CONF_NAME_LANGUAGE],
                    }
                )
            errors[CONF_COMPETITIONS] = "no_competitions"

        options = self.config_entry.options
        schema = vol.Schema(
            _options_schema(
                options.get(CONF_COMPETITIONS, DEFAULT_COMPETITIONS),
                options.get(CONF_NAME_LANGUAGE, DEFAULT_NAME_LANGUAGE),
            )
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
