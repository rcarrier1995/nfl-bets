"""Extra free sportsbook feed (Rick, 2026-11-25), INFO ONLY: never changes Buy / Wait / Pass.

  TheRundown  DraftKings, FanDuel, BetMGM moneylines, 5 min behind. Secret RUNDOWN_API_KEY (free: 20,000 data points/day).

Off until its secret exists, called only while a game starts within 8 days, and spaced so it stays inside its free
limit. Prices are de-vigged into a win % per team. If the feed fails its slot stays empty (never guessed).
(PinnWire and OddsPapi were removed 2026-12-15: trial/paid only, Rick skipped them.)
"""
import json
import os
import time
import urllib.request
from datetime import datetime, timedelta

from . import config as C
from . import sources as SRC
from .fetch import load_json, save_json, iso, HEALTH

STATE_FILE = os.path.join(C.STATE, "books.json")
EVERY = {"rundown": 10}     # minutes between calls in game/pregame windows (quota.py)
KEYS = {"rundown": "RUNDOWN_API_KEY"}
UA = "nfl-bets-assistant/1.0 (personal, read-only)"


def _get(url, headers=None, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _p_us(a):
    try:
        a = float(str(a).replace("+", ""))
    except (TypeError, ValueError):
        return None
    if abs(a) < 100:
        return None
    return 100 / (a + 100) if a > 0 else -a / (-a + 100)


def _devig(pa, ph):
    if pa is None or ph is None or pa + ph <= 0:
        return None
    return round(pa / (pa + ph) * 100, 1), round(ph / (pa + ph) * 100, 1)


class Teams:
    """Find the ESPN abbreviation inside any book's team name ('Green Bay Packers', 'Packers', 'GB')."""

    def __init__(self, nick):
        self.nick = {a: n.lower() for a, n in nick.items() if n}

    def find(self, *names):
        for s in names:
            s = (s or "").strip()
            if not s:
                continue
            if s.upper() in self.nick:
                return s.upper()
            low = s.lower()
            hits = [a for a, n in self.nick.items() if n in low]
            if len(hits) == 1:
                return hits[0]
        return None


def rundown(key, T, dates):
    out = {}
    for i, ds in enumerate(dates):
        if i:
            time.sleep(1.2)           # free plan: 1 request a second
        d = _get(f"{SRC.url('rundown').format(ds=ds)}?market_ids=1&affiliate_ids=19,23,22"
                 f"&main_line=true&offset=360", {"X-TheRundown-Key": key})
        for e in d.get("events") or []:
            teams = e.get("teams") or []
            ab = {("home" if t.get("is_home") else "away"): T.find(t.get("mascot"), t.get("abbreviation"), t.get("name"))
                  for t in teams}
            ids = {t.get("team_id"): ("home" if t.get("is_home") else "away") for t in teams}
            if not (ab.get("away") and ab.get("home")):
                continue
            for m in e.get("markets") or []:
                if m.get("market_id") != 1:
                    continue
                by_book = {}
                for part in m.get("participants") or []:
                    side = ids.get(part.get("id"))
                    for ln in (part.get("lines") or [])[:1]:
                        for aff, pz in (ln.get("prices") or {}).items():
                            if side and abs(float(pz.get("price") or 0)) >= 100:
                                by_book.setdefault(aff, {})[side] = _p_us(pz.get("price"))
                names = {"19": "DraftKings", "23": "FanDuel", "22": "BetMGM"}
                for aff, sides in by_book.items():
                    p = _devig(sides.get("away"), sides.get("home"))
                    if p and aff in names:
                        out.setdefault(frozenset((ab["away"], ab["home"])), {})[names[aff]] = \
                            {ab["away"]: p[0], ab["home"]: p[1]}
    return out


# ---------------- refresh + attach ----------------
def refresh(nick, games, now):
    """Call each switched-on feed when due (schedule in quota.py). Returns merged {game: {book: {...}}}."""
    from . import quota as Q
    games = Q.norm(games)
    kickoffs = [k for k, s in games if s == "pre"]
    st = load_json(STATE_FILE, {}) or {}
    soon = any(k and timedelta(0) < k - now < timedelta(days=8) for k in kickoffs)
    T = Teams(nick)
    dates = sorted({k.astimezone(C.CT).strftime("%Y-%m-%d") for k in kickoffs if k and timedelta(0) < k - now < timedelta(days=8)})
    for name, env in KEYS.items():
        key = (os.environ.get(env) or "").strip()
        s = st.setdefault(name, {})
        s["on"] = bool(key)
        if not key or not soon:
            continue
        last = s.get("at")
        last = datetime.fromisoformat(last.replace("Z", "+00:00")) if last else None
        if not Q.due(last, now, games, EVERY[name], EVERY[name]):
            continue
        try:
            data = rundown(key, T, dates)
            s.update({"at": iso(now), "ok": True, "games": len(data), "data": {"|".join(sorted(k)): v for k, v in data.items()}})
            s.pop("error", None)
            HEALTH.ok(name, f"{len(data)} games")
        except Exception as e:  # noqa
            s.update({"at": iso(now), "ok": False, "error": str(e)[:200]})
            HEALTH.fail(name, e)
    save_json(STATE_FILE, st)
    merged = {}
    for name in KEYS:
        s = st.get(name) or {}
        if not s.get("on") or not s.get("data"):
            continue
        okat = s.get("at") if s.get("ok") else None
        if not okat:
            continue
        for k, books in s["data"].items():
            for b, v in books.items():
                merged.setdefault(frozenset(k.split("|")), {}).setdefault(b, v)
    return merged


def attach(g, merged):
    """c['books'] = {book: win %} from the extra feed (info only)."""
    books = merged.get(frozenset((g["away"], g["home"]))) or {}
    for side in ("away", "home"):
        c = g["teams"][side]
        c["books"] = {b: v.get(c["team"]) for b, v in books.items() if v.get(c["team"]) is not None} or None
