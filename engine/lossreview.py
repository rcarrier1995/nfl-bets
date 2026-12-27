"""Weekly loss check (Rick 2026-12-01: "11 wins and 5 losses is not as good as I want", "do that every week",
"compare for the week and then for this year only, not prior years").

After each week's last game:
  1. The week: picks W-L next to the wins the prices expected (sum of the pick's fair).
  2. Each loss: which pre-game flags it had (division game, low total, road, short rest, new QB on either side).
  3. This season only: favorites' record with each flag that showed up in the losses, next to what their
     prices expected. A flag is only called a pattern when 20+ games this season run 2+ standard errors
     under the prices. Info only: nothing here changes a price (any change needs a backtest and Rick's OK).
Everything comes from saved grades and the nflverse schedule file; nothing is invented.
"""
import math

from . import config as C
from . import model as M

LOW_TOTAL = 38.0
MIN_N = 20      # games this season with the flag before it can be called a pattern
Z_FLAG = -2.0   # wins this far under the prices' expectation

FLAG_NAMES = {"div": "division game", "lowTotal": "low total", "road": "on the road", "shortRest": "short rest",
              "newQB": "own QB change", "oppNewQB": "opponent QB change"}


def _season_rows(g, season, through_week):
    """Finished games this season (playoffs in, preseason out) up to `through_week`, oldest first."""
    s = g[(g.season == season) & (g.game_type != "PRE") & g.result.notna() & (g.week <= through_week)]
    return s.sort_values(["gameday", "gametime"], na_position="first") if "gametime" in s else s.sort_values("gameday")


def _sides(s):
    """One dict per game: the spread favorite's side, its fair (same formula the app uses), win, and flags."""
    last_qb, out = {}, []
    for r in s.itertuples():
        h, a = C.espn_abbr(r.home_team), C.espn_abbr(r.away_team)
        qb = {h: r.home_qb_name, a: r.away_qb_name}
        new = {t: (t in last_qb and isinstance(qb[t], str) and qb[t] != last_qb[t]) for t in (h, a)}
        for t in (h, a):
            if isinstance(qb[t], str):
                last_qb[t] = qb[t]
        rest = {h: r.home_rest, a: r.away_rest}
        neutral = getattr(r, "location", "Home") == "Neutral"
        sl = r.spread_line
        res = r.result
        for t, opp in ((h, a), (a, h)):
            flags = {"div": getattr(r, "div_game", 0) == 1,
                     "lowTotal": r.total_line == r.total_line and r.total_line <= LOW_TOTAL,
                     "road": t == a and not neutral,
                     "shortRest": rest[t] == rest[t] and rest[opp] == rest[opp] and rest[t] < rest[opp],
                     "newQB": new[t], "oppNewQB": new[opp]}
            pts = (sl if t == h else -sl) if sl == sl else None
            fair = M.fair_pair(float(pts))[0] / 100 if pts is not None else None
            won = None if res == 0 else ((res > 0) == (t == h))
            out.append({"season": r.season, "week": int(r.week), "team": t, "opp": opp, "pts": pts,
                        "fair": fair, "won": won, "flags": flags})
    return out


def season_flag(sides, flag):
    """This season's favorites (by the line) with `flag`: W-L, expected wins, z."""
    d = [x for x in sides if x["pts"] is not None and x["pts"] > 0 and x["won"] is not None and x["flags"][flag]]
    if not d:
        return None
    w = sum(1 for x in d if x["won"])
    e = sum(x["fair"] for x in d)
    v = sum(x["fair"] * (1 - x["fair"]) for x in d)
    z = (w - e) / math.sqrt(v) if v else 0.0
    return {"n": len(d), "won": w, "lost": len(d) - w, "exp": round(e, 1), "z": round(z, 2),
            "pattern": len(d) >= MIN_N and z <= Z_FLAG}


def review(L, season, week, games):
    """games = nflverse games DataFrame. Returns {"lines": [...], ...} or None if the week isn't graded."""
    recs = [r for r in (L.get("graded") or {}).values()
            if r.get("season") == season and r.get("week") == week and not r.get("tie") and r.get("pickFair") is not None]
    if not recs:
        return None
    won = sum(1 for r in recs if r.get("right"))
    exp = sum(r["pickFair"] for r in recs) / 100
    lost = len(recs) - won
    sides = _sides(_season_rows(games, season, week))
    by = {(x["week"], x["team"]): x for x in sides}
    losses = []
    for r in sorted((r for r in recs if not r.get("right")), key=lambda r: r.get("kickoff") or ""):
        x = by.get((week, r["pick"]))
        fl = [k for k, v in (x["flags"].items() if x else []) if v]
        losses.append({"team": r["pick"], "opp": r["home"] if r["pick"] == r["away"] else r["away"],
                       "fair": r["pickFair"], "final": r.get("final"), "flags": fl})
    counts = {}
    for lo in losses:
        for f in lo["flags"]:
            counts[f] = counts.get(f, 0) + 1
    seasonal = {f: season_flag(sides, f) for f in counts}
    diff = won - exp
    lines = [f"Loss check: {won}-{lost}; prices expected {exp:.1f} wins, so "
             + ("on track." if abs(diff) < 1.5 else "better than expected." if diff > 0 else "worse than expected.")]
    if losses:
        lines.append("Losses: " + "; ".join(
            f"{lo['team']} ({round(lo['fair'])}%)" + (f": {', '.join(FLAG_NAMES[f] for f in lo['flags'])}" if lo["flags"] else "")
            for lo in losses) + ".")
    pats = [f for f, s in seasonal.items() if s and s["pattern"]]
    top = max(counts, key=lambda f: (counts[f], -(seasonal[f] or {}).get("z", 0)), default=None)
    if pats:
        f = min(pats, key=lambda f: seasonal[f]["z"])
        s = seasonal[f]
        lines.append(f"Pattern: favorites in a {FLAG_NAMES[f]} are {s['won']}-{s['lost']} this season vs "
                     f"{s['exp']:.0f} wins expected. Worth a test; no price change without your OK.")
    elif top and counts[top] >= 2 and seasonal.get(top):
        s = seasonal[top]
        lines.append(f"Most common: {FLAG_NAMES[top]} ({counts[top]} of {len(losses)} losses). This season those "
                     f"favorites are {s['won']}-{s['lost']} vs {s['exp']:.0f} expected, too close to call a pattern.")
    else:
        lines.append("No shared warning sign in the losses.")
    return {"won": won, "lost": lost, "expected": round(exp, 1), "losses": losses,
            "season": {f: s for f, s in seasonal.items() if s}, "lines": lines}


def attach(L, season, week, games=None):
    """Store the check on that week's review as lossCheck (once). Returns it or None."""
    item = next((w for w in L.get("weekly") or [] if w.get("season") == season and w.get("week") == week), None)
    if item is None or item.get("review") is None or item["review"].get("lossCheck"):
        return None
    if games is None:
        import pandas as pd
        from .fetch import nflverse_csv
        path = nflverse_csv("schedules", "games.csv")
        if not path:
            return None
        from . import qbstart
        games = qbstart.fix_from_stats(pd.read_csv(path))
    rv = review(L, season, week, games)
    if rv:
        item["review"]["lossCheck"] = rv
    return rv


if __name__ == "__main__":   # python -m engine.lossreview 2026 12 -> print a week's loss check (no save)
    import json
    import sys
    from . import learning as LR
    print(json.dumps(review(LR.load(), int(sys.argv[1]), int(sys.argv[2]),
                            __import__("pandas").read_csv(sys.argv[3])), indent=1))
