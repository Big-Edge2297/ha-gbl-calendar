"""Tests for the esake.gr parsers and client."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, date, datetime

import aiohttp
import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.gbl_calendar.api import (
    GblApiError,
    GblClient,
    GblGame,
    LeagueIndex,
    Season,
    clean_team_name,
    parse_index,
    parse_start,
    parse_team_schedule,
)
from custom_components.gbl_calendar.const import Competition, NameLanguage
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .conftest import CURRENT, INDEX_URL, OLYMPIACOS, fixture, team_url

SEASON = Season(CURRENT, "Stoiximan GBL 2026-2027", 2026)
LAST_SEASON = Season("44B80BEB", "Stoiximan GBL 2025-2026", 2025)


def _games(name: str, season: Season) -> list[GblGame]:
    return parse_team_schedule(fixture(name), season)


def test_parse_index() -> None:
    """Seasons and teams come from the filters on the results page."""
    index = parse_index(fixture("results_index.html"))
    assert index.current == SEASON
    assert index.previous == LAST_SEASON
    assert len(index.teams) == 14
    olympiacos = next(team for team in index.teams if team.team_id == OLYMPIACOS)
    assert olympiacos.name == "ΟΛΥΜΠΙΑΚΟΣ"
    assert olympiacos.display_name() == "Olympiacos"
    assert olympiacos.display_name(NameLanguage.GREEK) == "ΟΛΥΜΠΙΑΚΟΣ"
    assert LeagueIndex.from_dict(index.as_dict()) == index


def test_parse_index_without_filters() -> None:
    """A page without the filters is an error, not an empty league."""
    with pytest.raises(GblApiError):
        parse_index("<html></html>")


def test_index_without_seasons() -> None:
    """An empty index has no current or previous season."""
    index = LeagueIndex(seasons=[], teams=[])
    assert index.current is None
    assert index.previous is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # Greek summer time (UTC+3) and winter time (UTC+2).
        ("Σαβ 3 Οκτ - 15:00", datetime(2026, 10, 3, 12, 0, tzinfo=UTC)),
        ("Κυρ 13 Δεκ - 13:00", datetime(2026, 12, 13, 11, 0, tzinfo=UTC)),
        # January to June belong to the season's second year.
        ("Κυρ 3 Ιαν - 21:00", datetime(2027, 1, 3, 19, 0, tzinfo=UTC)),
        ("Σαβ 13 Ιουν - 18:00", datetime(2027, 6, 13, 15, 0, tzinfo=UTC)),
        ("Τετ 13 Μαϊ - 17:00", datetime(2027, 5, 13, 14, 0, tzinfo=UTC)),
        ("Κυρ 7 Μαρτ", date(2027, 3, 7)),
        ("Κυρ 26 Ιουλ - 20:00", datetime(2026, 7, 26, 17, 0, tzinfo=UTC)),
        ("Κυρ 10 Ιαν", date(2027, 1, 10)),
        ("Κυρ 10 Ιαν - 25:00", date(2027, 1, 10)),
        ("Κυρ 31 Φεβ", None),
        ("Κυρ 10 Xyz", None),
        ("TBD", None),
    ],
)
def test_parse_start(raw: str, expected: datetime | date | None) -> None:
    """Dates get their year from the season and times are Greek local time."""
    assert parse_start(raw, 2026) == expected


def test_clean_team_name() -> None:
    """Stray Latin capitals in Greek names are fixed, Latin names are kept."""
    assert clean_team_name("ΠAΝAΘΗΝAΪΚΟΣ<br/>AKTOR") == "ΠΑΝΑΘΗΝΑΪΚΟΣ AKTOR"
    assert clean_team_name("VIKOS<br/>ΦALCONS") == "VIKOS ΦALCONS"
    assert clean_team_name("ΔΟΞA ΛΕΥΚAΔAΣ ELABET") == "ΔΟΞΑ ΛΕΥΚΑΔΑΣ ELABET"
    assert clean_team_name("ΜΥΚΟΝΟΣ Betsson BC") == "ΜΥΚΟΝΟΣ Betsson BC"


def test_parse_current_season() -> None:
    """Parse 26 league games and the two Super Cup games."""
    games = _games("team_olympiacos_2026_2027.html", SEASON)
    assert Counter(game.competition for game in games) == {
        Competition.LEAGUE: 26,
        Competition.SUPER_CUP: 2,
    }
    assert [game.start for game in games] == sorted(
        (game.start for game in games),
        key=lambda value: value.isoformat(),
    )

    semi_final = games[0]
    assert semi_final.competition is Competition.SUPER_CUP
    assert semi_final.start == datetime(2026, 9, 26, 13, 45, tzinfo=UTC)
    assert semi_final.summary(NameLanguage.ENGLISH) == "Olympiacos 93–80 AEK"
    assert semi_final.description().startswith("Super Cup 2026-2027\n")

    derby = next(game for game in games if game.game_id == "92DA3A6C")
    assert derby.competition is Competition.LEAGUE
    assert derby.round_name == "Round 10"
    assert not derby.played
    assert derby.summary(NameLanguage.ENGLISH) == "Olympiacos – PAOK"
    assert derby.summary(NameLanguage.GREEK) == "ΟΛΥΜΠΙΑΚΟΣ – ΠΑΟΚ"
    assert derby.venue == "SUNEL ARENA"
    assert derby.tv == "SPORT FM TV"
    assert derby.uid == "gbl-92da3a6c"
    assert derby.end == datetime(2026, 12, 13, 13, 0, tzinfo=UTC)
    assert derby.description() == (
        "Stoiximan GBL 2026-2027 · Round 10\n"
        "TV: SPORT FM TV\n"
        "https://www.esake.gr/el/action/EsakegameView?idgame=92DA3A6C&mode=3"
    )

    no_time = next(game for game in games if game.round_name == "Round 26")
    assert no_time.all_day
    assert no_time.start == date(2027, 4, 18)
    assert no_time.end == date(2027, 4, 19)
    assert "Tip-off time to be confirmed." in no_time.description()
    assert "TV:" not in no_time.description()


def test_parse_last_season_with_playoffs() -> None:
    """Last season: league games and the playoffs up to Finals game 5."""
    games = _games("team_olympiacos_2025_2026.html", LAST_SEASON)
    counts = Counter(game.competition for game in games)
    assert counts[Competition.PLAYOFFS] == 9
    assert Competition.SUPER_CUP not in counts

    final = games[-1]
    assert final.round_label == "F5"
    assert final.round_name == "Finals, game 5"
    assert final.summary(NameLanguage.ENGLISH) == "Olympiacos 89–85 Panathinaikos"
    assert final.description().startswith(
        "Stoiximan GBL Playoffs 2025-2026 · Finals, game 5\n"
    )
    away_win = next(game for game in games if game.round_label == "QF2")
    assert away_win.summary(NameLanguage.ENGLISH) == "Kolossos Rodou 58–97 Olympiacos"


def test_round_name_falls_back_to_label() -> None:
    """Unknown round labels are shown as esake.gr writes them."""
    game = _games("team_olympiacos_2025_2026.html", LAST_SEASON)[-1]
    data = game.as_dict() | {"round_label": "Play-in"}
    assert GblGame.from_dict(data).round_name == "Play-in"


def test_game_round_trips_through_storage() -> None:
    """Games survive being cached as JSON, timed and all-day alike."""
    for game in _games("team_olympiacos_2026_2027.html", SEASON):
        assert GblGame.from_dict(game.as_dict()) == game


def test_broken_blocks_are_skipped() -> None:
    """A game block missing its teams or date does not break the page."""
    page = fixture("team_olympiacos_2026_2027.html")
    broken = page.replace("Κυρ 13 Δεκ - 13:00", "αναβολή", 1)
    games = parse_team_schedule(broken, SEASON)
    assert len(games) == 27
    assert all(game.game_id != "92DA3A6C" for game in games)
    assert parse_team_schedule('<div class="esake-program-game">x', SEASON) == []
    no_teams = (
        '<div class="esake-program-game"><h5>01η Αγωνιστική</h5>'
        '<div class="esake-program-game-info one-col"><img src="/skn/clock.svg">'
        "Σαβ 3 Οκτ - 15:00</div>"
        '<a href="?idgame=ABC">x</a>'
        '<div class="esake-program-game-final-score"></div>'
    )
    assert parse_team_schedule(no_teams, SEASON) == []


async def test_client(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """The client reads the index and a team's season."""
    aioclient_mock.get(INDEX_URL, text=fixture("results_index.html"))
    aioclient_mock.get(
        team_url(CURRENT), text=fixture("team_olympiacos_2026_2027.html")
    )
    client = GblClient(async_get_clientsession(hass))

    index = await client.async_get_index()
    assert index.current == SEASON
    games = await client.async_get_team_schedule(OLYMPIACOS, SEASON)
    assert len(games) == 28
    _, url, _, _ = aioclient_mock.mock_calls[-1]
    assert url.query["idteam"] == OLYMPIACOS
    assert url.query["mode"] == "3"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"exc": aiohttp.ClientError()},
        {"exc": TimeoutError()},
        {"status": 500},
        {"text": "<html>Maintenance</html>"},
    ],
)
async def test_client_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, kwargs
) -> None:
    """Network errors, server errors and odd pages become GblApiError."""
    aioclient_mock.get(INDEX_URL, **kwargs)
    aioclient_mock.get(team_url(CURRENT), **kwargs)
    client = GblClient(async_get_clientsession(hass))
    with pytest.raises(GblApiError):
        await client.async_get_index()
    with pytest.raises(GblApiError):
        await client.async_get_team_schedule(OLYMPIACOS, SEASON)
