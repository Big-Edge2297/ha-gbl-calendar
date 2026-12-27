# **GBL Basketball Calendar**

<p align="center">

[![Marketplace Default](https://img.shields.io/badge/Marketplace-Default-41BDF5.svg?style=flat-square)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Big-Edge2297&repository=ha-gbl-calendar&category=integration)
[![GitHub release](https://img.shields.io/github/v/release/Big-Edge2297/ha-gbl-calendar?style=flat-square)](https://github.com/Big-Edge2297/ha-gbl-calendar/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/Big-Edge2297/ha-gbl-calendar/total?style=flat-square&label=downloads)](https://github.com/Big-Edge2297/ha-gbl-calendar/releases)
[![Latest release downloads](https://img.shields.io/github/downloads/Big-Edge2297/ha-gbl-calendar/latest/total?style=flat-square&label=latest%20release)](https://github.com/Big-Edge2297/ha-gbl-calendar/releases/latest)
[![Validate](https://img.shields.io/github/actions/workflow/status/Big-Edge2297/ha-gbl-calendar/validate.yml?branch=main&style=flat-square&label=validate)](https://github.com/Big-Edge2297/ha-gbl-calendar/actions/workflows/validate.yml)

</p>

<p align="center">
  <img src=".github/assets/banner.png" alt="GBL Basketball Calendar for Home Assistant" width="100%">
</p>

**GBL Basketball Calendar** puts your team's Stoiximan Greek Basketball League
games into a local Home Assistant calendar: the regular season, the playoffs, the
Super Cup and the Greek Cup. Pick a team, for example Olympiacos, and every game shows up with
its official tip-off time in your own time zone, the arena and the TV channel.
Once a game is over, the final score appears in the title.

## ✨ Features

- 🏀 **Pick your team** from this season's teams
- ✅ **Pick your games**: regular season, playoffs, Super Cup and Greek Cup, in any combination
- 🕒 **Your time zone**: official tip-off times from the league, shown in local time
- 📺 **Arena and TV channel** on every game, and a link to the game page
- 🏆 **Final scores** in the event title once a game is played
- 🔁 **Stays up to date**: checks for new tip-off times and changes every 6 hours
- 📴 **Works offline**: the schedule is cached, so the calendar survives restarts
  without internet
- 🧩 **Several calendars**: add the integration once per team you follow
- 🤖 **Automation friendly**: calendar triggers, plus attributes such as
  `opponent`, `home_away`, `round` and `tv_channel`
- 🇬🇷 **English or Greek** team names, and a Greek translation of the setup screens
- 🔒 **No account, no API key**, no extra Python packages

## 📦 Installation

### Marketplace (recommended)

GBL Basketball Calendar installs through the Home Assistant Marketplace, built into Home Assistant 2026.11 and newer:

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Big-Edge2297&repository=ha-gbl-calendar&category=integration)

Or by hand:

1. Go to **Settings → Marketplace**, open the **⋮** menu and choose **Custom repositories**.
2. Add `https://github.com/Big-Edge2297/ha-gbl-calendar` with the type **Integration**.
3. Open **GBL Basketball Calendar** and install it.
4. Set it up as below. Updates need a restart of Home Assistant.

On Home Assistant older than 2026.11, add the same repository to HACS as a custom repository instead.

### Manual

1. Download `gbl_calendar.zip` from the [latest release](https://github.com/Big-Edge2297/ha-gbl-calendar/releases/latest).
2. Unzip it into `config/custom_components/gbl_calendar/`.
3. Restart Home Assistant.

### Removing

1. Go to **Settings → Devices & services → GBL Basketball Calendar**, open each calendar's three-dot menu and choose **Delete**. This also removes its saved schedule.
2. In **Settings → Marketplace**, open **GBL Basketball Calendar** and remove it. For a manual install, delete `config/custom_components/gbl_calendar/` instead.
3. Restart Home Assistant.

## ⚙️ Setup

[![Open your Home Assistant instance and start setting up GBL Basketball Calendar.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=gbl_calendar)

Or go to **Settings → Devices & services → Add integration** and search for
**GBL Basketball Calendar**. Pick a team, then tick the games you want:

| Option | What it adds |
| --- | --- |
| Regular season | Every round of the regular season |
| Playoffs | Quarter-finals, semi-finals and finals, as soon as they're scheduled |
| Super Cup | The pre-season Super Cup, if your team plays in it |
| Greek Cup | Your team's Greek Cup games, from the federation's results app |
| Team names | English (`Olympiacos`) or Greek as on esake.gr (`ΟΛΥΜΠΙΑΚΟΣ`) |

The calendar is named after the team, for example **Olympiacos GBL**. To change
your choices later, open the integration and select **Configure**.

## 📅 What the events look like

| Field | Example |
| --- | --- |
| Title | `Olympiacos – PAOK`, and `Olympiacos 95–84 PAOK` once it's played |
| Location | `SUNEL ARENA` |
| Description | Competition, season and round, TV channel and a link to the game page |
| Start | The official tip-off time, in your time zone |
| End | Start plus 2 hours |

The home team always comes first. If a tip-off time hasn't been set yet, which
is normal for games more than a few weeks away, the game appears as an all-day
event until the league announces the time.

The calendar entity (for example `calendar.olympiacos_gbl`) is **on** while a
game is being played. It also has these attributes for the current or next
game: `season`, `competition`, `round`, `opponent`, `home_away`, `venue`,
`tv_channel` and `game_id`.

## 🤖 Automation examples

**Get a notification 30 minutes before every game, with the TV channel:**

```yaml
automation:
  - alias: "GBL: tip-off in 30 minutes"
    triggers:
      - trigger: calendar
        event: start
        entity_id: calendar.olympiacos_gbl
        offset: "-0:30:0"
    actions:
      - action: notify.notify
        data:
          title: "🏀 Tip-off in 30 minutes"
          message: >-
            {{ trigger.calendar_event.summary }}
            at {{ trigger.calendar_event.location }},
            on {{ state_attr('calendar.olympiacos_gbl', 'tv_channel') or 'TV to be announced' }}
```

**Only for home games:**

```yaml
    conditions:
      - condition: state
        entity_id: calendar.olympiacos_gbl
        attribute: home_away
        state: home
```

**Show the next game on a dashboard:**

```yaml
type: markdown
content: >-
  {% set cal = 'calendar.olympiacos_gbl' %}
  ### 🏀 Next game
  **{{ state_attr(cal, 'message') }}**
  {{ as_timestamp(state_attr(cal, 'start_time')) | timestamp_custom('%A %d %B, %H:%M') }}
  {{ state_attr(cal, 'location') }} · {{ state_attr(cal, 'tv_channel') }}
```

Or add the built-in **Calendar card** to see the whole season.

## ❓ FAQ

<details>
<summary><b>Where does the data come from?</b></summary>

League games, playoffs and the Super Cup come from
[esake.gr](https://www.esake.gr), the official site of the Stoiximan Greek
Basketball League. There is no public API, so the integration reads your team's
schedule page, which lists every game of the season with its date, tip-off time,
arena, TV channel and score. That's one request every 6 hours, plus one for the
list of seasons.

Greek Cup games come from the Hellenic Basketball Federation's results app
([apps.basket.gr](https://apps.basket.gr/iframe/seasons/12/standings?competition_id=8)),
because the Cup is run by the federation, not the league. Reading the whole Cup
takes 10 to 25 small requests, so it's checked every 12 hours, and only if you
picked the Greek Cup.

Last season is read once and then kept. All times are published in Greek local
time; the integration converts them, including the switch between summer and
winter time.
</details>

<details>
<summary><b>How does the Greek Cup work?</b></summary>

The federation adds each phase of the Cup to its results app when it's drawn.
The early phases are for lower-division clubs. In 2025-26 the GBL teams joined in
January and the Final 8 was played in February. Your team's Cup games appear in the
calendar within 12 hours of being published, with no update needed.

The federation's app has no team ids, only names such as `ΟΛΥΜΠΙΑΚΟΣ ΚΑΕ`, so
the integration recognises GBL teams by name. Cup rounds also name their phase,
for example `Final (Phase 5)`, because each phase has its own rounds. There's no
TV channel for Cup games, and the link goes to the Cup's page rather than a game
page.

If the federation's app is down, the league games keep updating and the last
Cup games stay in the calendar.
</details>

<details>
<summary><b>What about friendlies?</b></summary>

Pre-season friendlies aren't published in one place: each club announces its
own, so there's no dependable source for them.
</details>

<details>
<summary><b>A game shows as all-day. Is that right?</b></summary>

Yes. The league sets tip-off times a few rounds at a time, often together with
the TV schedule. Until then only the date is known. The event switches to the
real time within 6 hours of the league publishing it.
</details>

<details>
<summary><b>How does the new season show up?</b></summary>

Automatically. As soon as esake.gr lists the new season, the calendar switches
to it and keeps the season before for reference. If your team isn't in the new
season, its calendar simply has no new games.
</details>

<details>
<summary><b>A game was moved. When will my calendar update?</b></summary>

Within 6 hours of the change appearing on esake.gr, or 12 hours for the Greek
Cup. To update right away, open the integration and select **⋮ → Reload**.
</details>

## 🛠️ Development

```bash
python3.14 -m venv .venv && source .venv/bin/activate
pip install -r requirements_test.txt -r requirements_lint.txt
pytest            # tests with coverage
ruff check . && ruff format --check .
```

The tests run against real esake.gr pages saved in `tests/fixtures`, and real
Greek Cup pages from apps.basket.gr in `tests/fixtures/cup`. If a site changes,
save the new pages there and update the parser in
`custom_components/gbl_calendar/api.py` (esake.gr) or `cup.py` (Greek Cup).

Each push and pull request runs hassfest, the Marketplace (HACS) validation,
Ruff, the tests and CodeQL. Dependabot keeps GitHub Actions
and test dependencies up to date. See [SECURITY.md](SECURITY.md) to report a
vulnerability.

### Releasing

1. Bump `version` in `custom_components/gbl_calendar/manifest.json` and add the
   changes to `CHANGELOG.md`.
2. Create a GitHub release with the tag `vX.Y.Z` (the same version). Use
   [`.github/RELEASE_TEMPLATE.md`](.github/RELEASE_TEMPLATE.md) for the notes.
3. The release workflow checks that the tag matches the manifest and attaches
   `gbl_calendar.zip`.

## ⚖️ Disclaimer

This is an unofficial project and isn't associated in any way with the Hellenic
Basketball Clubs Association (ΕΣΑΚΕ), the Stoiximan Greek Basketball League or its
clubs, or with the Hellenic Basketball Federation (ΕΟΚ). Stoiximan GBL and the team
names are trade marks of their owners. Schedule data comes from esake.gr and
basket.gr.

## 📄 License

[MIT](LICENSE)
