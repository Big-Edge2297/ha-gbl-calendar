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
ATTRIBUTION: Final = (
    "Schedule data provided by the Stoiximan GBL (esake.gr) and the Hellenic "
    "Basketball Federation (basket.gr)"
)

# The Greek Cup is run by the Hellenic Basketball Federation, whose results app
# lists it as competition 8. Its season ids count up by one a year: season 12
# is 2026-2027.
CUP_BASE_URL: Final = "https://apps.basket.gr"
CUP_COMPETITION_ID: Final = 8
CUP_SEASON_OFFSET: Final = 2014

# Game times on esake.gr are Greek local time.
LEAGUE_TIME_ZONE: Final = "Europe/Athens"

UPDATE_INTERVAL: Final = timedelta(hours=6)

# Reading the whole Cup takes 10-25 small requests, so it is read less often.
CUP_UPDATE_INTERVAL: Final = timedelta(hours=12)

# Games have no published end time; a basketball game takes about two hours.
GAME_DURATION: Final = timedelta(hours=2)

STORAGE_VERSION: Final = 1


class Competition(StrEnum):
    """The kinds of games a user can choose to show in the calendar."""

    LEAGUE = "league"
    PLAYOFFS = "playoffs"
    SUPER_CUP = "super_cup"
    CUP = "cup"


# Order matters: it is the order the options are shown in the config flow.
ALL_COMPETITIONS: Final[list[str]] = [competition.value for competition in Competition]
DEFAULT_COMPETITIONS: Final[list[str]] = list(ALL_COMPETITIONS)

COMPETITION_NAMES: Final[dict[Competition, str]] = {
    Competition.LEAGUE: "Stoiximan GBL",
    Competition.PLAYOFFS: "Stoiximan GBL Playoffs",
    Competition.SUPER_CUP: "Super Cup",
    Competition.CUP: "Greek Cup",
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

# How each team is written in the Greek Cup, where teams have no id. A name
# belongs to a team when it contains every word of one of the team's rules,
# after accents are removed and dots dropped ("Π.Α.Ο.Κ" becomes "ΠΑΟΚ"). The
# "ΚΑΕ" (basketball company) word keeps amateur clubs with the same town or
# name, such as "ΑΣ ΟΛΥΜΠΙΑΚΟΣ ΒΟΛΟΥ", apart from the GBL teams. Teams that are
# not listed are matched by the first word of their esake.gr name plus "ΚΑΕ".
CUP_TEAM_RULES: Final[dict[str, tuple[frozenset[str], ...]]] = {
    "00000001": (frozenset({"ΠΑΝΑΘΗΝΑΙΚΟΣ", "ΚΑΕ"}),),
    "00000002": (frozenset({"ΟΛΥΜΠΙΑΚΟΣ", "ΚΑΕ"}),),
    "00000003": (frozenset({"ΠΑΝΙΩΝΙΟΣ"}),),
    "00000005": (frozenset({"ΑΡΗΣ", "ΚΑΕ"}),),
    "0000000A": (frozenset({"ΚΟΛΟΣΣΟΣ"}),),
    "0000000C": (frozenset({"ΠΑΟΚ"}),),
    "0000000D": (frozenset({"ΠΕΡΙΣΤΕΡΙ"}),),
    "0000000F": (frozenset({"ΜΑΡΟΥΣΙ"}),),
    "00000010": (frozenset({"ΑΕΚ", "ΚΑΕ"}),),
    "00000011": (frozenset({"ΗΡΑΚΛΗΣ", "ΚΑΕ"}),),
    "0041ADCB": (
        frozenset({"ΒΙΚΟΣ", "ΦΑΛΚΟΝΣ"}),
        frozenset({"VIKOS", "FALCONS"}),
        frozenset({"VIKOS", "ΦALCONS"}),
    ),
    "2A25C696": (
        frozenset({"ΠΡΟΜΗΘΕΑΣ", "ΠΑΤΡΩΝ"}),
        frozenset({"ΠΡΟΜΗΘΕΑΣ", "ΚΑΕ"}),
    ),
    "3CA10C07": (frozenset({"ΔΟΞΑ", "ΛΕΥΚΑΔΑΣ"}),),
    "B742845D": (frozenset({"ΚΑΡΔΙΤΣΑΣ", "ΚΑΕ"}), frozenset({"ΚΑΡΔΙΤΣΑ", "ΚΑΕ"})),
    "BB4B460F": (frozenset({"MYKONOS", "ΚΑΕ"}), frozenset({"ΜΥΚΟΝΟΣ", "ΚΑΕ"})),
}

# Playoff round codes on esake.gr ("QF1", "SF2", "F5") -> English round name.
PLAYOFF_ROUNDS: Final[dict[str, str]] = {
    "QF": "Quarter-finals",
    "SF": "Semi-finals",
    "F": "Finals",
}
