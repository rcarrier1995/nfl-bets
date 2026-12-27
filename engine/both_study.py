"""Strongest picks (Rick 2026-12-27, "get the win % better and stronger"): games where the Edge (no odds) and Predictions
(sportsbook line + QB tracking) pick the same team and BOTH give it MIN% or more.

  python -m engine.both_study [data_dir]     (data: python -m engine.edge_fit --download, about 1 minute)

Walk-forward: every season is picked with Edge weights learned from earlier seasons only. Predictions is rebuilt from the
closing spread and the QB nudge. Writes state/both_study.json, shown on the track record page and marked as a test there.
Mixing the two chances into one number was tested the same day and not used: its gain came only from Edge factors that had
been chosen on 2024-26, and was gone with the original factors. Info only: never changes a pick, grade or price."""
import os
import sys

from . import config as C
from .fetch import iso, load_json, save_json

FILE = os.path.join(C.STATE, "both_study.json")
MIN = 70                      # percent, for both
RULE_AT = "2026-12-27T20:00Z"   # when the rule was set: later games are the clean test
FIRST = 2018


def both(edge_pick, edge_chance, pred_pick, pred_chance):
    """True when both pick the same team and both are at least MIN% sure."""
    return edge_pick is not None and edge_pick == pred_pick and None not in (edge_chance, pred_chance) \
        and min(edge_chance, pred_chance) >= MIN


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
    board["bothInfo"] = {"min": MIN, "record": rec, "tested": {k: sum(t[k] for t in s.get("periods") or []) for k in ("w", "l")}}


def chances(R):
    """Home win % from the Edge and from Predictions for every finished game with a spread, FIRST season on."""
    import numpy as np
    from . import edge as E, edge_fit as F, model as M
    cal = (load_json(E.MODEL, {}) or {}).get("backtest", {}).get("calib")
    out = []
    for y in range(FIRST, int(R.season.max()) + 1):
        W = {**F.fit(R, y - 1), "backtest": {"calib": cal}}
        for r in R[(R.season == y) & R.spread.notna() & (R.result != 0)].to_dict("records"):
            e = E.game_edge({"home": r["hteam"], "away": r["ateam"]}, {}, W, y, f=r)
            ng = float(np.clip(C.NGS_PTS_TTT * r["ngs_ttt"] + C.NGS_PTS_AGGR * r["ngs_aggr"], -C.NGS_PTS_CAP, C.NGS_PTS_CAP))
            out.append((y, e["score"][r["hteam"]], M.fair_pair(r["spread"] + ng)[0], r["result"] > 0))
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


def main(D):
    from . import edge_fit as F
    R, _ = F.rows(*F.load(D))
    s = {"at": iso(), "min": MIN, "ruleAt": RULE_AT, "periods": summarize(chances(R))}
    save_json(FILE, s)
    return s


if __name__ == "__main__":
    print(main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(C.CACHE, "edgefit")))
