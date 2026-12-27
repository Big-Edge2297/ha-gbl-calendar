"""Greek Cup schedule from the Hellenic Basketball Federation's results app.

The Greek Cup is not run by the league, so it is not on esake.gr. The
federation's app at apps.basket.gr lists it instead, in three layers:

- the season page lists the Cup's stages and, for each stage, its groups,
- each group lists its rounds ("matchweeks"), and
- each round lists its games: date, time, venue, teams and score.

Teams there have no id, only a name such as "ΟΛΥΜΠΙΑΚΟΣ ΚΑΕ", so they are
matched to esake.gr teams by name (see CUP_TEAM_RULES). Games have no id
either, so each gets one built from its stage, group, round and teams.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
import hashlib
import json
import logging
import re
import socket
from zoneinfo import ZoneInfo

import aiohttp

from .api import (
    GblApiError,
    GblGame,
    Season,
    Team,
    clean_team_name,
    game_sort_key,
    html_text,
    normalize_words,
)
from .const import (
    API_TIMEOUT,
    CUP_BASE_URL,
    CUP_COMPETITION_ID,
    CUP_SEASON_OFFSET,
    CUP_TEAM_RULES,
    LEAGUE_TIME_ZONE,
    Competition,
)

_LOGGER = logging.getLogger(__name__)

_TIME_ZONE = ZoneInfo(LEAGUE_TIME_ZONE)

_STAGE_SELECT = re.compile(
    r'<select[^>]*id="competition_season_stage_id"[^>]*>(.*?)</select>', re.S
)
_GROUP_ID = re.compile(r'data-group-id="(\d+)"')
_GROUP_NAME = re.compile(
    r'group-header-tab[^>]*data-group-id="(\d+)"[^>]*>(.*?)</div>', re.S
)
_OPTION = re.compile(r'<option value="(\d+)"[^>]*>(.*?)</option>', re.S)
_CARD_SPLIT = re.compile(r'<div class="match-card">')
_INFO_ROW = re.compile(r'match-card-info-row">(.*?)</div>', re.S)
_SCORE_ROW = re.compile(
    r'match-card-score-first-column">(.*?)</div>\s*'
    r'<div class="match-card-score-second-column">(.*?)</div>',
    re.S,
)
_DATE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
_TIME = re.compile(r"^(\d{1,2}):(\d{2})$")
_COMPANY = frozenset({"ΚΑΕ"})


def cup_season_id(season: Season) -> int:
    """Return the app's id for a season: 2026-2027 is season 12."""
    return season.start_year - CUP_SEASON_OFFSET


def cup_page_url(season: Season, stage_id: str | None = None) -> str:
    """Return the Cup page of a season, or of one of its stages."""
    url = (
        f"{CUP_BASE_URL}/iframe/seasons/{cup_season_id(season)}/standings"
        f"?competition_id={CUP_COMPETITION_ID}"
    )
    if stage_id:
        url = f"{url}&competition_season_stage_id={stage_id}"
    return url


@dataclass(frozen=True, slots=True)
class CupMatch:
    """One Cup game as the federation's app shows it."""

    stage_id: str
    group_id: str
    matchweek_id: str
    round_label: str
    phase: str
    start: datetime | date
    venue: str
    home_name: str
    away_name: str
    home_score: int | None
    away_score: int | None


def parse_stages(html: str) -> list[tuple[str, str]]:
    """Return the (id, name) of each stage listed on a season page."""
    select = _STAGE_SELECT.search(html)
    if not select:
        return []
    stages = {
        value: html_text(label) for value, label in _OPTION.findall(select.group(1))
    }
    return list(stages.items())


def parse_groups(html: str) -> list[tuple[str, str]]:
    """Return the (id, name) of each group on a stage page, in page order.

    A stage with a single group has no group tabs, so its group has no name.
    """
    names = {group: html_text(name) for group, name in _GROUP_NAME.findall(html)}
    return [
        (group, names.get(group, ""))
        for group in dict.fromkeys(_GROUP_ID.findall(html))
    ]


def pick_phase(stage_name: str, group_name: str) -> str:
    """Return the phase of a group: its own name or its stage's ("Β' ΦΑΣΗ").

    Phases are stages in some seasons and groups in others; groups that are
    not phases are named after leagues ("ΣΩΜΑΤΕΙΑ NATIONAL LEAGUE 1").
    """
    for name in (group_name, stage_name):
        if "ΦΑΣΗ" in normalize_words(name):
            return name
    return ""


def _json_html(text: str) -> str:
    """Return the HTML the app sends inside its JSON answers."""
    try:
        data = json.loads(text)
    except ValueError as err:
        raise GblApiError("apps.basket.gr sent something that is not JSON") from err
    if not isinstance(data, dict) or not isinstance(data.get("html"), str):
        raise GblApiError("apps.basket.gr sent JSON without a page")
    return data["html"]


def parse_matchweeks(text: str) -> list[tuple[str, str]]:
    """Return the (id, name) of each round of a group."""
    return [
        (value, html_text(label)) for value, label in _OPTION.findall(_json_html(text))
    ]


def _parse_start(raw_date: str, raw_time: str) -> datetime | date | None:
    """Parse "21/02/2026" and "20:00" (Greek time) into a UTC start."""
    found = _DATE.match(raw_date)
    if not found:
        return None
    try:
        day = date(int(found.group(3)), int(found.group(2)), int(found.group(1)))
    except ValueError:
        return None
    clock = _TIME.match(raw_time)
    # A missing time, or midnight, means the tip-off is not set yet.
    if not clock or (clock.group(1), clock.group(2)) in {("0", "00"), ("00", "00")}:
        return day
    try:
        local = datetime(
            day.year,
            day.month,
            day.day,
            int(clock.group(1)),
            int(clock.group(2)),
            tzinfo=_TIME_ZONE,
        )
    except ValueError:
        return day
    return local.astimezone(UTC)


def _score(fragment: str) -> int | None:
    """Return a score, or None while the game is not played."""
    text = html_text(fragment)
    return int(text) if text.isdigit() else None


def parse_matches(
    text: str,
    *,
    stage_id: str,
    group_id: str,
    matchweek_id: str,
    round_label: str,
    phase: str = "",
) -> list[CupMatch]:
    """Parse the games of one round. The first team listed is the home team."""
    matches = []
    for card in _CARD_SPLIT.split(_json_html(text))[1:]:
        info = [html_text(row) for row in _INFO_ROW.findall(card)]
        sides = _SCORE_ROW.findall(card)
        if len(info) < 2 or len(sides) != 2:
            _LOGGER.debug("Skipping a Cup game that could not be parsed")
            continue
        start = _parse_start(info[0], info[1])
        home, away = html_text(sides[0][0]), html_text(sides[1][0])
        if start is None or not home or not away:
            _LOGGER.debug("Skipping a Cup game without a date or teams")
            continue
        matches.append(
            CupMatch(
                stage_id=stage_id,
                group_id=group_id,
                matchweek_id=matchweek_id,
                round_label=round_label,
                phase=phase,
                start=start,
                venue=info[2] if len(info) > 2 else "",
                home_name=home,
                away_name=away,
                home_score=_score(sides[0][1]),
                away_score=_score(sides[1][1]),
            )
        )
    return matches


class TeamMatcher:
    """Tell which esake.gr team a Cup team name belongs to."""

    def __init__(self, teams: Iterable[Team]) -> None:
        """Build the rules for the given teams."""
        self._names: dict[str, str] = {}
        self._rules: list[tuple[str, frozenset[str]]] = []
        for team in teams:
            self._names[team.team_id] = team.name
            rules = CUP_TEAM_RULES.get(team.team_id)
            if rules is None:
                words = normalize_words(team.name)
                rules = (frozenset({words[0], *_COMPANY}),) if words else ()
            self._rules.extend((team.team_id, rule) for rule in rules)

    def match(self, cup_name: str) -> str | None:
        """Return the team id for a Cup team name, or None for other clubs."""
        words = set(normalize_words(cup_name))
        for team_id, rule in self._rules:
            if rule <= words:
                return team_id
        return None

    def esake_name(self, team_id: str) -> str | None:
        """Return the team's name as esake.gr writes it."""
        return self._names.get(team_id)


def _display_name(cup_name: str) -> str:
    """Tidy a Cup name: drop the "ΚΑΕ" (basketball company) word."""
    cleaned = clean_team_name(cup_name)
    words = [word for word in cleaned.split() if normalize_words(word) != ["ΚΑΕ"]]
    return " ".join(words) or cleaned


def _game_id(season: Season, match: CupMatch) -> str:
    """Build an id that stays the same when a game's date or time changes."""
    key = "|".join(
        [
            season.name,
            match.stage_id,
            match.group_id,
            match.matchweek_id,
            " ".join(normalize_words(match.home_name)),
            " ".join(normalize_words(match.away_name)),
        ]
    )
    return "C" + hashlib.sha256(key.encode()).hexdigest()[:9].upper()


def cup_games_for_team(
    matches: Iterable[CupMatch],
    team_id: str,
    matcher: TeamMatcher,
    season: Season,
) -> list[GblGame]:
    """Turn the Cup games of one team into calendar games."""
    games = []
    for match in matches:
        home_id = matcher.match(match.home_name)
        away_id = matcher.match(match.away_name)
        if team_id not in (home_id, away_id):
            continue

        def name(team: str | None, cup_name: str) -> str:
            if team:
                return matcher.esake_name(team) or _display_name(cup_name)
            return _display_name(cup_name)

        games.append(
            GblGame(
                game_id=_game_id(season, match),
                season=season.name,
                competition=Competition.CUP,
                round_label=match.round_label,
                start=match.start,
                venue=match.venue,
                tv="",
                home_id=home_id or "",
                home_name=name(home_id, match.home_name),
                away_id=away_id or "",
                away_name=name(away_id, match.away_name),
                home_score=match.home_score,
                away_score=match.away_score,
                link=cup_page_url(season, match.stage_id),
                phase=match.phase,
            )
        )
    games.sort(key=game_sort_key)
    return games


class CupClient:
    """Read the men's Greek Cup from apps.basket.gr."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        """Initialize the client with Home Assistant's shared session."""
        self._session = session

    async def _get(self, url: str) -> str | None:
        """Fetch a page; return None when it does not exist (yet)."""
        try:
            async with asyncio.timeout(API_TIMEOUT):
                response = await self._session.get(url)
                if response.status == 404:
                    return None
                response.raise_for_status()
                return await response.text(encoding="utf-8", errors="replace")
        except TimeoutError as err:
            raise GblApiError(f"Timed out fetching {url}") from err
        except (aiohttp.ClientError, socket.gaierror) as err:
            raise GblApiError(f"Error fetching {url}: {err}") from err

    async def _get_required(self, url: str) -> str:
        """Fetch a page that should exist."""
        text = await self._get(url)
        if text is None:
            raise GblApiError(f"{url} was not found")
        return text

    async def async_get_matches(self, season: Season) -> list[CupMatch]:
        """Return every game of a season's Cup, or none if it is not listed yet."""
        page = await self._get(cup_page_url(season))
        if page is None:
            return []
        stages = parse_stages(page)
        if not stages:
            raise GblApiError("apps.basket.gr listed no Cup stages")

        matches: list[CupMatch] = []
        for stage_id, stage_name in stages:
            stage_page = await self._get_required(cup_page_url(season, stage_id))
            for group_id, group_name in parse_groups(stage_page):
                phase = pick_phase(stage_name, group_name)
                rounds = parse_matchweeks(
                    await self._get_required(
                        f"{CUP_BASE_URL}/iframe/groups/{group_id}/standings"
                    )
                )
                for matchweek_id, label in rounds:
                    text = await self._get_required(
                        f"{CUP_BASE_URL}/iframe/matchweeks/{matchweek_id}/matches"
                    )
                    matches.extend(
                        parse_matches(
                            text,
                            stage_id=stage_id,
                            group_id=group_id,
                            matchweek_id=matchweek_id,
                            round_label=label,
                            phase=phase,
                        )
                    )
        return matches
