"""Tests for the config and options flows."""

from __future__ import annotations

import aiohttp
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.gbl_calendar.const import (
    CONF_COMPETITIONS,
    CONF_NAME_LANGUAGE,
    CONF_TEAM_ID,
    CONF_TEAM_NAME,
    DOMAIN,
)
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from .conftest import INDEX_URL, OLYMPIACOS


async def test_user_flow(hass: HomeAssistant, mock_esake: AiohttpClientMocker) -> None:
    """A user picks a team and the kinds of games to show."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    team_field = next(
        key for key in result["data_schema"].schema if key == CONF_TEAM_ID
    )
    options = result["data_schema"].schema[team_field].config["options"]
    assert {"value": OLYMPIACOS, "label": "Olympiacos"} in options
    assert [option["label"] for option in options] == sorted(
        option["label"] for option in options
    )

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_TEAM_ID: OLYMPIACOS,
            CONF_COMPETITIONS: ["super_cup", "league"],
            CONF_NAME_LANGUAGE: "en",
        },
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Olympiacos GBL"
    assert result["data"] == {CONF_TEAM_ID: OLYMPIACOS, CONF_TEAM_NAME: "Olympiacos"}
    # Stored in a stable order regardless of the order picked.
    assert result["options"] == {
        CONF_COMPETITIONS: ["league", "super_cup"],
        CONF_NAME_LANGUAGE: "en",
    }
    assert result["result"].unique_id == OLYMPIACOS


async def test_user_flow_validation(
    hass: HomeAssistant, mock_esake: AiohttpClientMocker
) -> None:
    """A team from the list and at least one kind of game are required."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_TEAM_ID: OLYMPIACOS, CONF_COMPETITIONS: [], CONF_NAME_LANGUAGE: "en"},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_COMPETITIONS: "no_competitions"}

    flow = hass.config_entries.flow._progress[result["flow_id"]]
    result = await flow.async_step_user(
        {
            CONF_TEAM_ID: "FFFFFFFF",
            CONF_COMPETITIONS: ["league"],
            CONF_NAME_LANGUAGE: "en",
        }
    )
    assert result["errors"] == {CONF_TEAM_ID: "unknown_team"}


async def test_user_flow_cannot_connect(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Without the list of teams the flow stops with a clear reason."""
    aioclient_mock.get(INDEX_URL, exc=aiohttp.ClientError())
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "cannot_connect"


async def test_same_team_twice_aborts(
    hass: HomeAssistant, mock_esake: AiohttpClientMocker, config_entry: MockConfigEntry
) -> None:
    """Each team gets one calendar."""
    config_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_TEAM_ID: OLYMPIACOS,
            CONF_COMPETITIONS: ["league"],
            CONF_NAME_LANGUAGE: "en",
        },
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options_flow(
    hass: HomeAssistant, mock_esake: AiohttpClientMocker, config_entry: MockConfigEntry
) -> None:
    """Competitions and the name language can be changed later."""
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_COMPETITIONS: [], CONF_NAME_LANGUAGE: "en"}
    )
    assert result["errors"] == {CONF_COMPETITIONS: "no_competitions"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_COMPETITIONS: ["playoffs", "league"], CONF_NAME_LANGUAGE: "el"},
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert config_entry.options == {
        CONF_COMPETITIONS: ["league", "playoffs"],
        CONF_NAME_LANGUAGE: "el",
    }
