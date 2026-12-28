"""Strongest picks (Rick 2026-12-27, "get the win % better and stronger"): games where the Edge (no odds) and Predictions
(sportsbook line + QB tracking) pick the same team and BOTH give it MIN% or more.

  python -m engine.both_study [data_dir]     (data: python -m engine.edge_fit --download, about 1 minute)

Walk-forward: every season is picked with Edge weights learned from earlier seasons only. Predictions is rebuilt from the
closing spread and the QB nudge. Writes state/both_study.json, shown on the track record page and marked as a test there.
Mixing the two chances into one number was tested the same day and not used: its gain came only from Edge factors that had
been chosen on 2024-26, and was gone with the original factors. Info only: never changes a pick, grade or price.

Also here: Edge picks at EDGE_MIN% or more (Rick 2026-12-27, "get our picks up to 75%"). No way was found to win 75% of ALL
games (betting favorites win about 67%), but these win about 75%. Shown in the Edge tab; the group itself uses no odds."""
import os
import sys

from . import config as C
from .fetch import iso, load_json, save_json

FILE = os.path.join(C.STATE, "both_study.json")
MIN = 70                      # percent, for both
EDGE_MIN = 65                 # percent: Edge picks this sure (after rounding) won about 3 in 4, on about half of all games
EDGE_RULE_AT = "2026-12-28T00:00Z"
RULE_AT = "2026-12-27T20:00Z"   # when the rule was set: later games are the clean test
FIRST = 2018


def both(edge_pick, edge_chance, pred_pick, pred_chance):
    """True when both pick the same team and both are at least MIN% sure."""
    return edge_pick is not None and edge_pick == pred_pick and None not in (edge_chance, pred_chance) \
        and min(edge_chance, pred_chance) >= MIN


def edge_tested(s):
    return {k: sum(t[k] for t in s.get("edge") or []) for k in ("w", "l", "games")}


def for_board(board):
    """g["both"] = the team when a game is a strongest pick (from the Edge and Predictions already on the board)."""
    for g in (board.get("games") or []) + (board.get("nextWeek") or []):
        sc = (g.get("edge") or {}).get("score") or {}
        fair = {c.get("team"): c.get("fair") for c in (g.get("teams") or {}).values()}
        g.pop("both", None)
        if len(sc) != 2 or len(fair) != 2 or None in fair.values():
            continue
        a, b = max(sc, key=sc.get), max(fair, key=fair.get)
        if both(a, sc[a], b, fair[b]):
            g["both"] = a
    s = load_json(FILE, {}) or {}
    rec = ((load_json(os.path.join(C.DOCS_DATA, "record.json"), {}) or {}).get("strongest") or {}).get("all")
    board["bothInfo"] = {"min": MIN, "record": rec, "edgeMin": EDGE_MIN, "edgeTested": edge_tested(s),
                         "tested": {k: sum(t[k] for t in s.get("periods") or []) for k in ("w", "l")}}


def chances(R, exact=False):
    """Home win % from the Edge and from Predictions for every finished game with a spread, FIRST season on.
    exact: the unrounded chance, the one the letter grade comes from."""
    import numpy as np
    from . import edge as E, edge_fit as F, model as M
    cal = (load_json(E.MODEL, {}) or {}).get("backtest", {}).get("calib")
    out = []
    for y in range(FIRST, int(R.season.max()) + 1):
        W = {**F.fit(R, y - 1), "backtest": {"calib": cal}}
        for r in R[(R.season == y) & R.spread.notna() & (R.result != 0)].to_dict("records"):
            e = E.game_edge({"home": r["hteam"], "away": r["ateam"]}, {}, W, y, f=r)
            ng = float(np.clip(C.NGS_PTS_TTT * r["ngs_ttt"] + C.NGS_PTS_AGGR * r["ngs_aggr"], -C.NGS_PTS_CAP, C.NGS_PTS_CAP))
            home = e["score"][r["hteam"]] if not exact else e["chance"] if e["pick"] == r["hteam"] else 100 - e["chance"]
            out.append((y, home, M.fair_pair(r["spread"] + ng)[0], r["result"] > 0))
    return out


def summarize(rows):
    last = max(r[0] for r in rows)
    res = []
    for label, a, b in ((str(last), last, last), (f"{last - 2}–{last - 1}", last - 2, last - 1), (f"{FIRST}–{last - 3}", FIRST, last - 3)):
        t = {"label": label, "w": 0, "l": 0, "games": 0, "restW": 0, "restL": 0}
        for y, e, p, home in rows:
            if not a <= y <= b:
                continue
            t["games"] += 1
            side = lambda x: ("H", x) if x >= 50 else ("A", 100 - x)
            ok = (p >= 50) == home
            t[("w" if ok else "l") if both(*side(e), *side(p)) else ("restW" if ok else "restL")] += 1
        res.append(t)
    return res


def edge_only(rows):
    """Every Edge pick at EDGE_MIN% or more, no odds involved: record by period."""
    last = max(r[0] for r in rows)
    res = []
    for a, b in ((last, last), (last - 2, last - 1), (FIRST, last - 3)):
        x = [(max(e, 100 - e), (e >= 50) == home) for y, e, _, home in rows if a <= y <= b]
        k = [ok for c, ok in x if c >= EDGE_MIN]
        res.append({"label": str(a) if a == b else f"{a}–{b}", "w": sum(k), "l": len(k) - sum(k), "games": len(x)})
    return res


def main(D):
    from . import edge_fit as F
    R, _ = F.rows(*F.load(D))
    c = chances(R)
    s = {"at": iso(), "min": MIN, "ruleAt": RULE_AT, "periods": summarize(c), "edgeMin": EDGE_MIN, "edge": edge_only(c)}
    save_json(FILE, s)
    return s


if __name__ == "__main__":
    print(main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(C.CACHE, "edgefit")))
