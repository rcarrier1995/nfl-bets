"""Game-day inactives for the Edge (Rick 2026-12-10: "make sure injuries and last-minute scratches always get added").

Teams post their inactive list about 90 minutes before kickoff. ESPN's free game roster marks those players
didNotPlay before the game starts. From ~2 hours before kickoff, every run reads that roster for each game and
saves the inactive players (state/inactives.json). The Edge then counts every inactive starter as Out (QB out,
WR/CB out, defense banged up, starters out), including players who were never on the injury report (late
scratches) and Questionable players who were ruled out. Backtest 2015-26 (research/edge-no-odds): picks 2026
66.7 -> 68.2%, 2024-25 67.3 -> 68.0%. Edge tab only: Predictions / Sports Book keep the injury report.
Nothing is invented: before the list is posted, or if ESPN has none, nothing is added.
ESPN fills the roster in advance with a copy of the team's LAST game and later adds today's inactives without
clearing the old ones (seen 2026-12-27: last week's QBs shown as today's "late scratches"). So a player who was
also marked in the team's last game is not taken from here; if he is hurt, the injury report has him.
"""
import os
from datetime import datetime, timezone
from . import config as C
from .fetch import _get, load_json, save_json, iso

FILE = os.path.join(C.STATE, "inactives.json")
CORE = "https://sports.core.api.espn.com/v2/sports/football/leagues/nfl/events/{e}/competitions/{e}/competitors"
WINDOW_MIN = 120
SCHED = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/{t}/schedule?season={y}"
VERSION = 2      # saved lists from before the last-game check are read again


def _https(u):
    return u.replace("http://", "https://")


def last_marked(team_id, season):
    """ESPN ids marked didNotPlay in the team's last finished game (empty set before its first game)."""
    ev = [e["id"] for e in _get(SCHED.format(t=team_id, y=season)).get("events") or []
          if (((e.get("competitions") or [{}])[0].get("status") or {}).get("type") or {}).get("completed")]
    if not ev:
        return []
    r = _get(_https(CORE.format(e=ev[-1]) + f"/{team_id}/roster"))
    return [str(x.get("playerId")) for x in r.get("entries") or [] if x.get("didNotPlay")]


def fetch_game(gid, home, away, names, season, prev):
    """{team: [{"player", "pos"}]} of players newly marked didNotPlay on ESPN's game roster, or None if not posted.
    prev: {team: ids marked in its last game}, filled here once per game."""
    comp = _get(CORE.format(e=gid))
    out, any_ = {}, False
    for it in comp.get("items") or []:
        c = _get(_https(it["$ref"]))
        team = home if c.get("homeAway") == "home" else away
        r = _get(_https(CORE.format(e=gid) + f"/{c.get('id')}/roster"))
        if team not in prev:
            prev[team] = last_marked(c.get("id"), season)
        lst = []
        for x in r.get("entries") or []:
            if not x.get("didNotPlay"):
                continue
            pid = str(x.get("playerId"))
            if pid in prev[team]:
                continue
            if pid not in names:
                a = _get(_https(x["athlete"]["$ref"]))
                names[pid] = {"player": a.get("fullName") or a.get("displayName") or x.get("displayName"),
                              "pos": (a.get("position") or {}).get("abbreviation") or ""}
            lst.append(names[pid])
        out[team] = lst
        any_ = any_ or bool(lst)
    return out if any_ else None


def run(board, now=None):
    """Fetch inactives for pregame games within 2 hours of kickoff; attach g["inactives"] to every game we have."""
    now = now or datetime.now(timezone.utc)
    st = load_json(FILE, {}) or {}
    games, names = st.setdefault("games", {}), st.setdefault("names", {})
    changed = False
    for g in board.get("games") or []:
        gid = str(g.get("id"))
        try:
            ko = datetime.fromisoformat(str(g.get("kickoff")).replace("Z", "+00:00"))
        except Exception:
            continue
        mins = (ko - now).total_seconds() / 60
        if g.get("state") == "pre" and gid in games and games[gid].get("v") != VERSION:
            del games[gid]; changed = True
        if g.get("state") == "pre" and -5 <= mins <= WINDOW_MIN:
            prev = st.setdefault("prev", {}).setdefault(gid, {})
            try:
                got = fetch_game(gid, g.get("home"), g.get("away"), names, board.get("season"), prev)
            except Exception as e:   # never break the board
                print("inactives failed:", g.get("short"), e)
                got = None
            if got and got != (games.get(gid) or {}).get("teams"):
                games[gid] = {"at": iso(), "v": VERSION, "teams": got, "kickoff": g.get("kickoff")}
                changed = True
        if gid in games:
            g["inactives"] = games[gid]["teams"]
    # keep two weeks
    for k in [k for k, v in games.items() if (now - datetime.fromisoformat(str(v.get("kickoff")).replace("Z", "+00:00"))).days > 14]:
        del games[k]; changed = True
    now_ids = {str(g.get("id")) for g in board.get("games") or [] if g.get("state") == "pre"}
    st["prev"] = {k: v for k, v in (st.get("prev") or {}).items() if k in now_ids}
    if changed:
        save_json(FILE, st)
    return st


def merged_injuries(g, tables=None):
    """The game's injury list with inactive players added as Out: Questionable -> Out, not listed -> Out
    marked "scratch". Starter flags come from the same depth tables the injury list uses."""
    inj = [dict(i) for i in g.get("injuries") or []]
    ina = g.get("inactives") or {}
    if not ina:
        return inj
    from .stats import abbrev, full_key, starter_of
    if tables is None:
        from .stats import load_tables
        tables = load_tables() or {}
    by = {full_key(i.get("team"), i.get("player")): i for i in inj}
    for team, lst in ina.items():
        for p in lst:
            ab = abbrev(p.get("player") or "")
            cur = by.get(full_key(team, p.get("player")))
            if cur:
                if cur.get("status") not in ("Out", "Doubtful"):
                    cur["status"] = "Out"; cur["inactive"] = True
                continue
            pos = C.POS_GROUP.get(p.get("pos") or "", p.get("pos") or "")
            row = {"team": team, "player": p.get("player"), "short": ab, "pos": pos, "status": "Out",
                   "starter": starter_of(tables, team, p.get("player"), ab) is not None, "inactive": True, "scratch": True}
            inj.append(row); by[full_key(team, p.get("player"))] = row
    return inj
