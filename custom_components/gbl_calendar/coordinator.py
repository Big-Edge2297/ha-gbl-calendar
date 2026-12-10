"""Data update coordinator for the GBL Basketball Calendar integration."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    PARSER_VERSION,
    GblApiError,
    GblClient,
    GblGame,
    LeagueIndex,
    Season,
    game_sort_key,
)
from .const import CONF_TEAM_ID, DOMAIN, STORAGE_VERSION, UPDATE_INTERVAL

_LOGGER = logging.getLogger(__name__)

type GblCalendarConfigEntry = ConfigEntry[GblCalendarCoordinator]


class GblCalendarCoordinator(DataUpdateCoordinator[list[GblGame]]):
    """Keep the followed team's games of this season and the last one up to date.

    Each refresh reads the list of seasons and the team's schedule for the
    current season: two requests. Last season is read once and then kept,
    because it no longer changes.

    The parsed schedule is cached on disk, so the calendar keeps working
    after a restart even when esake.gr cannot be reached.
    """

    config_entry: GblCalendarConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: GblCalendarConfigEntry,
        client: GblClient,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.client = client
        self.team_id: str = entry.data[CONF_TEAM_ID]
        self.store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}"
        )
        self.index: LeagueIndex | None = None
        self.seasons: dict[str, list[dict[str, Any]]] = {}
        self.last_fetched: str | None = None
        self.failed_seasons: list[str] = []

    async def _async_setup(self) -> None:
        """Load the cached schedule before the first refresh."""
        cached = await self.store.async_load()
        if not cached:
            return
        if cached.get("parser_version") == PARSER_VERSION:
            self.seasons = cached.get("seasons", {})
        if cached.get("index"):
            self.index = LeagueIndex.from_dict(cached["index"])
        self.last_fetched = cached.get("last_fetched")

    async def _async_update_data(self) -> list[GblGame]:
        """Fetch the schedule, falling back to the cache per season."""
        fetched_any = False
        try:
            self.index = await self.client.async_get_index()
            fetched_any = True
        except GblApiError as err:
            _LOGGER.debug("Could not refresh the list of seasons: %s", err)

        wanted: list[Season] = []
        if self.index is not None:
            wanted = [
                season
                for season in (self.index.current, self.index.previous)
                if season is not None
            ]

        self.failed_seasons = []
        for position, season in enumerate(wanted):
            # Last season is over, so it is only fetched when not cached yet.
            if position > 0 and season.name in self.seasons:
                continue
            try:
                games = await self.client.async_get_team_schedule(self.team_id, season)
            except GblApiError as err:
                _LOGGER.debug("Could not refresh season %s: %s", season.name, err)
                self.failed_seasons.append(season.name)
                continue
            fetched_any = True
            self.seasons[season.name] = [game.as_dict() for game in games]

        # Drop seasons that are no longer relevant to keep the cache small.
        if wanted:
            names = {season.name for season in wanted}
            self.seasons = {
                name: games for name, games in self.seasons.items() if name in names
            }

        if fetched_any:
            self.last_fetched = dt_util.utcnow().isoformat()
            await self.store.async_save(
                {
                    "parser_version": PARSER_VERSION,
                    "index": self.index.as_dict() if self.index else None,
                    "seasons": self.seasons,
                    "last_fetched": self.last_fetched,
                }
            )
        if not fetched_any or self.failed_seasons:
            if not self.seasons:
                raise UpdateFailed(
                    translation_domain=DOMAIN,
                    translation_key="update_failed",
                )
            _LOGGER.warning(
                "Could not reach esake.gr for every season, using the cached "
                "schedule from %s",
                self.last_fetched,
            )

        return self._build_games()

    def _build_games(self) -> list[GblGame]:
        """Turn the cached seasons into one sorted list of games."""
        games: dict[str, GblGame] = {}
        for season_games in self.seasons.values():
            for data in season_games:
                try:
                    game = GblGame.from_dict(data)
                except (KeyError, TypeError, ValueError):
                    _LOGGER.debug("Skipping a cached game that could not be read")
                    continue
                games[game.game_id] = game
        return sorted(games.values(), key=game_sort_key)
