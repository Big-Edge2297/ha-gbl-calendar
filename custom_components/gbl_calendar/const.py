"""Constants for the GBL Basketball Calendar integration."""

from __future__ import annotations

from datetime import timedelta
from enum import StrEnum
from typing import Final

DOMAIN: Final = "gbl_calendar"

CONF_TEAM_ID: Final = "team_id"
CONF_TEAM_NAME: Final = "team_name"
CONF_COMPETITIONS: Final = "competitions"
CONF_NAME_LANGUAGE: Final = "name_language"

BASE_URL: Final = "https://www.esake.gr"
RESULTS_PATH: Final = "/el/action/EsakeResults"
TEAM_PATH: Final = "/el/action/EsaketeamView"
GAME_PATH: Final = "/el/action/EsakegameView"
API_TIMEOUT: Final = 30
ATTRIBUTION: Final = "Schedule data provided by the Stoiximan GBL (esake.gr)"

# Game times on esake.gr are Greek local time.
LEAGUE_TIME_ZONE: Final = "Europe/Athens"

UPDATE_INTERVAL: Final = timedelta(hours=6)

# Games have no published end time; a basketball game takes about two hours.
GAME_DURATION: Final = timedelta(hours=2)

STORAGE_VERSION: Final = 1


class Competition(StrEnum):
    """The kinds of games a user can choose to show in the calendar."""

    LEAGUE = "league"
    PLAYOFFS = "playoffs"
    SUPER_CUP = "super_cup"


# Order matters: it is the order the options are shown in the config flow.
ALL_COMPETITIONS: Final[list[str]] = [competition.value for competition in Competition]
DEFAULT_COMPETITIONS: Final[list[str]] = list(ALL_COMPETITIONS)

COMPETITION_NAMES: Final[dict[Competition, str]] = {
    Competition.LEAGUE: "Stoiximan GBL",
    Competition.PLAYOFFS: "Stoiximan GBL Playoffs",
    Competition.SUPER_CUP: "Super Cup",
}


class NameLanguage(StrEnum):
    """How team names are written in event titles."""

    ENGLISH = "en"
    GREEK = "el"


DEFAULT_NAME_LANGUAGE: Final = NameLanguage.ENGLISH

# English names for esake.gr team IDs, without sponsor names. The IDs stay the
# same from season to season. Teams that are not listed keep the name esake.gr
# shows.
TEAM_NAMES_EN: Final[dict[str, str]] = {
    "00000001": "Panathinaikos",
    "00000002": "Olympiacos",
    "00000003": "Panionios",
    "00000005": "Aris",
    "0000000A": "Kolossos Rodou",
    "0000000C": "PAOK",
    "0000000D": "Peristeri",
    "0000000F": "Maroussi",
    "00000010": "AEK",
    "00000011": "Iraklis",
    "0041ADCB": "Vikos Falcons",
    "2A25C696": "Promitheas Patras",
    "3CA10C07": "Doxa Lefkadas",
    "B742845D": "Karditsa",
    "BB4B460F": "Mykonos",
}

# Playoff round codes on esake.gr ("QF1", "SF2", "F5") -> English round name.
PLAYOFF_ROUNDS: Final[dict[str, str]] = {
    "QF": "Quarter-finals",
    "SF": "Semi-finals",
    "F": "Finals",
}
