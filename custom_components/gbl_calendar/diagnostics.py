"""Diagnostics support for the GBL Basketball Calendar integration."""

from __future__ import annotations

from collections import Counter
from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import GblCalendarConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: GblCalendarConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry (no personal data is involved)."""
    coordinator = entry.runtime_data
    games = coordinator.data or []
    index = coordinator.index
    return {
        "data": dict(entry.data),
        "options": dict(entry.options),
        "last_update_success": coordinator.last_update_success,
        "last_fetched": coordinator.last_fetched,
        "failed_seasons": coordinator.failed_seasons,
        "cup_enabled": coordinator.cup_enabled,
        "cup_last_fetched": coordinator.cup_last_fetched,
        "failed_cup_seasons": coordinator.failed_cup_seasons,
        "cached_cup_seasons": {
            season: len(season_games)
            for season, season_games in coordinator.cup_seasons.items()
        },
        "current_season": index.current.name if index and index.current else None,
        "cached_seasons": {
            season: len(season_games)
            for season, season_games in coordinator.seasons.items()
        },
        "games_by_competition": dict(Counter(game.competition.value for game in games)),
        "games_without_time": sum(1 for game in games if game.all_day),
        "first_games": [
            {"uid": game.uid, "start": str(game.start)} for game in games[:5]
        ],
    }
