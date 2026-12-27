# NFL Bets — Rick's prediction-market assistant

**Suggestions and alerts only.** It never signs in to a betting account, never places a bet, never buys anything. You place every bet yourself in the Robinhood app.

**Open it:** https://rcarrier1995.github.io/nfl-bets/ — works on phone and computer. On iPhone: Safari → Share → *Add to Home Screen*.

## How it runs (free, in the cloud)
- **GitHub Pages** hosts the app (`docs/`).
- **GitHub Actions** runs `engine/` in a loop (`.github/workflows/loop.yml`): every 6 minutes around games, every 10 otherwise. In Central time it decides what's due:
  | Job | When (CT) |
  |---|---|
  | pregame | when the week turns over (Tue ~1:15 AM) — everything for the new week, and the baseline fresh news is measured from |
  | stats | daily, not during games — team/player stats, form, records; again every 3 h while a finished game is missing |
  | Game-day alert (A picks, Buys, top combo under 10¢) | Thu & Sun 11:00 |
  | nfl-sunday-inactives | Sun 10:30 |
  | nfl-live-sunday | every 10 min while any game is live |
  | nfl-window-early / late / snf | Sun 15:35 / 18:50 / 23:00 (and the moment a window's last game is final) |
  | nfl-learning-monday | Mon 23:45 (after MNF) |
  | board refresh | hourly otherwise |
- Results are committed back to `docs/data/` (what the app reads) and `state/` (model memory).
- **Manual jobs:** Actions → *manual* → Run workflow (e.g. `inactives` for the Sunday inactives check).

## Phone alerts
Free **ntfy** app → subscribe to your private topic. The topic lives in the GitHub secret `NTFY_TOPIC` (Settings → Secrets and variables → Actions), never in the public files.

**Reliability (2026-11-25):** a separate `watchdog` job checks the live app every 10 min (one long job that restarts itself; it and the loop start each other, `engine/keepalive.py`) and buzzes once if it stops loading or updating (and restarts the loop); 3 crashed updates in a row, a feed down near game time, or data that fails the common-sense checks (`engine/sanity.py`, calls go on hold) also buzz once, then again when fixed. Weekly data backups are saved as GitHub Releases.

## Free data
ESPN (unofficial), Kalshi public API (price proxy — confirm in Robinhood), nflverse, Open-Meteo. No paid keys.

## Code
- `engine/model.py` Version B pricing · `engine/combos.py` exhaustive combo search · `engine/injuries.py` live injury formula + NextQFactor · `engine/live.py` live alerts · `engine/learning.py` grading, lessons, calibration · `engine/backtest.py` rebuilt backtest · `engine/run.py` scheduler.
- Tests: `python -m pytest -q tests` — run offline on a temporary copy of `state/` and `docs/data/` (`tests/conftest.py`), so they never change saved data. CI also runs `pyflakes` (unused code) and `node --check docs/app.js`.
- Side jobs (research, notes, alerts) never stop the board; a failure is logged with its line and listed under Setup → Feed health → Background jobs.
- `docs/site.js` holds the owner's settings (app name, address, owner). `engine/sources.py` lists every outside data feed and how to swap one.
- `docs/record.html` is the public track record (`engine/record.py`). `python -m engine.record audit` checks every pick against the public history.
- `docs/terms.html` and `docs/privacy.html` are drafts for a lawyer to review.
- After editing `docs/app.js`, `docs/site.js` or `docs/style.css`, run `python -m engine.stamp` (cache-busting version; a test checks it).
