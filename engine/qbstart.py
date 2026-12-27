"""Who starts at QB this week, for every team (Rick 2026-12-27: "make sure QB injuries update the Edge").

ESPN's team depth chart is updated all week. This week's starter = the first QB on it who isn't Out, Doubtful,
suspended, on injured reserve or a game-day inactive. Checked on 2026 (460 team games): 99% right, against 94%
for the depth chart alone. The old source (nflverse's schedule) often still named last week's QB.
No depth chart: nothing is attached and the old order (injury report backup, schedule, last starter) is used.
"""
import os
import re
from datetime import datetime, timezone
from . import config as C
from . import sources as SRC
from .fetch import _get, iso, load_json, save_json, soft_fail

# --- finished games: who really played QB -------------------------------------------------------------------------
def fix_starters(G, plays, names=None):
    """nflverse's schedule file lists the wrong starter in some finished games (about 60 team games 2022-26, checked
    2026-12-27: e.g. Mariota listed for Jayden Daniels, Dalton for Bryce Young), which put wins and losses on the wrong
    QB. A listed QB who never dropped back is replaced by the one who played most.
    plays: {(game_id, team): {player id: plays}}. Games without plays are left alone. Returns a corrected copy."""
    G = G.copy()
    for side in ("home", "away"):
        if f"{side}_qb_id" not in G:
            continue
        ids = G[f"{side}_qb_id"].astype(object).tolist()
        nm = G[f"{side}_qb_name"].astype(object).tolist() if f"{side}_qb_name" in G else None
        for i, k in enumerate(zip(G.game_id, G[f"{side}_team"].map(C.espn_abbr))):
            who = plays.get(k)
            if who and not who.get(ids[i]):
                ids[i] = max(who, key=who.get)
                if nm is not None:
                    nm[i] = (names or {}).get(ids[i], nm[i])
        G[f"{side}_qb_id"] = ids
        if nm is not None:
            G[f"{side}_qb_name"] = nm
    return G


def count_plays(X, team, pid, n=None):
    """{(game_id, team): {player id: plays}} from rows of plays, or of weekly stats with a count column n."""
    g = X.groupby(["game_id", team, pid])
    out = {}
    for (gid, t, p), v in (g.size() if n is None else g[n].sum()).items():
        if v > 0:
            out.setdefault((gid, C.espn_abbr(t)), {})[p] = float(v)
    return out


def fix_from_stats(G, first=2021):
    """fix_starters() with the weekly player stats already on disk (every season found from `first` on)."""
    import pandas as pd
    X = []
    for y in range(first, int(G.season.max()) + 1):
        p = os.path.join(C.CACHE, "nflverse", f"stats_player_week_{y}.csv.gz")
        if os.path.exists(p):
            X.append(pd.read_csv(p, low_memory=False, usecols=["player_id", "player_display_name", "position", "game_id", "team",
                                                                "attempts", "sacks_suffered"]))
    if not X:
        return G
    X = pd.concat(X)
    X = X[X.position == "QB"]
    X = X.assign(n=X.attempts.fillna(0) + X.sacks_suffered.fillna(0))
    return fix_starters(G, count_plays(X, "team", "player_id", "n"), dict(zip(X.player_id, X.player_display_name)))


FILE = os.path.join(C.STATE, "qb_depth.json")
URL = SRC.url("espn_depth")
FRESH_MIN, FRESH_GAMEDAY_MIN = 60, 10     # re-read a team hourly, every run in the 3 hours before its game
KEEP_DAYS = 3                             # an older copy is not trusted
CAN_PLAY = ("", "active", "questionable", "probable", "day-to-day")


def full_key(n):
    """Name without punctuation or Jr/Sr/III, to match players across feeds."""
    s = re.sub(r"[^a-z ]", "", str(n or "").lower()).split()
    return "".join(w for w in s if w not in ("jr", "sr", "ii", "iii", "iv", "v"))


def fetch_team(team):
    """[{name, espn, status}] in depth order."""
    for x in _get(URL.format(t=team.lower())).get("depthchart") or []:
        qb = (x.get("positions") or {}).get("qb")
        if qb and qb.get("athletes"):
            return [{"name": a.get("displayName"), "espn": str(a.get("id")),
                     "status": next((i.get("status") for i in a.get("injuries") or [] if i.get("status")), "") or ""}
                    for a in qb["athletes"] if a.get("displayName")]
    return None


def pick(order, out):
    """First QB in depth order who can play. out: full_key names ruled out elsewhere (injury report, inactives)."""
    for q in order or []:
        if q["status"].lower() in CAN_PLAY and full_key(q["name"]) not in out:
            return q
    return None


def gsis_id(team, q, tables, split):
    """nflverse player id: this season's roster (same ESPN id), else a QB with the same full name. None if unknown."""
    for k, r in ((tables or {}).get("roster") or {}).items():
        if k.startswith(team + "|") and r.get("espn") == q["espn"] and r.get("id"):
            return r["id"]
    k = full_key(q["name"])
    return next((i for i, v in ((split or {}).get("qbs") or {}).items() if full_key(v.get("name")) == k), None)


_SPLIT = {}


def _split():
    p = os.path.join(C.STATE, "qb_split.json")
    try:
        mt = os.path.getmtime(p)
    except OSError:
        mt = None
    if _SPLIT.get("mt", 0) != mt:
        _SPLIT.update(mt=mt, d=load_json(p, {}) or {})
    return _SPLIT["d"]


def starter(st, t, out, tables, now):
    """{qb, id} for one team from the saved depth chart, or None when there is no recent one."""
    x = st.get(t)
    if not x or (now - datetime.fromisoformat(x["at"].replace("Z", "+00:00"))).total_seconds() > KEEP_DAYS * 86400:
        return None
    q = pick(x["qbs"], out)
    return {"qb": q["name"], "id": gsis_id(t, q, tables, _split())} if q else None


def ruled_out(g, t):
    """full_key names this game's injury report or inactive list rules out, plus a healthy QB being rested (engine/rest.py)."""
    from .rest import sitting
    r = sitting(g.get("id"), t)
    return ({full_key(r)} if r else set()) | {full_key(i["player"]) for i in g.get("injuries") or [] if i.get("team") == t and i.get("status") in ("Out", "Doubtful")} \
        | {full_key(p.get("player")) for p in (g.get("inactives") or {}).get(t) or []}


def known(gid, away, home, injuries, tables, now):
    """{team: {qb, id}} while the prices are being built, before run() below: the depth chart and inactive list saved by the
    last run plus the injury report just read. Same rule, so Predictions and the Edge name the same QB."""
    st = load_json(FILE, {}) or {}
    ina = (((load_json(os.path.join(C.STATE, "inactives.json"), {}) or {}).get("games") or {}).get(str(gid)) or {}).get("teams")
    g = {"id": gid, "injuries": injuries, "inactives": ina}
    return {t: q for t in (away, home) if (q := starter(st, t, ruled_out(g, t), tables, now))}


def run(board, tables, now=None):
    """Attach g["qbStart"][team] = {qb, id} to every game not yet started, this week and next."""
    now = now or datetime.now(timezone.utc)
    st = load_json(FILE, {}) or {}
    age = lambda t: (now - datetime.fromisoformat(st[t]["at"].replace("Z", "+00:00"))).total_seconds() / 60 if t in st else 1e9
    changed, tried = False, set()
    week_out = {}      # ruled out in this week's game: still out next week until the depth chart moves him
    for g in (board.get("games") or []) + (board.get("nextWeek") or []):
        g.pop("qbStart", None)
        for i in g.get("injuries") or []:
            if i.get("pos") == "QB" and i.get("status") in ("Out", "Doubtful") and i.get("detail") != "Coach's Decision":
                week_out.setdefault(i["team"], set()).add(full_key(i["player"]))
        if g.get("state") != "pre":
            continue
        try:
            mins = (datetime.fromisoformat(str(g.get("kickoff")).replace("Z", "+00:00")) - now).total_seconds() / 60
        except Exception:
            mins = 1e9
        res = {}
        for t in (g.get("away"), g.get("home")):
            if t not in tried and age(t) >= (FRESH_GAMEDAY_MIN if mins <= 180 else FRESH_MIN) - 1:
                tried.add(t)
                try:
                    order = fetch_team(t)
                except Exception as e:     # keep the last copy
                    soft_fail("depth charts", e)
                    order = None
                if order:
                    st[t] = {"at": iso(now), "qbs": order}
                    changed = True
            q = starter(st, t, week_out.get(t, set()) | ruled_out(g, t), tables, now)
            if q:
                res[t] = q
        if res:
            g["qbStart"] = res
    if changed:
        save_json(FILE, st, compact=True)
    return st
