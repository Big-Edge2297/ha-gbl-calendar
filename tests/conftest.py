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


@pytest.fixture
def mock_esake(aioclient_mock: AiohttpClientMocker) -> Generator[AiohttpClientMocker]:
    """Serve the saved results page and Olympiacos's two seasons."""
    aioclient_mock.get(INDEX_URL, text=fixture("results_index.html"))
    aioclient_mock.get(
        team_url(CURRENT), text=fixture("team_olympiacos_2026_2027.html")
    )
    aioclient_mock.get(
        team_url(PREVIOUS), text=fixture("team_olympiacos_2025_2026.html")
    )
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
