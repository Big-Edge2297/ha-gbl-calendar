# Changelog

## 0.2.0

- Greek Cup games, from the Hellenic Basketball Federation's results app
  (apps.basket.gr). Pick **Greek Cup** in the games to include; it's on by
  default for new calendars, and existing calendars can turn it on under
  **Configure**.
- Cup events have the venue, the round with its phase (for example
  `Final (Phase 5)`), the score once played, and a link to the Cup's page.
- The Cup is checked every 12 hours, and only when it's picked. If the
  federation's app is down, league games keep updating and the cached Cup games
  stay.
- Diagnostics now include the Cup cache and any Cup errors.
- The cached schedule is read again once after updating, to pick up the new
  format.

## 0.1.0

- First release.
- Calendar entity with the games of one Stoiximan GBL team, picked during setup:
  regular season, playoffs and Super Cup, for this season and the last one.
- Choose which kinds of games to show, and whether team names are written in
  English or in Greek as on esake.gr. Both can be changed later in the options.
- Official tip-off times, shown in your time zone. Games without a confirmed
  time appear as all-day events until the time is set.
- Final scores in the event titles once a game is played.
- Schedule cached on disk so the calendar keeps working when esake.gr is down.
- Diagnostics download.
