"""Shared fixtures for the GBL Basketball Calendar tests."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
import re

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.gbl_calendar.const import (
    CONF_COMPETITIONS,
    CONF_NAME_LANGUAGE,
    CONF_TEAM_ID,
    CONF_TEAM_NAME,
    DEFAULT_COMPETITIONS,
    DOMAIN,
)

FIXTURES = Path(__file__).parent / "fixtures"

OLYMPIACOS = "00000002"
CURRENT = "184645B9"  # Stoiximan GBL 2026-2027
PREVIOUS = "44B80BEB"  # Stoiximan GBL 2025-2026

INDEX_URL = re.compile(r"esake\.gr/el/action/EsakeResults")
CUP_FIXTURES = FIXTURES / "cup"


def team_url(championship: str) -> re.Pattern[str]:
    """Match a team schedule request for one season."""
    return re.compile(rf"EsaketeamView\?.*idchampionship={championship}")


def fixture(name: str) -> str:
    """Return a saved esake.gr page."""
    return (FIXTURES / name).read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load the integration from custom_components in every test."""


@pytest.fixture(autouse=True)
def frozen_time(freezer) -> None:
    """Pin "now" to the day the fixtures were saved (round 10 coming up)."""
    freezer.move_to("2026-12-10T09:00:00+00:00")


def cup_season_url(season_id: int) -> re.Pattern[str]:
    """Match the Cup page of one season on apps.basket.gr."""
    return re.compile(
        rf"apps\.basket\.gr/iframe/seasons/{season_id}/standings\?competition_id=8$"
    )


def mock_cup(aioclient_mock: AiohttpClientMocker) -> None:
    """Serve the saved Cup pages of 2025-2026 (season 11) and 2026-2027 (12)."""
    for path in sorted(CUP_FIXTURES.iterdir()):
        text = path.read_text(encoding="utf-8")
        kind, _, rest = path.stem.partition("_")
        if kind == "season" and "_stage_" in rest:
            season_id, _, stage_id = rest.partition("_stage_")
            url = re.compile(
                rf"apps\.basket\.gr/iframe/seasons/{season_id}/standings"
                rf"\?competition_id=8&competition_season_stage_id={stage_id}$"
            )
        elif kind == "season":
            url = cup_season_url(int(rest))
        elif kind == "group":
            url = re.compile(rf"apps\.basket\.gr/iframe/groups/{rest}/standings$")
        else:
            url = re.compile(rf"apps\.basket\.gr/iframe/matchweeks/{rest}/matches$")
        aioclient_mock.get(url, text=text)


@pytest.fixture
def mock_esake(aioclient_mock: AiohttpClientMocker) -> Generator[AiohttpClientMocker]:
    """Serve the saved esake.gr pages for Olympiacos and the saved Cup pages."""
    aioclient_mock.get(INDEX_URL, text=fixture("results_index.html"))
    aioclient_mock.get(
        team_url(CURRENT), text=fixture("team_olympiacos_2026_2027.html")
    )
    aioclient_mock.get(
        team_url(PREVIOUS), text=fixture("team_olympiacos_2025_2026.html")
    )
    mock_cup(aioclient_mock)
    yield aioclient_mock


@pytest.fixture
def config_entry() -> MockConfigEntry:
    """Return a config entry for Olympiacos with every competition."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Olympiacos GBL",
        unique_id=OLYMPIACOS,
        data={CONF_TEAM_ID: OLYMPIACOS, CONF_TEAM_NAME: "Olympiacos"},
        options={CONF_COMPETITIONS: DEFAULT_COMPETITIONS, CONF_NAME_LANGUAGE: "en"},
    )
