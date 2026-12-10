"""Calendar platform for the GBL Basketball Calendar integration."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .api import GblGame
from .const import (
    ATTRIBUTION,
    BASE_URL,
    CONF_COMPETITIONS,
    CONF_NAME_LANGUAGE,
    CONF_TEAM_ID,
    DEFAULT_COMPETITIONS,
    DEFAULT_NAME_LANGUAGE,
    DOMAIN,
    TEAM_PATH,
    NameLanguage,
)
from .coordinator import GblCalendarConfigEntry, GblCalendarCoordinator

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GblCalendarConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the GBL calendar entity."""
    async_add_entities([GblCalendarEntity(entry.runtime_data, entry)])


def _to_local(value: datetime | date) -> datetime | date:
    """Convert timed events to the local time zone; keep all-day dates."""
    if isinstance(value, datetime):
        return dt_util.as_local(value)
    return value


def _comparable(value: datetime | date) -> datetime:
    """Return an aware datetime so timed and all-day games can be compared."""
    if isinstance(value, datetime):
        return value
    return dt_util.start_of_local_day(value)


class GblCalendarEntity(CoordinatorEntity[GblCalendarCoordinator], CalendarEntity):
    """A calendar with the selected games of one GBL team."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_attribution = ATTRIBUTION
    _attr_translation_key = "schedule"

    def __init__(
        self, coordinator: GblCalendarCoordinator, entry: GblCalendarConfigEntry
    ) -> None:
        """Initialize the calendar entity."""
        super().__init__(coordinator)
        self._entry = entry
        self._team_id: str = entry.data[CONF_TEAM_ID]
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Stoiximan GBL",
            model="Team schedule",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=(f"{BASE_URL}{TEAM_PATH}?idteam={self._team_id}&mode=3"),
        )

    @property
    def _language(self) -> NameLanguage:
        """Return the language picked for team names."""
        return NameLanguage(
            self._entry.options.get(CONF_NAME_LANGUAGE, DEFAULT_NAME_LANGUAGE)
        )

    def _games(self) -> list[GblGame]:
        """Return the games of the competitions the user picked."""
        selected = set(self._entry.options.get(CONF_COMPETITIONS, DEFAULT_COMPETITIONS))
        return [
            game for game in self.coordinator.data or [] if game.competition in selected
        ]

    def _next_game(self) -> GblGame | None:
        """Return the game that is on now, or the next one to start."""
        now = dt_util.now()
        for game in self._games():
            if _comparable(game.end) > now:
                return game
        return None

    def _to_event(self, game: GblGame) -> CalendarEvent:
        """Convert a game into a calendar event."""
        return CalendarEvent(
            start=_to_local(game.start),
            end=_to_local(game.end),
            summary=game.summary(self._language),
            description=game.description(),
            location=game.venue or None,
            uid=game.uid,
        )

    @property
    def event(self) -> CalendarEvent | None:
        """Return the current or next upcoming event."""
        game = self._next_game()
        return self._to_event(game) if game else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Expose details that make automations easier to write."""
        game = self._next_game()
        if game is None:
            return None
        home = game.home_id == self._team_id
        language = self._language
        return {
            "season": game.season,
            "competition": game.competition.value,
            "round": game.round_name,
            "opponent": game.away_display(language)
            if home
            else game.home_display(language),
            "home_away": "home" if home else "away",
            "venue": game.venue,
            "tv_channel": game.tv,
            "game_id": game.game_id,
        }

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        """Return all selected games that overlap the requested range."""
        return [
            self._to_event(game)
            for game in self._games()
            if _comparable(game.end) > start_date and _comparable(game.start) < end_date
        ]
