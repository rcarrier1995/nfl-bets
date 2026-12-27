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
from .fetch import _get, iso, load_json, save_json

FILE = os.path.join(C.STATE, "qb_depth.json")
URL = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/{t}/depthcharts"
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


def run(board, tables, now=None):
    """Attach g["qbStart"][team] = {qb, id} to every game not yet started, this week and next."""
    now = now or datetime.now(timezone.utc)
    st = load_json(FILE, {}) or {}
    split = load_json(os.path.join(C.STATE, "qb_split.json"), {}) or {}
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
                    print("depth chart failed:", t, e)
                    order = None
                if order:
                    st[t] = {"at": iso(now), "qbs": order}
                    changed = True
            if age(t) > KEEP_DAYS * 1440:
                continue
            out = set(week_out.get(t, ()))
            out |= {full_key(i["player"]) for i in g.get("injuries") or [] if i.get("team") == t and i.get("status") in ("Out", "Doubtful")}
            out |= {full_key(p.get("player")) for p in (g.get("inactives") or {}).get(t) or []}
            q = pick(st[t]["qbs"], out)
            if q:
                res[t] = {"qb": q["name"], "id": gsis_id(t, q, tables, split)}
        if res:
            g["qbStart"] = res
    if changed:
        save_json(FILE, st, compact=True)
    return st
