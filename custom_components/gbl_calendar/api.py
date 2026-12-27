"""Client and parsers for the Stoiximan GBL schedule on esake.gr.

esake.gr has no public API, so the schedule is read from two of its pages:

- the results page, for the list of seasons and the teams of this season, and
- a team's schedule page, which lists every game of that team in one season:
  regular season, playoffs and the Super Cup.

Times on esake.gr are Greek local time and dates have no year, so both are
worked out here and every start time is returned in UTC.
"""

from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from html import unescape
import logging
import re
import socket
from typing import Any
import unicodedata
from zoneinfo import ZoneInfo

import aiohttp

from .const import (
    API_TIMEOUT,
    BASE_URL,
    COMPETITION_NAMES,
    GAME_DURATION,
    GAME_PATH,
    LEAGUE_TIME_ZONE,
    PLAYOFF_ROUNDS,
    RESULTS_PATH,
    TEAM_NAMES_EN,
    TEAM_PATH,
    Competition,
    NameLanguage,
)

_LOGGER = logging.getLogger(__name__)

# Bump when the parsed format changes, so cached seasons are fetched again.
PARSER_VERSION = 2

_TIME_ZONE = ZoneInfo(LEAGUE_TIME_ZONE)

# Upper-case, accent-free month prefixes as esake.gr abbreviates them
# ("Σεπ", "Μαρτ", "Μαϊ", "Ιουν"). Longer prefixes first so June and July
# are told apart.
_MONTHS: tuple[tuple[str, int], ...] = (
    ("ΙΟΥΝ", 6),
    ("ΙΟΥΛ", 7),
    ("ΙΑΝ", 1),
    ("ΦΕΒ", 2),
    ("ΜΑΡ", 3),
    ("ΑΠΡ", 4),
    ("ΜΑΙ", 5),
    ("ΜΑΗ", 5),
    ("ΑΥΓ", 8),
    ("ΣΕΠ", 9),
    ("ΟΚΤ", 10),
    ("ΝΟΕ", 11),
    ("ΔΕΚ", 12),
)

# esake.gr sometimes types Latin capitals inside Greek words ("ΠAΟΚ").
_LATIN_LOOKALIKES = frozenset("ABEHIKMNOPTXYZ")
_WORD = re.compile(r"[^\W_]+")
# "Γ' ΦΑΣΗ", "A' ΦΑΣΗ" (Latin A) or "Γ' ΦΑΣΗ - UNICEF TROPHY", accents removed.
_PHASE = re.compile(r"^\s*(ΣΤ|\S)\s*['΄’`]?\s*(ΦΑΣΗ)(\s*-.*)?$")
_PHASE_NUMBERS = {"Α": 1, "Β": 2, "Γ": 3, "Δ": 4, "Ε": 5, "ΣΤ": 6, "Ζ": 7, "Η": 8}

# Greek Cup knockout rounds, matched against the start of the normalized
# round name ("ΠΡΟΗΜΙΤΕΛΙΚΟΙ ΑΓΩΝΕΣ" -> quarter-finals).
_KNOCKOUT_ROUNDS: tuple[tuple[str, str], ...] = (
    ("ΟΓΔΟΟΤΕΛ", "Round of 16"),
    ("ΠΡΟΗΜΙΤΕΛ", "Quarter-finals"),
    ("ΗΜΙΤΕΛ", "Semi-finals"),
    ("ΜΙΚΡΟΣ ΤΕΛΙΚ", "Third place"),
    ("ΤΕΛΙΚ", "Final"),
)
_LATIN_TO_GREEK = str.maketrans("ABEHIKMNOPTXYZ", "ΑΒΕΗΙΚΜΝΟΡΤΧΥΖ")

_GAME_SPLIT = re.compile(r'<div class="esake-program-game">')
_GAME_ID = re.compile(r"idgame=([0-9A-Fa-f]+)")
_TEAM_ID = re.compile(r"/dat/esaketeam/([0-9A-Fa-f]+)/")
_HEADING = re.compile(r"<h5>(.*?)</h5>", re.S)
_INFO = re.compile(
    r'esake-program-game-info[^"]*">\s*<img src="/skn/(\w+)\.svg"[^>]*>(.*?)</div>',
    re.S,
)
_ROUND = re.compile(r"(\d+)\s*η?\s*Αγωνιστική", re.I)
_PLAYOFF = re.compile(r"^(QF|SF|F)\s*(\d+)$", re.I)
_DATE = re.compile(r"(\d{1,2})\s+([^\s\d-]+)(?:\s*-\s*(\d{1,2}):(\d{2}))?")
_SCORE = re.compile(r"(\d+)\s*-\s*(\d+)")
_SEASON_YEARS = re.compile(r"(\d{4})\s*-\s*(\d{2,4})")
_SELECT = r'<select[^>]*id="{name}"[^>]*>(.*?)</select>'
_OPTION = re.compile(r'<option[^>]*value="([^"]*)"[^>]*>([^<]*)', re.S)


class GblApiError(Exception):
    """Raised when the schedule could not be fetched or understood."""


@dataclass(frozen=True, slots=True)
class Season:
    """One season of the league, as esake.gr lists it."""

    championship_id: str
    label: str
    start_year: int

    @property
    def name(self) -> str:
        """Return the season as "2026-2027"."""
        return f"{self.start_year}-{self.start_year + 1}"


@dataclass(frozen=True, slots=True)
class Team:
    """A team of the current season."""

    team_id: str
    name: str

    def display_name(self, language: NameLanguage = NameLanguage.ENGLISH) -> str:
        """Return the team name in the chosen language."""
        return team_display_name(self.team_id, self.name, language)


@dataclass(frozen=True, slots=True)
class LeagueIndex:
    """The seasons esake.gr knows about and the teams of the newest one."""

    seasons: list[Season]
    teams: list[Team]

    @property
    def current(self) -> Season | None:
        """Return the newest season."""
        return max(self.seasons, key=lambda s: s.start_year, default=None)

    @property
    def previous(self) -> Season | None:
        """Return the season before the newest one."""
        ordered = sorted(self.seasons, key=lambda s: s.start_year, reverse=True)
        return ordered[1] if len(ordered) > 1 else None

    def as_dict(self) -> dict[str, Any]:
        """Return a form that can be stored as JSON."""
        return {
            "seasons": [asdict(season) for season in self.seasons],
            "teams": [asdict(team) for team in self.teams],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LeagueIndex:
        """Rebuild the index from its stored form."""
        return cls(
            seasons=[Season(**season) for season in data.get("seasons", [])],
            teams=[Team(**team) for team in data.get("teams", [])],
        )


@dataclass(frozen=True, slots=True)
class GblGame:
    """A single game of the followed team."""

    game_id: str
    season: str
    competition: Competition
    round_label: str
    start: datetime | date
    venue: str
    tv: str
    home_id: str
    home_name: str
    away_id: str
    away_name: str
    home_score: int | None = None
    away_score: int | None = None
    # Games with no page on esake.gr (the Greek Cup) link somewhere else.
    link: str = ""
    # The Greek Cup is played in phases ("Γ' ΦΑΣΗ - FINAL 4"), each with its
    # own rounds, so its round names need the phase to make sense.
    phase: str = ""

    @property
    def all_day(self) -> bool:
        """Return True when only the date is known (tip-off still to be set)."""
        return not isinstance(self.start, datetime)

    @property
    def end(self) -> datetime | date:
        """Return the estimated end of the game."""
        if isinstance(self.start, datetime):
            return self.start + GAME_DURATION
        return self.start + timedelta(days=1)

    @property
    def played(self) -> bool:
        """Return True once a final score is known."""
        return self.home_score is not None and self.away_score is not None

    @property
    def uid(self) -> str:
        """Return an identifier that stays the same across refreshes."""
        return f"gbl-{self.game_id.lower()}"

    @property
    def url(self) -> str:
        """Return the link to the game's page."""
        if self.link:
            return self.link
        return f"{BASE_URL}{GAME_PATH}?idgame={self.game_id}&mode=3"

    @property
    def round_name(self) -> str:
        """Return the round in English, e.g. "Round 10" or "Semi-finals, game 2".

        Greek Cup rounds also name their phase: "Final (Phase 5)".
        """
        name = self._plain_round_name()
        phase = phase_name(self.phase)
        return f"{name} ({phase})" if phase else name

    def _plain_round_name(self) -> str:
        """Return the round in English, without the Cup phase."""
        match = _ROUND.search(self.round_label)
        if match:
            return f"Round {int(match.group(1))}"
        match = _PLAYOFF.match(self.round_label)
        if match:
            stage = PLAYOFF_ROUNDS[match.group(1).upper()]
            return f"{stage}, game {int(match.group(2))}"
        label = " ".join(normalize_words(self.round_label))
        for prefix, name in _KNOCKOUT_ROUNDS:
            if label.startswith(prefix):
                return name
        return self.round_label

    def home_display(self, language: NameLanguage) -> str:
        """Return the home team's name in the chosen language."""
        return team_display_name(self.home_id, self.home_name, language)

    def away_display(self, language: NameLanguage) -> str:
        """Return the away team's name in the chosen language."""
        return team_display_name(self.away_id, self.away_name, language)

    def summary(self, language: NameLanguage) -> str:
        """Return the event title, with the score once the game is played."""
        home = self.home_display(language)
        away = self.away_display(language)
        if self.played:
            return f"{home} {self.home_score}–{self.away_score} {away}"
        return f"{home} – {away}"

    def description(self) -> str:
        """Return the event description."""
        heading = f"{COMPETITION_NAMES[self.competition]} {self.season}"
        if self.competition is not Competition.SUPER_CUP:
            heading = f"{heading} · {self.round_name}"
        lines = [heading]
        if self.tv:
            lines.append(f"TV: {self.tv}")
        if self.all_day and not self.played:
            lines.append("Tip-off time to be confirmed.")
        lines.append(self.url)
        return "\n".join(lines)

    def as_dict(self) -> dict[str, Any]:
        """Return a form that can be stored as JSON."""
        data = asdict(self)
        data["competition"] = self.competition.value
        data["start"] = self.start.isoformat()
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GblGame:
        """Rebuild a game from its stored form."""
        raw_start = data["start"]
        start: datetime | date = (
            datetime.fromisoformat(raw_start)
            if "T" in raw_start
            else date.fromisoformat(raw_start)
        )
        return cls(
            **{
                **data,
                "competition": Competition(data["competition"]),
                "start": start,
            }
        )


def team_display_name(team_id: str, raw_name: str, language: NameLanguage) -> str:
    """Return a team name: the English name if known, else the esake.gr one."""
    if language is NameLanguage.ENGLISH and team_id.upper() in TEAM_NAMES_EN:
        return TEAM_NAMES_EN[team_id.upper()]
    return raw_name


def game_sort_key(game: GblGame) -> tuple[datetime, str]:
    """Sort games by start, with all-day games at the start of their day."""
    start = game.start
    if not isinstance(start, datetime):
        start = datetime(start.year, start.month, start.day, tzinfo=_TIME_ZONE)
    return start, game.game_id


def html_text(fragment: str) -> str:
    """Strip tags and squeeze whitespace from an HTML fragment."""
    text = re.sub(r"<br\s*/?>", " ", fragment)
    text = re.sub(r"<[^>]+>", "", text)
    return " ".join(unescape(text).replace("\xa0", " ").split())


def clean_team_name(raw: str) -> str:
    """Tidy a team name: whitespace, and stray Latin letters in Greek words.

    Only words whose Latin letters all look like Greek ones are fixed, so
    stylised names such as "ΦALCONS" are left alone.
    """
    words = []
    for word in html_text(raw).split():
        latin = {char for char in word if "A" <= char <= "Z"}
        greek = any("Ͱ" <= char <= "Ͽ" for char in word)
        fixable = greek and latin and latin <= _LATIN_LOOKALIKES
        words.append(word.translate(_LATIN_TO_GREEK) if fixable else word)
    return " ".join(words)


def _strip_accents(text: str) -> str:
    """Return upper-case text without accents ("Παναθηναϊκός" -> "ΠΑΝΑΘΗΝΑΙΚΟΣ")."""
    return "".join(
        char
        for char in unicodedata.normalize("NFD", text.upper())
        if not unicodedata.combining(char)
    )


def normalize_words(text: str) -> list[str]:
    """Split a name into comparable words.

    Words are upper-case and accent-free, dots are dropped so "Π.Α.Ο.Κ" reads
    "ΠΑΟΚ", and Latin words that only use letters that look Greek ("KAE") are
    written in Greek.
    """
    words = []
    for word in _WORD.findall(_strip_accents(html_text(text)).replace(".", "")):
        latin = {char for char in word if "A" <= char <= "Z"}
        lookalike = latin and latin <= _LATIN_LOOKALIKES
        words.append(word.translate(_LATIN_TO_GREEK) if lookalike else word)
    return words


def phase_name(raw: str) -> str:
    """Return a Cup phase in English: "Γ' ΦΑΣΗ - FINAL 4" -> "Phase 3 – FINAL 4"."""
    text = html_text(raw)
    found = _PHASE.match(_strip_accents(text))
    if not found:
        return text
    number = _PHASE_NUMBERS.get(found.group(1).translate(_LATIN_TO_GREEK))
    if number is None:
        return text
    extra = (found.group(3) or "").strip(" -–")
    return f"Phase {number} – {extra}" if extra else f"Phase {number}"


def _month(name: str) -> int | None:
    """Return the month number for a Greek month abbreviation."""
    plain = _strip_accents(name)
    for prefix, number in _MONTHS:
        if plain.startswith(prefix):
            return number
    return None


def parse_start(raw: str, season_start_year: int) -> datetime | date | None:
    """Parse "Σαβ 12 Δεκ - 16:00" (or just "Κυρ 10 Ιαν") into a UTC start.

    The year is not shown, so it comes from the season: July to December
    belong to the season's first year, January to June to the second.
    """
    match = _DATE.search(raw)
    if not match:
        return None
    month = _month(match.group(2))
    if month is None:
        return None
    year = season_start_year if month >= 7 else season_start_year + 1
    try:
        day = date(year, month, int(match.group(1)))
    except ValueError:
        return None
    if match.group(3) is None:
        return day
    try:
        local = datetime(
            day.year,
            day.month,
            day.day,
            int(match.group(3)),
            int(match.group(4)),
            tzinfo=_TIME_ZONE,
        )
    except ValueError:
        return day
    return local.astimezone(UTC)


def _parse_side(fragment: str) -> tuple[str, str] | None:
    """Return (team id, name) from one side of a game's score block."""
    team = _TEAM_ID.search(fragment)
    name = re.search(r"<span>(.*?)</span>", fragment, re.S)
    if not team or not name:
        return None
    return team.group(1).upper(), clean_team_name(name.group(1))


def _parse_block(block: str, season: Season) -> GblGame | None:
    """Parse one game block from a schedule page."""
    game_id = _GAME_ID.search(block)
    heading = _HEADING.search(block)
    info = {icon: html_text(value) for icon, value in _INFO.findall(block)}
    score_at = block.find("esake-program-game-final-score")
    if not game_id or not heading or "clock" not in info or score_at < 0:
        return None
    scores = block[score_at:]
    home = re.search(r'text-right">(.*?)</div>', scores, re.S)
    middle = re.search(r'text-center">\s*<span>(.*?)</span>', scores, re.S)
    away = re.search(r'text-left">(.*?)</div>', scores, re.S)
    home_side = _parse_side(home.group(1)) if home else None
    away_side = _parse_side(away.group(1)) if away else None
    start = parse_start(info["clock"], season.start_year)
    if home_side is None or away_side is None or start is None:
        return None

    home_score = away_score = None
    score = _SCORE.search(html_text(middle.group(1))) if middle else None
    if score:
        home_score, away_score = int(score.group(1)), int(score.group(2))

    round_label = html_text(heading.group(1))
    competition = (
        Competition.LEAGUE if _ROUND.search(round_label) else Competition.PLAYOFFS
    )
    return GblGame(
        game_id=game_id.group(1).upper(),
        season=season.name,
        competition=competition,
        round_label=round_label,
        start=start,
        venue=info.get("pointer", ""),
        tv=info.get("tv", ""),
        home_id=home_side[0],
        home_name=home_side[1],
        away_id=away_side[0],
        away_name=away_side[1],
        home_score=home_score,
        away_score=away_score,
    )


def _mark_super_cup(games: list[GblGame]) -> list[GblGame]:
    """Tell Super Cup games apart from the regular season.

    esake.gr files the Super Cup under the first round of the regular season.
    A team plays each regular-season round once, so when a round appears more
    than once, the earlier games are the Super Cup and the last one is the
    league game.
    """
    by_round: dict[str, list[GblGame]] = {}
    for game in games:
        if game.competition is Competition.LEAGUE:
            by_round.setdefault(game.round_name, []).append(game)
    super_cup: set[str] = set()
    for round_games in by_round.values():
        round_games.sort(key=game_sort_key)
        super_cup.update(game.game_id for game in round_games[:-1])
    return [
        _replace_competition(game, Competition.SUPER_CUP)
        if game.game_id in super_cup
        else game
        for game in games
    ]


def _replace_competition(game: GblGame, competition: Competition) -> GblGame:
    """Return a copy of a game with another competition."""
    data = game.as_dict()
    data["competition"] = competition.value
    return GblGame.from_dict(data)


def parse_team_schedule(html: str, season: Season) -> list[GblGame]:
    """Parse a team's schedule page into a sorted list of games."""
    games: dict[str, GblGame] = {}
    for block in _GAME_SPLIT.split(html)[1:]:
        game = _parse_block(block, season)
        if game is None:
            _LOGGER.debug("Skipping a game block that could not be parsed")
            continue
        games.setdefault(game.game_id, game)
    result = _mark_super_cup(list(games.values()))
    result.sort(key=game_sort_key)
    return result


def _select_options(html: str, name: str) -> list[tuple[str, str]]:
    """Return the (value, label) pairs of a <select>, without the empty one."""
    select = re.search(_SELECT.format(name=name), html, re.S)
    if not select:
        return []
    return [
        (value.strip(), html_text(label))
        for value, label in _OPTION.findall(select.group(1))
        if value.strip()
    ]


def parse_index(html: str) -> LeagueIndex:
    """Parse the results page into the list of seasons and current teams."""
    seasons: list[Season] = []
    for value, label in _select_options(html, "idchampionship"):
        years = _SEASON_YEARS.search(label)
        if years:
            seasons.append(Season(value, label, int(years.group(1))))
    teams = [
        Team(value.upper(), clean_team_name(label))
        for value, label in _select_options(html, "idteam")
    ]
    if not seasons or not teams:
        raise GblApiError("esake.gr did not list any seasons or teams")
    return LeagueIndex(seasons=seasons, teams=teams)


class GblClient:
    """Read the Stoiximan GBL schedule from esake.gr."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        """Initialize the client with Home Assistant's shared session."""
        self._session = session

    async def _get(self, path: str, params: dict[str, str]) -> str:
        """Fetch a page from esake.gr."""
        url = f"{BASE_URL}{path}"
        try:
            async with asyncio.timeout(API_TIMEOUT):
                response = await self._session.get(url, params=params)
                response.raise_for_status()
                return await response.text(encoding="utf-8", errors="replace")
        except TimeoutError as err:
            raise GblApiError(f"Timed out fetching {url}") from err
        except (aiohttp.ClientError, socket.gaierror) as err:
            raise GblApiError(f"Error fetching {url}: {err}") from err

    async def async_get_index(self) -> LeagueIndex:
        """Return the seasons and the teams of the current season."""
        return parse_index(await self._get(RESULTS_PATH, {}))

    async def async_get_team_schedule(
        self, team_id: str, season: Season
    ) -> list[GblGame]:
        """Return every game of a team in one season."""
        html = await self._get(
            TEAM_PATH,
            {
                "idteam": team_id,
                "mode": "3",
                "idchampionship": season.championship_id,
                "idseason": "",
                "series": "",
            },
        )
        if "esake-program-game" not in html and "idchampionship" not in html:
            raise GblApiError("esake.gr returned a page without a schedule")
        return parse_team_schedule(html, season)
