"""Tests for the calendar entity, caching and diagnostics."""

from __future__ import annotations

from typing import Any

import aiohttp
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.gbl_calendar.api import PARSER_VERSION
from custom_components.gbl_calendar.const import (
    CONF_COMPETITIONS,
    CONF_NAME_LANGUAGE,
    DOMAIN,
    STORAGE_VERSION,
)
from custom_components.gbl_calendar.diagnostics import (
    async_get_config_entry_diagnostics,
)
from homeassistant.components.calendar import DOMAIN as CALENDAR_DOMAIN
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store

from .conftest import CURRENT, INDEX_URL, PREVIOUS, fixture, mock_cup, team_url

ENTITY_ID = "calendar.olympiacos_gbl"


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def _get_events(
    hass: HomeAssistant, start: str, end: str
) -> list[dict[str, Any]]:
    response = await hass.services.async_call(
        CALENDAR_DOMAIN,
        "get_events",
        {"entity_id": ENTITY_ID, "start_date_time": start, "end_date_time": end},
        blocking=True,
        return_response=True,
    )
    return response[ENTITY_ID]["events"]


def _calls(aioclient_mock: AiohttpClientMocker, championship: str) -> int:
    return sum(
        1
        for _, url, _, _ in aioclient_mock.mock_calls
        if url.query.get("idchampionship") == championship
    )


async def test_calendar_state_and_events(
    hass: HomeAssistant, mock_esake: AiohttpClientMocker, config_entry: MockConfigEntry
) -> None:
    """The entity shows the next game and lists games in a range."""
    await _setup(hass, config_entry)

    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.state == "off"
    assert state.attributes["message"] == "Olympiacos – PAOK"
    assert state.attributes["location"] == "SUNEL ARENA"
    # 13:00 in Athens is 11:00 UTC, shown in the test instance's US/Pacific time.
    assert state.attributes["start_time"] == "2026-12-13 03:00:00"
    assert state.attributes["competition"] == "league"
    assert state.attributes["round"] == "Round 10"
    assert state.attributes["opponent"] == "PAOK"
    assert state.attributes["home_away"] == "home"
    assert state.attributes["tv_channel"] == "SPORT FM TV"
    assert state.attributes["game_id"] == "92DA3A6C"
    assert state.attributes["season"] == "2026-2027"

    events = await _get_events(
        hass, "2026-12-01T00:00:00+00:00", "2027-01-15T00:00:00+00:00"
    )
    assert [event["summary"] for event in events] == [
        "Doxa Lefkadas 69–88 Olympiacos",
        "Olympiacos – PAOK",
        "AEK – Olympiacos",
        "Olympiacos – Mykonos",
        "Panathinaikos – Olympiacos",
        "Olympiacos – Vikos Falcons",
    ]
    assert events[-1]["start"] == "2027-01-10"  # tip-off still to be set

    entry = er.async_get(hass).async_get(ENTITY_ID)
    assert entry is not None
    assert entry.unique_id == config_entry.entry_id


async def test_away_game_attributes(
    hass: HomeAssistant,
    mock_esake: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer,
) -> None:
    """For an away game the opponent is the home team."""
    freezer.move_to("2027-01-01T00:00:00+00:00")
    await _setup(hass, config_entry)
    state = hass.states.get(ENTITY_ID)
    assert state.attributes["message"] == "Panathinaikos – Olympiacos"
    assert state.attributes["home_away"] == "away"
    assert state.attributes["opponent"] == "Panathinaikos"


async def test_last_season_and_playoffs(
    hass: HomeAssistant, mock_esake: AiohttpClientMocker, config_entry: MockConfigEntry
) -> None:
    """Last season's games, playoffs included, stay in the calendar."""
    await _setup(hass, config_entry)
    events = await _get_events(
        hass, "2026-06-01T00:00:00+00:00", "2026-06-30T00:00:00+00:00"
    )
    assert [event["summary"] for event in events][-1] == (
        "Olympiacos 89–85 Panathinaikos"
    )
    assert events[-1]["description"].startswith(
        "Stoiximan GBL Playoffs 2025-2026 · Finals, game 5"
    )


async def test_calendar_filters_by_competition(
    hass: HomeAssistant, mock_esake: AiohttpClientMocker
) -> None:
    """Only the competitions the user picked appear."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Olympiacos GBL",
        unique_id="00000002",
        data={"team_id": "00000002", "team_name": "Olympiacos"},
        options={CONF_COMPETITIONS: ["super_cup"], CONF_NAME_LANGUAGE: "el"},
    )
    await _setup(hass, entry)
    events = await _get_events(
        hass, "2025-07-01T00:00:00+00:00", "2027-07-01T00:00:00+00:00"
    )
    assert [event["summary"] for event in events] == [
        "ΟΛΥΜΠΙΑΚΟΣ 93–80 ΑΕΚ",
        "ΟΛΥΜΠΙΑΚΟΣ 101–96 ΠΑΟΚ",
    ]
    # Both Super Cup games are over, so there is no next game.
    state = hass.states.get(ENTITY_ID)
    assert state.state == "off"
    assert "message" not in state.attributes
    assert "opponent" not in state.attributes


async def test_last_season_is_fetched_once(
    hass: HomeAssistant, mock_esake: AiohttpClientMocker, config_entry: MockConfigEntry
) -> None:
    """A refresh asks only for the current season; last season is cached."""
    await _setup(hass, config_entry)
    assert _calls(mock_esake, CURRENT) == 1
    assert _calls(mock_esake, PREVIOUS) == 1

    await config_entry.runtime_data.async_refresh()
    assert _calls(mock_esake, CURRENT) == 2
    assert _calls(mock_esake, PREVIOUS) == 1


async def test_cache_survives_an_outage(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    hass_storage: dict[str, Any],
) -> None:
    """With esake.gr down, the calendar is built from the cached schedule."""
    aioclient_mock.get(INDEX_URL, text=fixture("results_index.html"))
    aioclient_mock.get(
        team_url(CURRENT), text=fixture("team_olympiacos_2026_2027.html")
    )
    aioclient_mock.get(
        team_url(PREVIOUS), text=fixture("team_olympiacos_2025_2026.html")
    )
    mock_cup(aioclient_mock)
    await _setup(hass, config_entry)
    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    stored = hass_storage[f"{DOMAIN}.{config_entry.entry_id}"]["data"]
    assert stored["parser_version"] == PARSER_VERSION
    assert set(stored["seasons"]) == {"2025-2026", "2026-2027"}

    aioclient_mock.clear_requests()
    aioclient_mock.get(INDEX_URL, exc=aiohttp.ClientError())
    aioclient_mock.get(team_url(CURRENT), exc=aiohttp.ClientError())
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.LOADED
    state = hass.states.get(ENTITY_ID)
    assert state.attributes["message"] == "Olympiacos – PAOK"


async def test_partial_outage_keeps_cached_season(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    """If only the team page fails, the cached season stays and the index updates."""
    aioclient_mock.get(INDEX_URL, text=fixture("results_index.html"))
    aioclient_mock.get(
        team_url(CURRENT), text=fixture("team_olympiacos_2026_2027.html")
    )
    aioclient_mock.get(
        team_url(PREVIOUS), text=fixture("team_olympiacos_2025_2026.html")
    )
    mock_cup(aioclient_mock)
    await _setup(hass, config_entry)
    coordinator = config_entry.runtime_data

    aioclient_mock.clear_requests()
    aioclient_mock.get(INDEX_URL, text=fixture("results_index.html"))
    aioclient_mock.get(team_url(CURRENT), status=503)
    await coordinator.async_refresh()

    assert coordinator.last_update_success
    assert coordinator.failed_seasons == ["2026-2027"]
    assert len(coordinator.data) == 28 + 33 + 3


async def test_no_cache_and_no_connection_fails(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    """Without a cache, an unreachable esake.gr means setup is retried later."""
    aioclient_mock.get(INDEX_URL, exc=aiohttp.ClientError())
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_old_parser_cache_is_refetched(
    hass: HomeAssistant,
    mock_esake: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    hass_storage: dict[str, Any],
) -> None:
    """A cache written by an older parser is ignored, so last season is re-read."""
    hass_storage[f"{DOMAIN}.{config_entry.entry_id}"] = {
        "version": STORAGE_VERSION,
        "key": f"{DOMAIN}.{config_entry.entry_id}",
        "data": {
            "parser_version": PARSER_VERSION - 1,
            "index": None,
            "seasons": {"2025-2026": []},
            "last_fetched": "2026-01-01T00:00:00+00:00",
        },
    }
    await _setup(hass, config_entry)
    assert _calls(mock_esake, PREVIOUS) == 1
    assert len(config_entry.runtime_data.data) == 28 + 33 + 3


async def test_unreadable_cached_games_are_skipped(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    hass_storage: dict[str, Any],
) -> None:
    """A damaged cached game is dropped instead of breaking the calendar."""
    store = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{config_entry.entry_id}")
    hass_storage[store.key] = {
        "version": STORAGE_VERSION,
        "key": store.key,
        "data": {
            "parser_version": PARSER_VERSION,
            "index": None,
            "seasons": {"2026-2027": [{"game_id": "X"}]},
            "last_fetched": None,
        },
    }
    aioclient_mock.get(INDEX_URL, exc=aiohttp.ClientError())
    await _setup(hass, config_entry)
    assert config_entry.runtime_data.data == []


async def test_diagnostics(
    hass: HomeAssistant, mock_esake: AiohttpClientMocker, config_entry: MockConfigEntry
) -> None:
    """Diagnostics summarise the cache and the games."""
    await _setup(hass, config_entry)
    diagnostics = await async_get_config_entry_diagnostics(hass, config_entry)
    assert diagnostics["current_season"] == "2026-2027"
    assert diagnostics["cached_seasons"] == {"2026-2027": 28, "2025-2026": 33}
    assert diagnostics["games_by_competition"] == {
        "league": 50,
        "super_cup": 2,
        "playoffs": 9,
        "cup": 3,
    }
    assert diagnostics["games_without_time"] == 13
    assert diagnostics["failed_seasons"] == []
    assert diagnostics["cup_enabled"] is True
    assert diagnostics["cached_cup_seasons"] == {"2026-2027": 0, "2025-2026": 3}
    assert diagnostics["failed_cup_seasons"] == []
    assert diagnostics["cup_last_fetched"] is not None


async def test_options_change_reloads(
    hass: HomeAssistant, mock_esake: AiohttpClientMocker, config_entry: MockConfigEntry
) -> None:
    """Changing the options reloads the entry, and removing it clears the cache."""
    await _setup(hass, config_entry)
    hass.config_entries.async_update_entry(
        config_entry,
        options={CONF_COMPETITIONS: ["playoffs"], CONF_NAME_LANGUAGE: "en"},
    )
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.LOADED
    assert hass.states.get(ENTITY_ID).state == "off"

    assert await hass.config_entries.async_remove(config_entry.entry_id)
    await hass.async_block_till_done()
