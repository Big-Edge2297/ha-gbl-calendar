"""Tests for the Greek Cup source (apps.basket.gr)."""

from __future__ import annotations

from datetime import UTC, date, datetime
import json
import re
from typing import Any

import aiohttp
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.gbl_calendar.api import (
    PARSER_VERSION,
    GblApiError,
    GblGame,
    Season,
    Team,
    parse_index,
    phase_name,
)
from custom_components.gbl_calendar.const import (
    CONF_COMPETITIONS,
    CONF_NAME_LANGUAGE,
    STORAGE_VERSION,
    Competition,
    NameLanguage,
)
from custom_components.gbl_calendar.cup import (
    CupClient,
    CupMatch,
    TeamMatcher,
    cup_games_for_team,
    cup_page_url,
    cup_season_id,
    parse_groups,
    parse_matches,
    parse_matchweeks,
    parse_stages,
    pick_phase,
)
from homeassistant.components.calendar import DOMAIN as CALENDAR_DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .conftest import (
    CUP_FIXTURES,
    INDEX_URL,
    OLYMPIACOS,
    cup_season_url,
    fixture,
    mock_cup,
)

LAST_SEASON = Season("44B80BEB", "Stoiximan GBL 2025-2026", 2025)
SEASON = Season("184645B9", "Stoiximan GBL 2026-2027", 2026)
ENTITY_ID = "calendar.olympiacos_gbl"

# Every GBL club as the Cup wrote it in 2025-2026, with its esake.gr team id.
GBL_NAMES = {
    "ΚΑΕ ΠΑΝΑΘΗΝΑΪΚΟΣ AKTOR": "00000001",
    "ΟΛΥΜΠΙΑΚΟΣ ΚΑΕ": "00000002",
    "ΑΡΗΣ Κ.Α.Ε-2003": "00000005",
    "ΚΟΛΟΣΣΟΣ H HOTELS Κ.Α.Ε": "0000000A",
    "Π.Α.Ο.Κ 2004 ΚΑΕ": "0000000C",
    "ΠΕΡΙΣΤΕΡΙ ΚΑΕ": "0000000D",
    "ΜΑΡΟΥΣΙ ΚΑΕ 1896": "0000000F",
    "ΑΕΚ ΝΕΑ ΚΑΕ 2014": "00000010",
    "ΗΡΑΚΛΗΣ ΚΑΕ": "00000011",
    "ΒΙΚΟΣ ΦΑΛΚΟΝΣ": "0041ADCB",
    "ΠΡΟΜΗΘΕΑΣ ΠΑΤΡΩΝ ΚΑΕ": "2A25C696",
    "ΔΟΞΑ ΛΕΥΚΑΔΑΣ ΚΑΕ": "3CA10C07",
    "ΑΣ ΚΑΡΔΙΤΣΑΣ ΚΑΕ": "B742845D",
    "MYKONOS KAE": "BB4B460F",
}

# Amateur clubs whose names look like GBL ones.
LOOKALIKES = [
    "ΑΣ ΟΛΥΜΠΙΑΚΟΣ ΒΟΛΟΥ",
    "ΕΑ ΠΡΟΜΗΘΕΑΣ 2014",
    "ΓΣ ΣΟΦΑΔΩΝ ΒΙΚΟΣ COLA",
    "ΑΟ ΑΡΗΣ ΠΕΤΡΟΥΠΟΛΗΣ",
    "ΑΚΑΔΗΜΙΑ ΚΑΛ. ΚΑΡΔΙΤΣΑΣ",
    "ΑΣ ΑΝΑΓΕΝΝΗΣΗ ΚΑΡΔΙΤΣΑΣ",
    "ΠΑΝΙΩΝΙΟΣ COSMORAMA TRAVEL",
]


def _cup(name: str) -> str:
    return (CUP_FIXTURES / name).read_text(encoding="utf-8")


def _teams() -> list[Team]:
    return parse_index(fixture("results_index.html")).teams


def _all_matches(season_id: int) -> list[CupMatch]:
    """Parse a saved season the way the client walks it."""
    matches = []
    for stage, stage_name in parse_stages(_cup(f"season_{season_id}.html")):
        stage_page = _cup(f"season_{season_id}_stage_{stage}.html")
        for group, group_name in parse_groups(stage_page):
            phase = pick_phase(stage_name, group_name)
            for round_id, label in parse_matchweeks(_cup(f"group_{group}.json")):
                matches += parse_matches(
                    _cup(f"matchweek_{round_id}.json"),
                    stage_id=stage,
                    group_id=group,
                    matchweek_id=round_id,
                    round_label=label,
                    phase=phase,
                )
    return matches


def _card(day: str, time: str, home: str, away: str, scores=("", "")) -> str:
    """Build one match card the way the app writes it."""
    rows = "".join(
        f'<div class="match-card-score-row"><div class="match-card-score-first-column">'
        f'<span>{team}</span></div><div class="match-card-score-second-column">'
        f"<span>{score}</span></div></div>"
        for team, score in ((home, scores[0]), (away, scores[1]))
    )
    return (
        '<div class="match-card"><div class="match-card-info-column">'
        f'<div class="match-card-info-row">{day}</div>'
        f'<div class="match-card-info-row">{time}</div>'
        '<div class="match-card-info-row">ΣΕΦ</div></div>'
        f'<div class="match-card-score-column">{rows}</div></div>'
    )


def _page(*cards: str) -> str:
    return json.dumps({"success": True, "html": "".join(cards)})


def test_season_ids_and_links() -> None:
    """Season ids count up by one a year; links point at the stage page."""
    assert cup_season_id(SEASON) == 12
    assert cup_season_id(LAST_SEASON) == 11
    assert cup_page_url(LAST_SEASON, "268") == (
        "https://apps.basket.gr/iframe/seasons/11/standings"
        "?competition_id=8&competition_season_stage_id=268"
    )


def test_parse_structure() -> None:
    """Both layouts: phases as stages (2025-26) and as groups (2026-27)."""
    assert parse_stages(_cup("season_11.html")) == [
        ("264", "Α' ΦΑΣΗ"),
        ("265", "Β' ΦΑΣΗ"),
        ("266", "Γ' ΦΑΣΗ - UNICEF TROPHY"),
        ("267", "Δ' ΦΑΣΗ"),
        ("268", "Ε' ΦΑΣΗ"),
    ]
    assert parse_stages(_cup("season_12.html")) == [("742", "ΚΥΠΕΛΛΟ ΕΛΛΑΔΑΣ ΑΝΔΡΩΝ")]
    assert parse_groups(_cup("season_12_stage_742.html")) == [
        ("1028", "A' ΦΑΣΗ"),
        ("1037", "Β' ΦΑΣΗ"),
        ("1038", "Γ' ΦΑΣΗ - FINAL 4"),
    ]
    # A stage with one group has no group tabs, so the group has no name.
    assert parse_groups(_cup("season_11_stage_268.html")) == [("428", "")]
    assert parse_groups(_cup("season_11_stage_264.html")) == [
        ("424", "ΣΩΜΑΤΕΙΑ NATIONAL LEAGUE 1"),
        ("425", "ΣΩΜΑΤΕΙΑ NATIONAL LEAGUE 2"),
    ]
    assert parse_matchweeks(_cup("group_428.json")) == [
        ("2522", "ΠΡΟΗΜΙΤΕΛΙΚΟΙ ΑΓΩΝΕΣ"),
        ("2523", "ΗΜΙΤΕΛΙΚΟΙ ΑΓΩΝΕΣ"),
        ("2524", "ΤΕΛΙΚΟΣ ΑΓΩΝΑΣ"),
    ]
    assert parse_stages("<html></html>") == []
    assert len(_all_matches(11)) == 59
    assert len(_all_matches(12)) == 48


def test_parse_final() -> None:
    """The 2026 final: date and Greek time, venue, teams in order, scores."""
    (final,) = parse_matches(
        _cup("matchweek_2524.json"),
        stage_id="268",
        group_id="428",
        matchweek_id="2524",
        round_label="Final",
    )
    assert final.start == datetime(2026, 2, 21, 18, 0, tzinfo=UTC)
    assert final.venue == "Κ.Γ. ΝΕΑΣ ΑΛΙΚΑΡΝΑΣΣΟΥ ΔΥΟ ΑΟΡΑΚΙΑ"
    assert (final.home_name, final.home_score) == ("ΟΛΥΜΠΙΑΚΟΣ ΚΑΕ", 68)
    assert (final.away_name, final.away_score) == ("ΚΑΕ ΠΑΝΑΘΗΝΑΪΚΟΣ AKTOR", 79)


@pytest.mark.parametrize(
    ("day", "time", "start"),
    [
        ("05/01/2027", "17:00", datetime(2027, 1, 5, 15, 0, tzinfo=UTC)),
        ("05/01/2027", "", date(2027, 1, 5)),
        ("05/01/2027", "00:00", date(2027, 1, 5)),
        ("05/01/2027", "25:00", date(2027, 1, 5)),
    ],
)
def test_parse_unplayed_game(day: str, time: str, start: datetime | date) -> None:
    """Upcoming games have empty scores; no time (or midnight) means all-day."""
    (game,) = parse_matches(
        _page(_card(day, time, "ΟΛΥΜΠΙΑΚΟΣ ΚΑΕ", "ΠΕΡΙΣΤΕΡΙ ΚΑΕ")),
        stage_id="1",
        group_id="2",
        matchweek_id="3",
        round_label="x",
    )
    assert game.start == start
    assert game.home_score is None
    assert game.away_score is None


def test_parse_skips_broken_cards() -> None:
    """Cards without a valid date, teams or two sides are skipped."""
    cards = [
        _card("31/02/2027", "17:00", "ΟΛΥΜΠΙΑΚΟΣ ΚΑΕ", "ΠΕΡΙΣΤΕΡΙ ΚΑΕ"),
        _card("TBD", "17:00", "ΟΛΥΜΠΙΑΚΟΣ ΚΑΕ", "ΠΕΡΙΣΤΕΡΙ ΚΑΕ"),
        _card("05/01/2027", "17:00", "", "ΠΕΡΙΣΤΕΡΙ ΚΑΕ"),
        '<div class="match-card"><div class="match-card-info-row">05/01/2027</div></div>',
    ]
    assert (
        parse_matches(
            _page(*cards), stage_id="1", group_id="2", matchweek_id="3", round_label="x"
        )
        == []
    )


@pytest.mark.parametrize("text", ["not json", "[1, 2]", json.dumps({"success": False})])
def test_parse_bad_json(text: str) -> None:
    """Answers that are not the app's JSON are errors."""
    with pytest.raises(GblApiError):
        parse_matchweeks(text)


def test_team_matching() -> None:
    """Every GBL club is found, and lookalike amateur clubs are not."""
    matcher = TeamMatcher(_teams())
    for name, team_id in GBL_NAMES.items():
        assert matcher.match(name) == team_id, name
    for name in LOOKALIKES:
        assert matcher.match(name) is None, name


def test_team_matching_for_unknown_teams() -> None:
    """A newly promoted team is matched by its first word plus "ΚΑΕ"."""
    matcher = TeamMatcher([Team("ABCDEF12", "ΑΠΟΛΛΩΝ ΠΑΤΡΑΣ"), Team("FFFFFFFF", "")])
    assert matcher.match("ΚΑΕ ΑΠΟΛΛΩΝ ΠΑΤΡΩΝ") == "ABCDEF12"
    assert matcher.match("ΑΣ ΑΠΟΛΛΩΝ ΠΑΤΡΩΝ") is None
    assert matcher.esake_name("ABCDEF12") == "ΑΠΟΛΛΩΝ ΠΑΤΡΑΣ"
    assert matcher.esake_name("00000002") is None


def test_olympiacos_cup_games() -> None:
    """Olympiacos's 2025-26 Cup: the Final 8 in Heraklion."""
    games = cup_games_for_team(
        _all_matches(11), OLYMPIACOS, TeamMatcher(_teams()), LAST_SEASON
    )
    assert [game.summary(NameLanguage.ENGLISH) for game in games] == [
        "Olympiacos 81–67 AEK",
        "Maroussi 67–91 Olympiacos",
        "Olympiacos 68–79 Panathinaikos",
    ]
    assert [game.round_name for game in games] == [
        "Quarter-finals (Phase 5)",
        "Semi-finals (Phase 5)",
        "Final (Phase 5)",
    ]
    final = games[-1]
    assert final.competition is Competition.CUP
    assert final.summary(NameLanguage.GREEK) == "ΟΛΥΜΠΙΑΚΟΣ 68–79 ΠΑΝΑΘΗΝΑΪΚΟΣ AKTOR"
    assert final.uid.startswith("gbl-c")
    assert final.description() == (
        "Greek Cup 2025-2026 · Final (Phase 5)\n"
        "https://apps.basket.gr/iframe/seasons/11/standings"
        "?competition_id=8&competition_season_stage_id=268"
    )
    assert GblGame.from_dict(final.as_dict()) == final
    assert (
        cup_games_for_team(_all_matches(12), OLYMPIACOS, TeamMatcher(_teams()), SEASON)
        == []
    )


def test_lower_phase_rounds_name_their_phase() -> None:
    """Doxa Lefkadas came up through the early phases: each round says which."""
    games = cup_games_for_team(
        _all_matches(11), "3CA10C07", TeamMatcher(_teams()), LAST_SEASON
    )
    assert [game.round_name for game in games] == [
        "Round 1 (Phase 2)",
        "Round 2 (Phase 2)",
        "Round 3 (Phase 2)",
        "Semi-finals (Phase 3 – UNICEF TROPHY)",
        "Final (Phase 3 – UNICEF TROPHY)",
        "Round 1 (Phase 4)",
    ]
    assert games[-1].summary(NameLanguage.ENGLISH) == "Doxa Lefkadas 70–76 Maroussi"


def test_phase_names() -> None:
    """Phases come from the group or the stage, whichever is a phase."""
    assert pick_phase("ΚΥΠΕΛΛΟ ΕΛΛΑΔΑΣ ΑΝΔΡΩΝ", "A' ΦΑΣΗ") == "A' ΦΑΣΗ"
    assert pick_phase("Α' ΦΑΣΗ", "ΣΩΜΑΤΕΙΑ NATIONAL LEAGUE 1") == "Α' ΦΑΣΗ"
    assert pick_phase("ΚΥΠΕΛΛΟ ΕΛΛΑΔΑΣ ΑΝΔΡΩΝ", "") == ""
    assert phase_name("ΣΤ' ΦΑΣΗ") == "Phase 6"
    assert phase_name("Ω' ΦΑΣΗ") == "Ω' ΦΑΣΗ"
    assert phase_name("ΤΕΛΙΚΗ ΦΑΣΗ") == "ΤΕΛΙΚΗ ΦΑΣΗ"


def test_game_id_survives_a_time_change() -> None:
    """Moving a game keeps its id, so the calendar event is updated in place."""
    matcher = TeamMatcher(_teams())
    first = parse_matches(
        _page(_card("05/01/2027", "17:00", "ΟΛΥΜΠΙΑΚΟΣ ΚΑΕ", "ΠΕΡΙΣΤΕΡΙ ΚΑΕ")),
        stage_id="1",
        group_id="2",
        matchweek_id="3",
        round_label="1η αγωνιστική",
    )
    moved = parse_matches(
        _page(_card("06/01/2027", "19:30", "ΟΛΥΜΠΙΑΚΟΣ ΚΑΕ", "ΠΕΡΙΣΤΕΡΙ ΚΑΕ")),
        stage_id="1",
        group_id="2",
        matchweek_id="3",
        round_label="1η αγωνιστική",
    )
    (before,) = cup_games_for_team(first, OLYMPIACOS, matcher, SEASON)
    (after,) = cup_games_for_team(moved, OLYMPIACOS, matcher, SEASON)
    assert before.game_id == after.game_id
    assert before.start != after.start
    assert before.round_name == "Round 1"


def test_lower_division_opponent() -> None:
    """Clubs outside the GBL keep their Cup name, without the "ΚΑΕ" word."""
    matches = parse_matches(
        _page(_card("05/01/2027", "17:00", "ΓΣ ΛΑΥΡΙΟΥ ΚΑΕ", "ΔΟΞΑ ΛΕΥΚΑΔΑΣ ΚΑΕ")),
        stage_id="1",
        group_id="2",
        matchweek_id="3",
        round_label="x",
    )
    (game,) = cup_games_for_team(matches, "3CA10C07", TeamMatcher(_teams()), SEASON)
    assert game.home_id == ""
    assert game.summary(NameLanguage.ENGLISH) == "ΓΣ ΛΑΥΡΙΟΥ – Doxa Lefkadas"


@pytest.mark.parametrize(
    ("label", "name"),
    [
        ("ΟΓΔΟΟΤΕΛΙΚΟΙ ΑΓΩΝΕΣ", "Round of 16"),
        ("HMITEΛΙΚΟΙ ΑΓΩΝΕΣ", "Semi-finals"),  # with Latin letters, as on the site
        ("ΜΙΚΡΟΣ ΤΕΛΙΚΟΣ", "Third place"),
        ("2η αγωνιστική", "Round 2"),
        ("ΜΠΑΡΑΖ", "ΜΠΑΡΑΖ"),
    ],
)
def test_cup_round_names(label: str, name: str) -> None:
    """Cup rounds get English names, unknown ones stay as written."""
    (game,) = cup_games_for_team(
        parse_matches(
            _page(_card("05/01/2027", "17:00", "ΟΛΥΜΠΙΑΚΟΣ ΚΑΕ", "ΠΕΡΙΣΤΕΡΙ ΚΑΕ")),
            stage_id="1",
            group_id="2",
            matchweek_id="3",
            round_label=label,
        ),
        OLYMPIACOS,
        TeamMatcher(_teams()),
        SEASON,
    )
    assert game.round_name == name


async def test_client_reads_a_season(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The client walks stages, groups and rounds: 1 + 5 + 6 + 14 requests."""
    mock_cup(aioclient_mock)
    client = CupClient(async_get_clientsession(hass))
    matches = await client.async_get_matches(LAST_SEASON)
    assert len(matches) == 59
    assert aioclient_mock.call_count == 26


async def test_client_season_not_listed(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A season the app does not have yet has no Cup games, and no error."""
    aioclient_mock.get(cup_season_url(13), status=404)
    client = CupClient(async_get_clientsession(hass))
    assert await client.async_get_matches(Season("X", "2027-2028", 2027)) == []


@pytest.mark.parametrize(
    "setup",
    [
        {"season": {"text": "<html>no stages</html>"}},
        {"season": {"status": 500}},
        {"season": {"exc": aiohttp.ClientError()}},
        {"season": {"exc": TimeoutError()}},
        {"stage": {"status": 404}},
        {"group": {"text": "not json"}},
    ],
)
async def test_client_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, setup: dict[str, Any]
) -> None:
    """Missing pages, server and network errors become GblApiError."""
    stage_url = re.compile(r"competition_season_stage_id=742$")
    group_url = re.compile(r"/iframe/groups/1028/standings$")
    aioclient_mock.get(
        cup_season_url(12), **setup.get("season", {"text": _cup("season_12.html")})
    )
    aioclient_mock.get(
        stage_url, **setup.get("stage", {"text": _cup("season_12_stage_742.html")})
    )
    aioclient_mock.get(
        group_url, **setup.get("group", {"text": _cup("group_1028.json")})
    )
    client = CupClient(async_get_clientsession(hass))
    with pytest.raises(GblApiError):
        await client.async_get_matches(SEASON)


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _cup_calls(aioclient_mock: AiohttpClientMocker) -> int:
    return sum(
        1 for _, url, _, _ in aioclient_mock.mock_calls if url.host == "apps.basket.gr"
    )


async def test_cup_games_in_calendar(
    hass: HomeAssistant, mock_esake: AiohttpClientMocker, config_entry: MockConfigEntry
) -> None:
    """Cup games appear in the calendar next to league games."""
    await _setup(hass, config_entry)
    response = await hass.services.async_call(
        CALENDAR_DOMAIN,
        "get_events",
        {
            "entity_id": ENTITY_ID,
            "start_date_time": "2026-02-16T00:00:00+00:00",
            "end_date_time": "2026-02-23T00:00:00+00:00",
        },
        blocking=True,
        return_response=True,
    )
    events = response[ENTITY_ID]["events"]
    assert [event["summary"] for event in events] == [
        "Olympiacos 81–67 AEK",
        "Maroussi 67–91 Olympiacos",
        "Olympiacos 68–79 Panathinaikos",
    ]
    assert events[-1]["location"] == "Κ.Γ. ΝΕΑΣ ΑΛΙΚΑΡΝΑΣΣΟΥ ΔΥΟ ΑΟΡΑΚΙΑ"
    assert events[-1]["description"].startswith(
        "Greek Cup 2025-2026 · Final (Phase 5)\n"
    )


async def test_cup_is_read_every_12_hours(
    hass: HomeAssistant,
    mock_esake: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer,
) -> None:
    """The current season's Cup is read again after 12 hours, last season never."""
    await _setup(hass, config_entry)
    coordinator = config_entry.runtime_data
    first = _cup_calls(mock_esake)
    assert first == 26 + 12  # 2025-26 has 26 pages, 2026-27 has 12 so far

    freezer.tick(6 * 3600)
    await coordinator.async_refresh()
    assert _cup_calls(mock_esake) == first

    freezer.tick(6 * 3600)
    await coordinator.async_refresh()
    assert _cup_calls(mock_esake) == first + 12


async def test_cup_outage_keeps_league_and_cache(
    hass: HomeAssistant,
    mock_esake: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer,
) -> None:
    """If apps.basket.gr is down, the league updates and cached Cup games stay."""
    await _setup(hass, config_entry)
    coordinator = config_entry.runtime_data

    mock_esake.clear_requests()
    mock_esake.get(INDEX_URL, text=fixture("results_index.html"))
    mock_esake.get(
        re.compile(r"EsaketeamView\?.*idchampionship=184645B9"),
        text=fixture("team_olympiacos_2026_2027.html"),
    )
    mock_esake.get(re.compile(r"apps\.basket\.gr"), exc=aiohttp.ClientError())
    freezer.tick(13 * 3600)
    await coordinator.async_refresh()

    assert coordinator.last_update_success
    assert coordinator.failed_seasons == []
    assert coordinator.failed_cup_seasons == ["2026-2027"]
    assert sum(game.competition is Competition.CUP for game in coordinator.data) == 3


async def test_cup_not_picked(
    hass: HomeAssistant, mock_esake: AiohttpClientMocker
) -> None:
    """Without the Cup picked, apps.basket.gr is never asked."""
    entry = MockConfigEntry(
        domain="gbl_calendar",
        title="Olympiacos GBL",
        unique_id=OLYMPIACOS,
        data={"team_id": OLYMPIACOS, "team_name": "Olympiacos"},
        options={CONF_COMPETITIONS: ["league", "playoffs"], CONF_NAME_LANGUAGE: "en"},
    )
    await _setup(hass, entry)
    assert _cup_calls(mock_esake) == 0
    assert not any(
        game.competition is Competition.CUP for game in entry.runtime_data.data
    )
    assert entry.runtime_data.cup_seasons == {}


@pytest.mark.parametrize("last_fetched", [None, "not a time"])
async def test_cup_read_when_last_time_unknown(
    hass: HomeAssistant,
    mock_esake: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    hass_storage: dict[str, Any],
    last_fetched: str | None,
) -> None:
    """A cached Cup without a readable last-read time is read again."""
    key = f"gbl_calendar.{config_entry.entry_id}"
    hass_storage[key] = {
        "version": STORAGE_VERSION,
        "key": key,
        "data": {
            "parser_version": PARSER_VERSION,
            "index": None,
            "seasons": {},
            "cup_seasons": {"2026-2027": [], "2025-2026": []},
            "last_fetched": None,
            "cup_last_fetched": last_fetched,
        },
    }
    await _setup(hass, config_entry)
    # Only this season is read; last season's (empty) Cup stays cached.
    assert _cup_calls(mock_esake) == 12
    assert config_entry.runtime_data.cup_last_fetched not in (None, "not a time")
