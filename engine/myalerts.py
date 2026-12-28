"""Rick's own alerts (2026-12-15): price alerts he sets in the app, pick-flip pushes, and starred teams.

- Price alert: "ping me if KC drops under 70c". Checked every loop run on the Kalshi price the app shows.
  One push, then the alert is marked fired (the app shows it; Rick can set it again).
- Pick flip: before kickoff, a push when a game's pick changes side, or its grade letter changes, in
  Predictions (fair from the line) or the Edge (no odds). Grade changes need the chance to move 3+ pts since the
  last push so a pick sitting on a grade line doesn't buzz back and forth. The reason comes from the game's
  change list (injuries, line, weather).
- Starred teams: with "alerts only for my teams" on, any push that names teams but none of the starred ones is
  skipped (push.send asks allowed()).
Only the owner's sync code (config.json "alertCode") counts: the app is shared, alerts reach only Rick's phone.
"""
import os
import re

from . import config as C
from .fetch import load_json, save_json, iso

TEAMS = {"ARI", "ATL", "BAL", "BUF", "CAR", "CHI", "CIN", "CLE", "DAL", "DEN", "DET", "GB", "HOU", "IND", "JAX", "KC",
         "LAC", "LAR", "LV", "MIA", "MIN", "NE", "NO", "NYG", "NYJ", "PHI", "PIT", "SEA", "SF", "TB", "TEN", "WSH",
         "WAS", "LA", "JAC"}
ALIAS = {"WAS": "WSH", "LA": "LAR", "JAC": "JAX"}
GRADES = [(85, "A+"), (75, "A"), (60, "B"), (45, "C"), (0, "F")]
FLIP_MOVE = 3.0       # pts the chance must move since the last push before a grade change buzzes


def _sync_dir():
    return os.path.join(C.ROOT, "docs", "data", "sync")


def owner_store():
    code = (C._cfg().get("alertCode") or "").strip()
    if not re.match(r"^[A-Z0-9]{8}$", code):
        return None, None
    p = os.path.join(_sync_dir(), f"{code}.json")
    return p, (load_json(p, {}) or {})


def grade(p):
    return next(g for lo, g in GRADES if p >= lo) if p is not None else None


def teams_in(text):
    return {ALIAS.get(t, t) for t in re.findall(r"\b[A-Z]{2,3}\b", text or "") if t in TEAMS}


def allowed(title, body, _store=None):
    """False only when 'alerts only for my teams' is on and the push names teams, none of them starred."""
    try:
        st = _store if _store is not None else owner_store()[1]
        pr = (st or {}).get("prefs") or {}
        stars = set(pr.get("stars") or [])
        if not pr.get("starsOnly") or not stars:
            return True
        named = teams_in(f"{title}\n{body}")
        return not named or bool(named & stars)
    except Exception:
        return True


def _prices(board):
    """team -> (price, state) from this week's and next week's calls; never a stale price."""
    out = {}
    for c in (board.get("calls") or []):
        if c.get("price") is None or c.get("priceStale") or c.get("state") == "post":
            continue
        out.setdefault(c["team"], (float(c["price"]), c.get("state"), c.get("opp"), c.get("side")))
    for g in board.get("nextWeek") or []:
        for side in ("away", "home"):
            c = (g.get("teams") or {}).get(side) or {}
            if c.get("price") is not None and c.get("team") and not c.get("priceStale"):
                out.setdefault(c["team"], (float(c["price"]), "pre", c.get("opp"), side))
    return out


def price_alerts(board, now, send):
    path, st = owner_store()
    al = (st or {}).get("alerts") or {}
    if not al:
        return 0
    px = _prices(board)
    n = 0
    for aid, a in al.items():
        if a.get("fired"):
            continue
        p = px.get(a.get("team"))
        if not p or p[0] > float(a["below"]):
            continue
        price, state, opp, side = p
        mu = f"{a['team']} @ {opp}" if side == "away" else f"{opp} @ {a['team']}" if opp else a["team"]
        ok = send(f"Price alert: {a['team']} {price:.0f}c",
                  f"{mu}: {a['team']} is {price:.0f}c{' (live)' if state == 'in' else ''}, under your {a['below']:.0f}c alert. "
                  f"Check the price in Robinhood.", tags="bell", priority="high", always=True)
        if ok:
            a["fired"] = {"at": iso(now), "price": round(price, 1)}
            n += 1
    if n:
        st["at"] = iso(now)
        save_json(path, st, compact=True)
    return n


def _picks(board):
    """game id -> {"pred": (team, chance), "edge": (team, chance)} for this week's games not started yet.
    Never next week's (Rick 2026-12-27: no next-week games unless he goes looking for them)."""
    out = {}
    for g in board.get("games") or []:
        if g.get("state") != "pre" or not g.get("id") or (g.get("startCheck") or {}).get("hold"):
            continue
        x = {}
        t = g.get("teams") or {}
        a, h = t.get("away") or {}, t.get("home") or {}
        if a.get("fair") is not None and h.get("fair") is not None:
            best = a if a["fair"] >= h["fair"] else h
            x["pred"] = (best["team"], round(float(best["fair"]), 1))
        e = g.get("edge") or {}
        if e.get("pick") and e.get("chance") is not None:
            x["edge"] = (e["pick"], round(float(e["chance"]), 1))
        if x:
            x["mu"] = f"{g.get('away')} @ {g.get('home')}"
            x["why"] = [str(c) for c in (g.get("changes") or []) if " now " in str(c) or "QB" in str(c)][-2:]
            out[str(g["id"])] = x
    return out


FLIP_VER = 3      # raise it when a fix (not news) changes the numbers, so nobody gets a burst of "pick change" pushes


def flip_alerts(board, rs, now, send):
    """One push per real change; the first run only remembers the picks."""
    if rs.get("flipVer") != FLIP_VER:      # a repair moved the numbers, not the news: remember the new picks quietly
        rs["flipSeen"], rs["flipVer"] = {}, FLIP_VER
    seen = rs.setdefault("flipSeen", {})
    cur = _picks(board)
    n = 0
    for gid, x in cur.items():
        old = seen.get(gid) or {}
        for k, label in (("pred", "Predictions"), ("edge", "Edge")):
            if k not in x:
                continue
            team, ch = x[k]
            if k not in old:
                old[k] = [team, ch]
                continue
            ot, oc = old[k]
            msg = None
            if team != ot and ch >= 52:
                msg = f"{label} pick flipped: now {team} {ch:.0f}% {grade(ch)} (was {ot} {oc:.0f}% {grade(oc)})"
            elif team == ot and grade(ch) != grade(oc) and abs(ch - oc) >= FLIP_MOVE:
                msg = f"{label}: {team} now {grade(ch)} {ch:.0f}% (was {grade(oc)} {oc:.0f}%)"
            if not msg:
                continue
            why = "; ".join(x["why"]) if x["why"] else "new numbers since the last check"
            if send(f"Pick change: {x['mu']}", f"{msg}\nWhy: {why}", tags="arrows_counterclockwise"):
                n += 1
            old[k] = [team, ch]
        seen[gid] = old
    held = {str(g.get("id")) for g in board.get("games") or [] if g.get("state") == "pre"}      # on hold: keep, compare later
    for gid in [g for g in seen if g not in cur and g not in held]:      # started or gone: forget
        seen.pop(gid, None)
    return n
