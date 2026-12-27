"""Data update coordinator for the GBL Basketball Calendar integration."""

from __future__ import annotations

from datetime import datetime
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
from .const import (
    CONF_COMPETITIONS,
    CONF_TEAM_ID,
    CUP_UPDATE_INTERVAL,
    DEFAULT_COMPETITIONS,
    DOMAIN,
    STORAGE_VERSION,
    UPDATE_INTERVAL,
    Competition,
)
from .cup import CupClient, TeamMatcher, cup_games_for_team

_LOGGER = logging.getLogger(__name__)

type GblCalendarConfigEntry = ConfigEntry[GblCalendarCoordinator]


class GblCalendarCoordinator(DataUpdateCoordinator[list[GblGame]]):
    """Keep the followed team's games of this season and the last one up to date.

    Each refresh reads the list of seasons and the team's schedule for the
    current season from esake.gr: two requests. When the Greek Cup is picked,
    its games are read from apps.basket.gr every 12 hours. Last season's
    league and Cup games are read once and then kept, because they no longer
    change.

    The parsed schedule is cached on disk, so the calendar keeps working
    after a restart even when a site cannot be reached.
    """

    config_entry: GblCalendarConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: GblCalendarConfigEntry,
        client: GblClient,
        cup_client: CupClient,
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
        self.cup_client = cup_client
        self.team_id: str = entry.data[CONF_TEAM_ID]
        self.store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}"
        )
        self.index: LeagueIndex | None = None
        self.seasons: dict[str, list[dict[str, Any]]] = {}
        self.cup_seasons: dict[str, list[dict[str, Any]]] = {}
        self.last_fetched: str | None = None
        self.cup_last_fetched: str | None = None
        self.failed_seasons: list[str] = []
        self.failed_cup_seasons: list[str] = []

    @property
    def cup_enabled(self) -> bool:
        """Return True when the user picked the Greek Cup."""
        selected = self.config_entry.options.get(
            CONF_COMPETITIONS, DEFAULT_COMPETITIONS
        )
        return Competition.CUP in selected

    async def _async_setup(self) -> None:
        """Load the cached schedule before the first refresh."""
        cached = await self.store.async_load()
        if not cached:
            return
        if cached.get("parser_version") == PARSER_VERSION:
            self.seasons = cached.get("seasons", {})
            self.cup_seasons = cached.get("cup_seasons", {})
            self.cup_last_fetched = cached.get("cup_last_fetched")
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

        cup_fetched = await self._async_update_cup(wanted)

        # Drop seasons that are no longer relevant to keep the cache small.
        if wanted:
            names = {season.name for season in wanted}
            self.seasons = {
                name: games for name, games in self.seasons.items() if name in names
            }
            self.cup_seasons = {
                name: games
                for name, games in self.cup_seasons.items()
                if name in names and self.cup_enabled
            }

        if fetched_any or cup_fetched:
            if fetched_any:
                self.last_fetched = dt_util.utcnow().isoformat()
            await self.store.async_save(
                {
                    "parser_version": PARSER_VERSION,
                    "index": self.index.as_dict() if self.index else None,
                    "seasons": self.seasons,
                    "cup_seasons": self.cup_seasons,
                    "last_fetched": self.last_fetched,
                    "cup_last_fetched": self.cup_last_fetched,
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

    def _cup_due(self) -> bool:
        """Return True when the current season's Cup should be read again."""
        if self.cup_last_fetched is None:
            return True
        try:
            last = datetime.fromisoformat(self.cup_last_fetched)
        except ValueError:
            return True
        # A little slack so a 6-hour refresh just short of 12 hours still counts.
        return dt_util.utcnow() - last >= CUP_UPDATE_INTERVAL - UPDATE_INTERVAL / 6

    async def _async_update_cup(self, wanted: list[Season]) -> bool:
        """Read the team's Greek Cup games; return True if anything was read.

        A Cup outage never fails the update: the league calendar is kept and
        the last cached Cup games stay.
        """
        self.failed_cup_seasons = []
        if not self.cup_enabled or self.index is None:
            return False
        matcher = TeamMatcher(self.index.teams)
        fetched = False
        for position, season in enumerate(wanted):
            cached = season.name in self.cup_seasons
            if position > 0 and cached:
                continue
            if position == 0 and cached and not self._cup_due():
                continue
            try:
                matches = await self.cup_client.async_get_matches(season)
            except GblApiError as err:
                _LOGGER.debug("Could not refresh the %s Cup: %s", season.name, err)
                self.failed_cup_seasons.append(season.name)
                continue
            games = cup_games_for_team(matches, self.team_id, matcher, season)
            self.cup_seasons[season.name] = [game.as_dict() for game in games]
            fetched = True
            if position == 0:
                self.cup_last_fetched = dt_util.utcnow().isoformat()
        return fetched

    def _build_games(self) -> list[GblGame]:
        """Turn the cached seasons into one sorted list of games."""
        games: dict[str, GblGame] = {}
        stored = [*self.seasons.values()]
        if self.cup_enabled:
            stored.extend(self.cup_seasons.values())
        for season_games in stored:
            for data in season_games:
                try:
                    game = GblGame.from_dict(data)
                except (KeyError, TypeError, ValueError):
                    _LOGGER.debug("Skipping a cached game that could not be read")
                    continue
                games[game.game_id] = game
        return sorted(games.values(), key=game_sort_key)
