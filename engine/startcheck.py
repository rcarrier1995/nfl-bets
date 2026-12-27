"""Are the starters right? (Rick 2026-12-27: "check everyone to be sure at 11am every Sunday and 1 hour before all games",
"you need rules in place and fixes that will not fail".)

Every run checks every game that hasn't kicked off. The two official check times (11 AM Central on Sundays, and an hour
before each kickoff) are stamped on the game and buzz the phone once if something doesn't match, once when it's fixed.

Hold (calls off until fixed): no starting QB known, the starting QB is ruled out, or the injury list is missing or old.
Warn (shown on the card): the official inactive list is late, the injury list may be cut off, the depth chart is old or
  thin, or the fill-in is out too.

Sources: ESPN's league injury list, ESPN's game-day roster (official inactives), the depth chart plus snap counts, and
once on each game day Sleeper's free player list as a second opinion that isn't ESPN. Where it differs
the card shows a warning (SECOND_ON); if it can't be reached the check runs on the rest. Every rule here comes from
something that really went wrong on 2026-12-27.
"""
import os
from collections import Counter
from datetime import datetime, timedelta, timezone

from . import config as C
from . import sources as SRC
from .fetch import HEALTH, _get, iso, load_json, save_json
from .stats import full_key, starter_of

FILE = os.path.join(C.STATE, "startcheck.json")
SECOND = SRC.url("sleeper")      # free, no key; they ask for at most one call a day
SUNDAY_AT = 11 * 60                 # 11 AM Central
PRE_MIN = 65                        # "an hour before": runs are 6-10 min apart, so the first one inside 65 min
LIST_DUE_MIN = 75                   # official inactives come out 90 min before kickoff
LIST_CAP = 25                       # ESPN's league list holds this many rows a team
FEED_OLD_MIN = 60
CHART_OLD_DAYS = 3
MIN_STARTERS = 20                   # 22 spots a team, less a few shared names
SECOND_FRESH_H = 6
SECOND_TRIES = 3                    # a day, when it fails
SECOND_ON = True                    # on since 2026-12-27: first live read agreed on all 20 QBs and every starter out. False = only log "diff"
OUT = ("Out", "Doubtful")
GONE2 = ("Out", "Doubtful", "IR", "PUP", "Sus", "NA", "COV", "DNR")


def _dt(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def second_source(raw):
    """Sleeper's player list -> {team: {"qb": first healthy QB, "out": {full_key: status}, "in": [full_key]}}."""
    out = {}
    for p in (raw or {}).values():
        if not isinstance(p, dict) or not p.get("team"):
            continue
        t = C.espn_abbr(p["team"])
        name = p.get("full_name") or f'{p.get("first_name") or ""} {p.get("last_name") or ""}'.strip()
        r = out.setdefault(t, {"qbs": [], "out": {}, "in": []})
        st = p.get("injury_status") or ""
        if st in GONE2:
            r["out"][full_key(t, name)] = st
        elif p.get("depth_chart_order") is not None:
            r["in"].append(full_key(t, name))
            if p.get("position") == "QB":
                r["qbs"].append((p["depth_chart_order"], name))
    return {t: {"qb": min(r["qbs"])[1] if r["qbs"] else None, "out": r["out"], "in": sorted(r["in"])} for t, r in out.items()}


def feed_issues(league, health, now, teams):
    """{team or '*': reason} for a missing, old or possibly cut-off injury list."""
    if not league:
        return {"*": "injury list missing"}
    h = _dt((health or {}).get("lastOk"))
    if (health or {}).get("ok") is False and (h is None or now - h > timedelta(minutes=FEED_OLD_MIN)):
        return {"*": "injury list is old"}
    out = {}
    for t in teams:
        rows = league.get(t)
        if not rows:
            out[t] = f"no injury list for {t}"
        elif len(rows) >= LIST_CAP:
            d = [x for x in (_dt(r.get("date")) for r in rows) if x]
            if d and now - min(d) < timedelta(days=4):      # the oldest row kept is this new: this week's injuries may be cut
                out[t] = f"{t} injury list may be cut off"
    return out


def second_diff(g, tables, second):
    """Where the second source disagrees with the app: the starting QB, or a starter it has out and we don't."""
    diff = []
    for t in (g.get("away"), g.get("home")):
        s = (second or {}).get(t) or {}
        out = {full_key(t, i.get("player")) for i in g.get("injuries") or [] if i.get("team") == t and i.get("status") in OUT}
        out |= {full_key(t, p.get("player")) for p in (g.get("inactives") or {}).get(t) or []}
        qb = ((g.get("qbStart") or {}).get(t) or (g.get("qbs") or {}).get(t) or {}).get("qb")
        if qb and s.get("qb") and full_key(t, s["qb"]) != full_key(t, qb):
            diff.append(f"{t} QB: ESPN says {qb}, second source says {s['qb']}")
        for k, st in (s.get("out") or {}).items():
            e = ((tables or {}).get("starters") or {}).get(k)
            if e and st in OUT and k not in out and e.get("pos") != "ST":
                diff.append(f"{t} {e['pos']} {e['starter']}: second source says {st.lower()}")
    return diff


def check_game(g, tables, feeds, now):
    """(hold reasons, warnings) for one game that hasn't started, from ESPN's lists and the depth chart."""
    hold, warn = [], []
    ko = _dt(g.get("kickoff"))
    mins = (ko - now).total_seconds() / 60 if ko else 1e9
    inj = g.get("injuries") or []
    ina = g.get("inactives") or {}
    fills = (g.get("edge") or {}).get("fill") or []
    starters = Counter(k.split("|")[0] for k in (tables or {}).get("backup_map") or {})
    asof = max((e.get("asOf") or "" for e in ((tables or {}).get("backup_map") or {}).values()), default="")
    if "*" in feeds:
        hold.append(feeds["*"])
    if not asof or not _dt(asof) or now - _dt(asof) > timedelta(days=CHART_OLD_DAYS):
        warn.append("depth charts are old")
    for t in (g.get("away"), g.get("home")):
        out = {full_key(t, i.get("player")) for i in inj if i.get("team") == t and i.get("status") in OUT}
        out |= {full_key(t, p.get("player")) for p in ina.get(t) or []}
        qb = ((g.get("qbStart") or {}).get(t) or (g.get("qbs") or {}).get(t) or {}).get("qb")
        shown = ((g.get("qbs") or {}).get(t) or {}).get("qb")
        if not qb:
            hold.append(f"{t} starting QB unknown")
        elif full_key(t, qb) in out:
            hold.append(f"{t} QB {qb} is ruled out")
        elif shown and full_key(t, shown) != full_key(t, qb):
            hold.append(f"{t} QB: the card says {shown}, the depth chart says {qb}")
        used = (g.get("priceQB") or {}).get(t)      # a change shows here for one run, until the next prices
        if qb and used and full_key(t, used) != full_key(t, qb):
            warn.append(f"{t} QB: Predictions still uses {used}, the Edge uses {qb}")
        if t in feeds:
            warn.append(feeds[t])
        if starters and starters[t] < MIN_STARTERS:
            warn.append(f"{t} depth chart is incomplete")
        if mins <= LIST_DUE_MIN and not ina.get(t) and not any(i.get("detail") == "Coach's Decision" for i in inj if i.get("team") == t):
            warn.append(f"{t} official inactive list not in yet")
        for x in fills:
            if x.get("team") == t and x.get("in") and full_key(t, x["in"]) in out:
                warn.append(f"{t} fill-in {x['in']} is out too")
        for i in inj:      # the same man must be a starter in every tab
            if i.get("team") == t and i.get("status") in OUT and bool(i.get("starter")) != (starter_of(tables, t, i.get("player"), i.get("short")) is not None):
                warn.append(f"{t} {i.get('player')}: starter lists disagree")
    return hold, warn


def slot(g, now, ct):
    """'11 AM' / '1 hour before' when one of the official checks is due for this game, else None."""
    ko = _dt(g.get("kickoff"))
    if not ko or g.get("state") != "pre":
        return None
    if timedelta(0) <= ko - now <= timedelta(minutes=PRE_MIN):
        return "1 hour before"
    t, k = ct(now), ct(ko)
    return "11 AM" if t.weekday() == 6 and t.hour * 60 + t.minute >= SUNDAY_AT and k.date() == t.date() else None


def run(board, tables, league, now, ct, get=_get):
    """Attach g["startCheck"] to this week's unplayed games and save the holds for engine/sanity.py. Returns [(game, reasons)]
    for the phone: only at the official check times."""
    st = load_json(FILE, {}) or {}
    pre = [g for g in board.get("games") or [] if g.get("state") == "pre"]
    due = {g["id"]: s for g in pre if (s := slot(g, now, ct))}
    today = ct(now).strftime("%Y-%m-%d")
    tries = st.get("tries") if (st.get("tries") or [None])[0] == today else [today, 0]
    if due and st.get("secondDay") != today and tries[1] < SECOND_TRIES:
        st["tries"] = [today, tries[1] + 1]
        try:
            st["second"], st["secondAt"] = second_source(get(SECOND)), iso(now)
            st["secondOk"] = len(st["second"]) >= 32
            st["secondDay"] = today      # they ask for one call a day; a failed call is tried again next run
        except Exception as e:
            print("second source failed:", e)
            st["secondOk"] = False
    at = _dt(st.get("secondAt"))
    second = st.get("second") if st.get("secondOk") and at and now - at < timedelta(hours=SECOND_FRESH_H) else None
    feeds = feed_issues(league, HEALTH.data.get("injuries"), now, [t for g in pre for t in (g.get("away"), g.get("home"))])
    done, holds, alerts = st.setdefault("games", {}), {}, []
    for g in pre:
        gid = str(g["id"])
        try:
            hold, warn = check_game(g, tables, feeds, now)
            diff = second_diff(g, tables, second)
            warn += diff if SECOND_ON else []
        except Exception as e:      # a check that can't run is not a pass
            print("starter check failed:", g.get("short"), e)
            hold, warn, diff = [], ["starter check could not run"], []
        r = done.setdefault(gid, {"kickoff": g.get("kickoff"), "slots": {}})
        r["diff"] = diff
        s = due.get(g["id"])
        if s:
            r["slots"].setdefault(s, iso(now))
        g["startCheck"] = {"ok": not hold and not warn, "hold": hold, "warn": warn, "at": iso(now), "slots": r["slots"],
                           "second": SECOND_ON and second is not None}
        if hold:
            holds[gid] = "; ".join(hold)
        if s:
            alerts.append((g, hold + warn))
    st["holds"], st["at"] = holds, iso(now)
    st["games"] = {k: v for k, v in done.items() if (_dt(v.get("kickoff")) or now) > now - timedelta(days=7)}
    save_json(FILE, st, compact=True)
    n = [g for g in pre if g["startCheck"]["ok"]]
    board["starterCheck"] = {"at": iso(now), "games": len(pre), "ok": len(n), "second": SECOND_ON and second is not None}
    return alerts


def holds(now=None):
    """{gameId: reason} from the last run (engine/sanity.py turns these games' calls off)."""
    st = load_json(FILE, {}) or {}
    now, at = now or datetime.now(timezone.utc), _dt(st.get("at"))
    return st.get("holds") or {} if at and now - at < timedelta(hours=2) else {}
