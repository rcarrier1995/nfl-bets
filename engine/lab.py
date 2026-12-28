"""The Test tab (Rick 2026-12-28: "create a new tab for it to truly test it and keep it separate from the edge").

Ideas that were close but did not pass the Edge's own backtest get a real test here: their own picks, saved before every
kickoff, their own record from the day they started. Nothing in this file changes the Edge, Predictions, Playoffs,
combos or alerts. No odds, same as the Edge.

Every version is the Edge plus one or more ideas, with weights learned the same way (engine/edge_fit.py):
  best    the picks this tab shows: the mix that ranked first with this season counting most (WEIGHT)
  five    Rick's rule: last season only fills in until a team has played 5 games, then this season alone
  alt     home games in Denver's thin air (found online)
Merged grades: games the Edge and Predictions BOTH grade A or B on the same team, split by pairing (Rick 2026-12-28: "what
if those got merged?", "can we combine the a and b?"). An A+ counts as an A. This is the only part of the tab that looks at
Predictions, which uses the betting line.
Backtested on every season since 2018 (state/lab_model.json "backtest"). Many versions were tried, so the best ones look
better than they are. Rick's rules (2026-12-28): "eliminate ideas that aren't giving an advantage over edge and prediction"
(ahead() below), "every week try new ideas", "do not repeat the same idea" (state/lab_tried.json has every idea ever tried).

  python -m engine.lab [data_dir]     refit every version (data: python -m engine.edge_fit --download)
To add an idea: check lab_tried.json, give it an input in inputs() + extras() (or its own team numbers like "five"), a line
in IDEAS and in lab_tried.json, refit.
"""
import os
import sys

from . import config as C, edge as E, edgetrack as ET
from .fetch import iso, load_json, save_json, soft_fail

MODEL = os.path.join(C.STATE, "lab_model.json")
FILE = os.path.join(C.STATE, "lab_state.json")
LOG = os.path.join(C.STATE, "lab_log.json")
TRIED = os.path.join(C.STATE, "lab_tried.json")
MAIN = "best"
WEIGHT = {"thisYear": .5, "last2": .35, "older": .15}      # Rick 2026-12-28: "current year carrying the most weight"
A_MIN, B_MIN = 75, 60    # percent: where an A and a B start
IDEAS = (    # id, name, one line, extra inputs, uses the 5-game rule
    ("best", "Best mix", "5-game rule and Denver: the picks shown here", ("alt",), True),
    ("five", "5-game rule", "This season only, once a team has played 5 games", (), True),
    ("alt", "Denver altitude", "Extra home edge in thin air", ("alt",), False),
)
PAIRS = (    # id, name, one line
    ("aa", "A + A", "Both grade it an A"), ("ab", "A + B", "One gives an A, one a B"), ("bb", "B + B", "Both grade it a B"),
    ("both", "All A and B merged", "All three together"),
    ("edge", "Edge alone", "All its A and B picks"), ("pred", "Predictions alone", "All its A and B picks"),
)


# ---------------- the ideas' inputs, shared by the fit and the live board ----------------
def altitude(home, neutral):
    return int(home == "DEN" and not neutral)


# ---------------- fit ----------------
def inputs(D):
    """(Edge rows, 5-game-rule rows, {extra input: values}) for every game since 2015."""
    from . import edge_fit as F
    G, P, sn, inj = F.load(D)
    base, _ = F.rows(G, P, sn, inj, save_base=False)
    rule, _ = F.rows(G, P, sn, inj, blend="rule5", save_base=False)
    assert list(base.game_id) == list(rule.game_id)
    g = G.set_index("game_id")
    ex = {"alt": [altitude(h, g.location[i] == "Neutral") for i, h in zip(base.game_id, base.hteam)]}
    return base, rule, ex


def score(b):
    """One number to rank by: picks right, with this season counting half, the last two 35%, older seasons 15%."""
    return round(sum(w * b[k]["won"] for k, w in WEIGHT.items()), 2)


def ahead(b, *others):
    """Rick 2026-12-28: an idea stays only with more winners than the Edge AND Predictions this season, and no fewer than
    either over the last two."""
    return all(b["thisYear"]["won"] > o["thisYear"]["won"] and b["last2"]["won"] >= o["last2"]["won"] for o in others)


def pairs(edge, pred):
    """Which merged-grade lists a game is on. edge / pred: [pick, chance]. A B from one and a C from the other is on neither."""
    e, p = (x if x and None not in x and x[1] >= B_MIN else None for x in (edge, pred))
    out = [k for k, x in (("edge", e), ("pred", p)) if x]
    if e and p and e[0] == p[0]:
        out += ["both", ("bb", "ab", "aa")[(e[1] >= A_MIN) + (p[1] >= A_MIN)]]
    return out


def pred_study(base):
    """Predictions rebuilt from the closing line on the same games, and the merged grades: won / games per period."""
    from . import both_study as BS
    c = BS.chances(base, exact=True)
    last = max(r[0] for r in c)
    side = lambda x: ["H", x] if x >= 50 else ["A", 100 - x]
    pct = lambda hits: {"won": round(100 * sum(hits) / len(hits), 1) if hits else None, "games": len(hits)}
    pred, merged = {}, {k: {} for k, *_ in PAIRS}
    for b, lo, hi in (("thisYear", last, last), ("last2", last - 2, last - 1), ("older", BS.FIRST, last - 3)):
        n = [(side(e), side(p), "H" if home else "A") for y, e, p, home in c if lo <= y <= hi]
        pred[b] = pct([p[0] == w for _, p, w in n])
        for k in merged:
            merged[k][b] = pct([(p if k == "pred" else e)[0] == w for e, p, w in n if k in pairs(e, p)])
    pred["score"] = score(pred)
    return pred, merged


def fit(D):
    """Weights and walk-forward backtest for every version -> state/lab_model.json."""
    from . import edge_fit as F
    base, rule, ex = inputs(D)
    last = int(base.season.max())
    out = {"fitAt": iso(), "seasons": f"2015-{last}", "games": len(base), "edge": F.backtest(base), "versions": {}}
    out["edge"]["score"] = score(out["edge"])
    out["pred"], out["merged"] = pred_study(base)
    for vid, _, _, add, five in IDEAS:
        R = (rule if five else base).assign(**{k: ex[k] for k in add})
        mf = E.MARGIN_F + list(add)
        out["versions"][vid] = {**F.fit(R, last, mf), "backtest": F.backtest(R, mf=mf)}
        out["versions"][vid]["backtest"]["score"] = score(out["versions"][vid]["backtest"])
    save_json(MODEL, out)
    return out


# ---------------- live ----------------
def build(season):
    """The ideas' own team and player numbers, from the same daily files the Edge uses -> state/lab_state.json."""
    import pandas as pd
    from .fetch import read_csv
    d = os.path.join(C.CACHE, "nflverse")
    at = lambda f: os.path.join(d, f)
    G = read_csv(at("games.csv"))
    G = G[(G.season >= 2014) & (G.season <= season) & (G.game_type != "PRE")]
    pbp = [at(f"play_by_play_{y}.csv.gz") for y in range(2021, season + 1)]
    cols = ["game_id", "season_type", "posteam", "defteam", "epa", "success", "pass", "rush", "sack", "qb_hit", "fumble_lost", "interception",
            "touchdown", "td_team", "wp", "game_seconds_remaining", "yardline_100", "passing_yards", "rushing_yards", "receiving_yards",
            "passer_player_id", "rusher_player_id", "receiver_player_id"]
    P = pd.concat([read_csv(p, usecols=cols) for p in pbp[-2:] if os.path.exists(p)])
    T = E.team_games(G[G.season >= season - 1], P)
    td = E.ToDate(T, (load_json(E.MODEL, {}) or {}).get("LG"), blend="rule5")
    st = {"at": iso(), "season": season, "teams": {t: td.at(t, season, "2100-01-01") for t in sorted(set(T.team))}}
    save_json(FILE, st, compact=True)
    return st


def extras(g):
    """The extra inputs of one game, for engine/edge.py game_edge()."""
    return {"alt": altitude(g.get("home"), g.get("neutral"))}


def for_board(board, games):
    """g["lab"] on every pregame game: the tab's own pick in full, plus each version's pick and chance ("v")."""
    es, st, M = (load_json(f, {}) or {} for f in (E.FILE, FILE, MODEL))
    season = board.get("season")
    if not es.get("teams") or es.get("season") != season or st.get("season") != season or not M.get("versions"):
        return
    from .stats import load_tables
    tables, more, post = load_tables() or {}, extras, (board.get("week") or 0) >= 19
    for g in games:
        if g.get("state") != "pre":
            continue
        try:
            v, main = {}, None
            for vid, _, _, _, five in IDEAS:
                s = {**es, "more": more, "matchup": {}, **({"teams": st["teams"]} if five else {})}
                e = E.game_edge(g, s, M["versions"][vid], season, post=post, tables=tables, each=vid == MAIN)
                if e:
                    v[vid] = [e["pick"], e["chance"]]
                    main = e if vid == MAIN else main
            if main:
                e, fair = g.get("edge") or {}, {c.get("team"): c.get("fair") for c in (g.get("teams") or {}).values()}
                if e.get("pick"):
                    v["edge"] = [e["pick"], e["chance"]]
                if len(fair) == 2 and None not in fair.values():
                    p = max(fair, key=fair.get); v["pred"] = [p, round(fair[p], 1)]
                g["lab"] = {**main, "v": v, "at": iso()}
        except Exception as ex:
            soft_fail(f"Test tab {g.get('short')}", ex)


def record(season):
    """Records on the games this tab saved before kickoff: every version next to the Edge and Predictions, and the merged grades."""
    out, a = {k: [0, 0] for k in ("edge", "pred", *(i[0] for i in IDEAS))}, {k: [0, 0] for k, *_ in PAIRS}
    for r in ((load_json(LOG, {}) or {}).get("games") or {}).values():
        if r.get("season") != season or not (r.get("result") or {}).get("pick"):
            continue
        won, v = r["home"] if r["result"]["home"] > r["result"]["away"] else r["away"], r.get("v") or {}
        for vid in out:
            if vid in v:
                out[vid][0 if v[vid][0] == won else 1] += 1
        for k in pairs(v.get("edge"), v.get("pred")):
            a[k][0 if v["pred" if k == "pred" else "edge"][0] == won else 1] += 1
    return out, a


def summary(board):
    season = board.get("season")
    st = load_json(LOG, {}) or {}
    rows = [r for r in (st.get("games") or {}).values() if r.get("season") == season and r.get("result")]
    M = load_json(MODEL, {}) or {}
    rec, pairRec = record(season)
    bt = lambda b: {k: [b[k]["won"], b[k]["games"]] for k in WEIGHT if k in (b or {})} | ({"score": b["score"]} if (b or {}).get("score") else {})
    board["labInfo"] = {"fitAt": M.get("fitAt"), "since": st.get("since"), "seasons": (M.get("edge") or {}).get("seasons"),
                        "rows": [{"id": "edge", "name": "The Edge", "about": "No betting line", "rec": rec["edge"], "bt": bt(M.get("edge"))},
                                 {"id": "pred", "name": "Predictions", "about": "Uses the betting line", "rec": rec["pred"], "bt": bt(M.get("pred"))}]
                        + [{"id": i, "name": n, "about": a, "rec": rec[i], "bt": bt((M.get("versions") or {}).get(i, {}).get("backtest"))}
                           for i, n, a, *_ in IDEAS],
                        "merged": [{"id": i, "name": n, "about": a, "rec": pairRec[i], "bt": bt((M.get("merged") or {}).get(i))} for i, n, a in PAIRS]}
    board["labInfo"]["rows"][2:] = sorted(board["labInfo"]["rows"][2:], key=lambda r: -(r["bt"].get("score") or 0))
    board["labInfo"]["tried"] = (load_json(TRIED, {}) or {}).get("ideas") or []
    weeks = sorted({r["week"] for r in rows if r.get("week") is not None}, reverse=True)
    wk = lambda w: [r for r in rows if r.get("week") == w]
    board["labTrack"] = {"season": ET.tally(rows), "weeks": [
        {"week": w, **ET.tally(wk(w)), "list": [ET.game_line(r) for r in sorted(wk(w), key=lambda r: r.get("kickoff") or "")]} for w in weeks]}


def run(board, season, now):
    from . import edge_live as EL
    st, es = load_json(FILE, {}) or {}, load_json(E.FILE, {}) or {}
    # rebuilt whenever the Edge's own numbers are, so both always know the same games
    if st.get("season") != season or str(st.get("at") or "") < str(es.get("at") or ""):
        try:
            build(season)
        except Exception as e:      # keep the last good numbers
            soft_fail("test tab numbers", e)
    games = (board.get("games") or []) + (board.get("nextWeek") or [])
    for_board(board, games)
    M = (load_json(MODEL, {}) or {}).get("versions", {}).get(MAIN) or {}
    ET.grade(board, LOG)
    s = ET.log(board, key="lab", file=LOG)
    if s.get("games") and not s.get("since"):
        s["since"] = iso(now); save_json(LOG, s)
    ET.attach(board, "lab", LOG)
    EL.for_board(board, "lab", M)
    ET.live_hist(board, "lab", LOG)
    summary(board)


if __name__ == "__main__":
    M_ = fit(sys.argv[1] if len(sys.argv) > 1 else os.path.join(C.CACHE, "edgefit"))
    for k_, b_ in [("edge", M_["edge"])] + [(k, v["backtest"]) for k, v in M_["versions"].items()]:
        print(f"{k_:6}", {x: (b_[x]["won"], b_[x]["brier"]) for x in ("thisYear", "last2", "older")})
