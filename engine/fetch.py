"""Free data feeds with background health tracking and last-good-data fallback."""
import gzip
import io
import json
import math
import os
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from . import config as C
from . import sources as SRC

HEALTH_FILE = os.path.join(C.STATE, "health.json")
UA = {"User-Agent": "nfl-bets-assistant/1.0 (personal, read-only)"}


def now_utc():
    return datetime.now(timezone.utc)


def iso(dt=None):
    return (dt or now_utc()).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def _clean(o):
    """NaN/Infinity are not valid JSON (browsers refuse the whole file): write them as null."""
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


def save_json(path, obj, compact=False):
    obj = _clean(obj)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        if compact:
            json.dump(obj, f, separators=(",", ":"), default=str, allow_nan=False)
        else:
            json.dump(obj, f, indent=1, default=str, allow_nan=False)
    os.replace(tmp, path)


class Health:
    """Records each feed's last success/failure. Never shown in main views."""

    def __init__(self):
        self.data = load_json(HEALTH_FILE, {}) or {}

    def ok(self, feed, note=""):
        d = self.data.setdefault(feed, {})
        d.update({"ok": True, "lastOk": iso(), "note": note, "fails": 0})

    def fail(self, feed, err):
        d = self.data.setdefault(feed, {})
        d.update({"ok": False, "lastFail": iso(), "error": str(err)[:200], "fails": d.get("fails", 0) + 1})

    def save(self):
        save_json(HEALTH_FILE, self.data)


HEALTH = Health()


def _retryable(e):
    """A 4xx answer (except 'too many requests' / 'timed out') will not change on a retry: give up at once."""
    code = getattr(e, "code", None)
    return not (isinstance(e, urllib.error.HTTPError) and code and 400 <= code < 500 and code not in (408, 429))


def _get(url, timeout=25, raw=False, tries=3):
    stand_in = SRC.replacement(url)      # a licensed feed registered in sources.py
    if stand_in:
        return stand_in(url)
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read()
            return body if raw else json.loads(body)
        except Exception as e:  # noqa
            last = e
            if i == tries - 1 or not _retryable(e):
                break
            time.sleep(1.5 * (i + 1))
    raise last


def cached(feed, key, fn):
    """Run fn(); on success cache result; on failure return last good copy (flagged stale)."""
    path = os.path.join(C.CACHE, f"{feed}_{key}.json")
    try:
        val = fn()
        save_json(path, {"at": iso(), "val": val}, compact=True)
        HEALTH.ok(feed)
        return val, False
    except Exception as e:
        HEALTH.fail(feed, e)
        old = load_json(path)
        if old:
            return old["val"], True
        return None, True


# ---------- ESPN (unofficial) ----------
# Playoffs: ESPN calls them season type 3, weeks 1-5 (4 = Pro Bowl). Inside the app they continue the
# regular-season count like nflverse does (19 Wild Card, 20 Divisional, 21 Conference, 22 Super Bowl), so
# playoff games never share keys, records or saved state with regular-season weeks 1-5.
POST_WEEK = {1: 19, 2: 20, 3: 21, 5: 22}
ESPN_POST = {v: k for k, v in POST_WEEK.items()}
LAST_WEEK = 22
WEEK_NAMES = {19: "Wild Card", 20: "Divisional", 21: "Conference", 22: "Super Bowl"}


def week_label(week):
    """'Week 12' in the regular season, the round name in the playoffs."""
    try:
        w = int(week)
    except (TypeError, ValueError):
        return "Week ?"
    return WEEK_NAMES.get(w, f"Week {w}")


def normalize_scoreboard(sb):
    """Rewrite ESPN playoff week numbers to the app's 19-22, drop the Pro Bowl (AFC vs NFC, no market)."""
    if not isinstance(sb, dict):
        return sb
    if not (sb.get("season") or {}).get("type") and sb.get("events"):   # some ESPN replies only tag the events
        sb["season"] = {**(sb.get("season") or {}), **{k: v for k, v in (sb["events"][0].get("season") or {}).items() if k in ("year", "type")}}
    if (sb.get("season") or {}).get("type") == 3 and isinstance(sb.get("week"), dict) and not sb["week"].get("espn"):
        n = sb["week"].get("number")
        sb["week"] = {**sb["week"], "espn": n, "number": POST_WEEK.get(int(n)) if n is not None else None}
    evs = []
    for ev in sb.get("events") or []:
        if isinstance(ev.get("week"), dict) and (ev.get("season") or {}).get("type") == 3 and not ev["week"].get("espn"):
            n = ev["week"].get("number")
            ev["week"] = {**ev["week"], "espn": n, "number": POST_WEEK.get(int(n)) if n is not None else None}
        if (ev.get("season") or {}).get("type") == 3 and (ev.get("week") or {}).get("number") is None:
            continue   # Pro Bowl
        comp = ((ev.get("competitions") or [{}])[0].get("competitors")) or []
        if any(str((c.get("team") or {}).get("abbreviation") or "TBD").upper() == "TBD" for c in comp):
            continue   # playoff placeholder (teams not known yet)
        evs.append(ev)
    if "events" in sb:
        sb["events"] = evs
    return sb


def espn_scoreboard(dates=None, week=None, season=None):
    q = []
    if dates:
        q.append(f"dates={dates}")
    if week:
        w = int(week)
        q += [f"week={ESPN_POST[w]}", "seasontype=3"] if w in ESPN_POST else [f"week={w}", "seasontype=2"]
    if season:
        q.append(f"season={season}")
    url = C.ESPN_SCOREBOARD + ("?" + "&".join(q) if q else "")
    key = f"sb_{dates or ''}{week or ''}"
    val, stale = cached("espn", key, lambda: _get(url))
    return normalize_scoreboard(val), stale


def week_turnover(last_kickoff):
    """When the app moves to the next week (Rick 2026-12-19: NFL weeks run Tuesday to Monday night):
    the Tuesday after the week's last game, at 12:00 AM Central, but never sooner than 6 hours after that
    game's kickoff, so Monday night's game is graded and shown as Final first (about 1:15 AM after a
    7:15 PM kickoff). A game moved to a Tuesday or Wednesday (weather, postponement) keeps its week
    until 8 hours after its kickoff."""
    t = last_kickoff.astimezone(C.CT)
    if t.weekday() in (1, 2):
        return last_kickoff + timedelta(hours=8)
    tue = t.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=(1 - t.weekday()) % 7)
    return max(tue, last_kickoff + timedelta(hours=6))


def current_scoreboard(now=None):
    """ESPN's default scoreboard stays on the old week until about Wednesday. Once every game of that week
    is final and it's Tuesday (Central), move on to the next week (Rick 2026-11-24: app said Week 11 on
    Tuesday; 2026-12-19: weeks run Tuesday to Monday night)."""
    sb, stale = espn_scoreboard()
    try:
        typ = (((sb or {}).get("season") or {}).get("type"))
        yr = ((sb or {}).get("season") or {}).get("year")
        if typ == 3 and ((sb or {}).get("week") or {}).get("number") is None:   # Pro Bowl week -> Super Bowl
            sb2, st2 = espn_scoreboard(week=LAST_WEEK, season=yr)
            if sb2 and sb2.get("events"):
                return sb2, st2
        ev = (sb or {}).get("events") or []
        wk = ((sb or {}).get("week") or {}).get("number")
        last = max((e.get("date") or "") for e in ev) if ev else ""
        # Monday night's game stays on the board as Final until the week turns over on Tuesday
        done_long = bool(last) and (now or datetime.now(timezone.utc)) >= week_turnover(datetime.fromisoformat(last.replace("Z", "+00:00")))
        if ev and wk and typ in (2, 3) and int(wk) < LAST_WEEK and done_long and all(e["status"]["type"]["state"] == "post" for e in ev):
            nxt, st2 = espn_scoreboard(week=int(wk) + 1, season=yr)
            if nxt and nxt.get("events"):
                return nxt, st2
    except Exception as e:
        print("week rollover check failed:", e)
    return sb, stale


def espn_summary(event_id):
    return cached("espn", f"sum_{event_id}", lambda: _get(f"{C.ESPN_SUMMARY}?event={event_id}"))


def espn_injuries():
    """{team: [injury rows]} for the whole league. The game summary lists only 5 players a team (seen 2026-12-27: SF's
    Mike Evans and LAC's Tre' Harris, both out, were cut off); this list has the 25 newest updates per team,
    and older_injuries() adds this week's updates that no longer fit."""
    d, _ = cached("injuries", "league", lambda: _get(C.ESPN_INJURIES))
    out = {}
    for blk in (d or {}).get("injuries") or []:
        rows = blk.get("injuries") or []
        t = next((((i.get("athlete") or {}).get("team") or {}).get("abbreviation") for i in rows if (i.get("athlete") or {}).get("team")), None)
        if t:
            out[C.espn_abbr(t)] = rows
            try:
                out[C.espn_abbr(t)] = rows + older_injuries(blk.get("id"), rows)
            except Exception as e:      # the starter check then says the list may be cut off
                soft_fail("full injury list", e)
    return out


INJ_CAP = 25          # rows a team on the league-wide list


def older_injuries(team_id, rows, now=None):
    """This week's updates that fell off a team's league-wide list (2026-12-29: 25 routine updates after the weekend pushed
    BAL's Rashod Bateman, out, and Ronnie Stanley, questionable, off it). Same row shape, read from the team's own list
    until it is older than INJ_DAYS. A new update always enters at the top, so this is only read again when a row drops off."""
    since = (now or datetime.now(timezone.utc)) - timedelta(days=C.INJ_DAYS)
    when = lambda r: datetime.fromisoformat(str(r.get("date")).replace("Z", "+00:00"))
    if len(rows) < INJ_CAP or not team_id or when(min(rows, key=when)) < since:
        return []
    last = min(rows, key=when).get("id")
    path = os.path.join(C.CACHE, f"injuries_older_{team_id}.json")
    old = load_json(path) or {}
    if old.get("last") == last:
        return old["rows"]
    https = lambda ref: _get(ref["$ref"].replace("http://", "https://", 1), timeout=15)
    pid = lambda s: (re.search(r"/(?:id|athletes)/(\d+)", s) or [None, None])[1]
    have = {str(r.get("id")) for r in rows}
    seen = {pid(link.get("href") or "") for r in rows for link in (r.get("athlete") or {}).get("links") or []}
    refs = [i for i in _get(C.ESPN_TEAM_INJURIES.format(t=team_id)).get("items") or []
            if i["$ref"].split("?")[0].rsplit("/", 1)[-1] not in have]
    out = []
    with ThreadPoolExecutor(8) as pool:
        for k in range(0, len(refs), 8):
            got = sorted(pool.map(https, refs[k:k + 8]), key=when, reverse=True)
            for r in got:
                who = pid(r["athlete"]["$ref"])
                if who in seen:      # a newer update for him is already there
                    continue
                seen.add(who)
                a = https(r["athlete"]) if when(r) >= since and r.get("status") != "Active" else {}
                out.append({"id": r.get("id"), "status": r.get("status"), "date": r.get("date"), "details": r.get("details"),
                            "athlete": {"displayName": a.get("displayName"), "position": a.get("position")}})
            if all(when(r) < since for r in got):
                break
    save_json(path, {"last": last, "rows": out}, compact=True)
    return out


# ---------- Kalshi public (no auth) ----------
def kalshi_events():
    def go():
        out, cursor = [], ""
        for _ in range(5):
            url = C.KALSHI_EVENTS + (f"&cursor={cursor}" if cursor else "")
            d = _get(url)
            out += d.get("events", [])
            cursor = d.get("cursor") or ""
            if not cursor:
                break
        return out
    return cached("kalshi", "events", go)


# ---------- Open-Meteo (no key) ----------
def kalshi_day_range(ticker, start_ts, end_ts):
    """(low, high) traded price in cents for one Kalshi market between two unix times, from its
    public 1-minute candles. None if no trades or the call fails (never guessed)."""
    series = ticker.split("-")[0]
    url = (f"{C.KALSHI_BASE}/series/{series}/markets/{ticker}/candlesticks"
           f"?start_ts={int(start_ts)}&end_ts={int(end_ts)}&period_interval=1")
    try:
        d = _get(url, timeout=15, tries=2)
    except Exception:
        return None
    lo = hi = None
    for c in d.get("candlesticks") or []:
        p = c.get("price") or {}
        try:
            l, h = float(p.get("low_dollars")) * 100, float(p.get("high_dollars")) * 100
        except (TypeError, ValueError):
            continue
        if float(c.get("volume_fp") or 0) <= 0:
            continue
        lo = l if lo is None else min(lo, l)
        hi = h if hi is None else max(hi, h)
    return None if lo is None else (round(lo, 1), round(hi, 1))


def weather_batch(points):
    """points: list of (lat, lon). One call for all stadiums. Forecast API incl. past day."""
    if not points:
        return [], False
    lat = ",".join(f"{p[0]:.4f}" for p in points)
    lon = ",".join(f"{p[1]:.4f}" for p in points)
    url = (f"{C.OPEN_METEO}?latitude={lat}&longitude={lon}"
           "&hourly=temperature_2m,wind_speed_10m,wind_gusts_10m,precipitation,weather_code"
           "&temperature_unit=fahrenheit&wind_speed_unit=mph&precipitation_unit=inch"
           "&timezone=UTC&past_days=2&forecast_days=8")

    def go():
        d = _get(url, timeout=40)
        return d if isinstance(d, list) else [d]
    return cached("weather", "batch", go)


# ---------- nflverse GitHub releases ----------
# Side steps never stop the board. When one fails, the reason is printed with the line it failed on (GitHub Actions
# log) and listed on the board, so Setup -> Feed health shows it; engine/alarm.py buzzes once if it keeps failing.
STEP_FAILS = {}


def soft_fail(step, e):
    import traceback
    print(f"{step} failed: {type(e).__name__}: {e}")
    traceback.print_exc(limit=3)
    STEP_FAILS[step] = {"at": iso(), "error": f"{type(e).__name__}: {str(e)[:160]}"}


def nflverse_csv(tag, fname):
    """Download a release file into state/cache (weekly). Returns local path or None."""
    path = os.path.join(C.CACHE, "nflverse", fname)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        body = _get(f"{C.NFLVERSE}/{tag}/{fname}", timeout=120, raw=True)
        with open(path, "wb") as f:
            f.write(body)
        HEALTH.ok("nflverse", fname)
    except Exception as e:
        HEALTH.fail("nflverse", f"{fname}: {e}")
        if not os.path.exists(path):
            return None
    return path


def read_csv(path, **kw):
    import pandas as pd
    if path is None:
        return None
    if path.endswith(".gz"):
        with gzip.open(path, "rb") as f:
            return pd.read_csv(io.BytesIO(f.read()), low_memory=False, **kw)
    return pd.read_csv(path, low_memory=False, **kw)
