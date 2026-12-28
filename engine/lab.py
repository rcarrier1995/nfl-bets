"""The Test tab (Rick 2026-12-28: "create a new tab for it to truly test it and keep it separate from the edge").

Ideas that were close but did not pass the Edge's own backtest get a real test here: their own picks, saved before every
kickoff, their own record from the day they started. Nothing in this file changes the Edge, Predictions, Playoffs,
combos or alerts. No odds, same as the Edge.

Every version is the Edge plus one or more ideas, with weights learned the same way (engine/edge_fit.py):
  five  Rick's rule: last season only fills in until a team has played 5 games, then this season alone
  pay   missing non-QB players counted by the share of the salary cap they earn (nflverse contracts, free)
  luck  a second team rating with fumble bounces, missed kicks, defense TDs and interceptions taken out
  bye   coming off a bye week (found online: other forecasters give about a point for it)
  alt   home games in Denver's thin air (found online)
  all   all five together: the picks this tab shows
  mix   five + bye + alt, the best-looking blend in the backtest (picked after looking, so it needs this live test)
Tested first on every season since 2018 (state/lab_model.json "backtest"); about 60 versions were tried that day, so the
best ones look better than they are. research/test-tab has the full list.

  python -m engine.lab [data_dir]     refit every version (data: python -m engine.edge_fit --download, plus contracts)
To add an idea: give it an input in EXTRAS (or its own team numbers like "five"), a line in IDEAS, refit.
"""
import os
import sys

from . import config as C, edge as E, edgetrack as ET
from .fetch import iso, load_json, save_json, soft_fail

MODEL = os.path.join(C.STATE, "lab_model.json")
FILE = os.path.join(C.STATE, "lab_state.json")
LOG = os.path.join(C.STATE, "lab_log.json")
MAIN = "all"
IDEAS = (    # id, name, one line, extra inputs, uses the 5-game rule
    ("all", "All ideas together", "The picks shown in this tab", ("pay", "elo_lf", "bye", "alt"), True),
    ("mix", "Best mix so far", "5-game rule, bye week and Denver", ("bye", "alt"), True),
    ("five", "5-game rule", "This season only, once a team has played 5 games", (), True),
    ("pay", "Injuries by pay", "Missing players count by what they earn", ("pay",), False),
    ("luck", "Luck-free rating", "Fumble bounces, kicks and interceptions taken out", ("elo_lf",), False),
    ("bye", "Bye week", "Extra credit for coming off a bye", ("bye",), False),
    ("alt", "Denver altitude", "Extra home edge in thin air", ("alt",), False),
)
MIN_PAY = 0.004          # a player with no contract on file earns about the minimum
REG_SNAPS = 0.3          # a regular: 30%+ of snaps in a game for this team this season
PBP = ["game_id", "season_type", "posteam", "epa", "pass", "rush", "fumble", "fumble_lost", "interception", "field_goal_result",
       "fg_prob", "touchdown", "td_team"]


# ---------------- the ideas' inputs, shared by the fit and the live board ----------------
def luck_adj(G, P):
    """{game_id: points to add to the home margin so luck doesn't count}: fumble bounces (4 a ball, against half of all
    fumbles), kicks made or missed against expected, 7 a touchdown given up by the offense, 4 an interception."""
    P = P[P.season_type.isin(["REG", "POST"]) & P.posteam.notna()]
    P = P.assign(posteam=P.posteam.map(E.TM), td_team=P.td_team.map(E.TM))
    k = ["game_id", "posteam"]
    pl = P[((P["pass"] == 1) | (P["rush"] == 1)) & P.epa.notna()]
    n = pl.groupby(k)[["fumble", "fumble_lost", "interception"]].sum()
    fg = P[P.field_goal_result.notna()]
    kick = fg.assign(v=3 * ((fg.field_goal_result == "made").astype(float) - fg.fg_prob.fillna(.85))).groupby(k).v.sum()
    dtd = P[(P.touchdown == 1) & P.td_team.notna() & (P.td_team != P.posteam)].groupby(k).size()
    bad = 4 * (n.fumble_lost - .5 * n.fumble) + 4 * n.interception      # points his own bad luck cost the team
    bad = bad.sub(kick, fill_value=0).add(7 * dtd, fill_value=0).to_dict()
    seen = {g for g, _ in bad}
    return {g.game_id: bad.get((g.game_id, E.TM(g.home_team)), 0.0) - bad.get((g.game_id, E.TM(g.away_team)), 0.0)
            for g in G.itertuples() if g.game_id in seen}


def byes(G):
    """{game_id: bye edge for the home team: 1, 0 or -1}. A bye is a skipped week, not a number of days: a Thursday game
    followed by a Monday game is also 11 days apart."""
    last, out = {}, {}
    for g in G.sort_values(["season", "week"], kind="stable").itertuples():
        off = []
        for t in (E.TM(g.home_team), E.TM(g.away_team)):
            w = last.get((g.season, t))
            off.append(int(w is not None and g.week - w >= 2)); last[(g.season, t)] = g.week
        out[g.game_id] = off[0] - off[1]
    return out


def altitude(home, neutral):
    return int(home == "DEN" and not neutral)


def pay_table(c, last):
    """{(gsis id, season): share of the salary cap}, from the latest contract signed by that season that still runs."""
    c = c.dropna(subset=["gsis_id", "apy_cap_pct", "year_signed"])
    out = {}
    for g, y0, n, v in zip(c.gsis_id, c.year_signed.astype(int), c.years.fillna(1).clip(lower=1).astype(int), c.apy_cap_pct.astype(float)):
        for y in range(y0, min(y0 + n, last + 1)):
            if (g, y) not in out or y0 >= out[(g, y)][0]:
                out[(g, y)] = (y0, v)
    return {k: v[1] for k, v in out.items()}


def pay_of(tab, gsis, season):
    return tab.get((gsis, season), tab.get((gsis, season - 1), MIN_PAY))


# ---------------- fit ----------------
def missing_pay(R, sn, inj, contracts):
    """Pay of the missing non-QBs per game, away minus home (as in research/fable-review): Out / Doubtful on the injury
    report, plus this season's regulars who did not play."""
    last = int(R.season.max()); tab = pay_table(contracts, last)
    sn = sn[sn.game_type != "PRE"].dropna(subset=["gsis"]).copy(); sn["team"] = sn.team.map(E.TM)
    inj = inj[inj.report_status.isin(["Out", "Doubtful"])]
    rep = inj.groupby(["season", "week", inj.team.map(E.TM)]).gsis_id.apply(set).to_dict()
    played = sn[sn[["offense_pct", "defense_pct", "st_pct"]].max(axis=1) > 0].groupby(["season", "week", "team"]).gsis.apply(set).to_dict()
    qb = set(sn[sn.position == "QB"].gsis)
    big = sn[sn[["offense_pct", "defense_pct"]].max(axis=1) >= REG_SNAPS]
    first = big.groupby(["season", "team", "gsis"]).week.min().reset_index()
    reg = {k: list(zip(x.gsis, x.week)) for k, x in first.groupby(["season", "team"])}

    def of(s, w, t):
        out = {k for k in rep.get((s, w, t), ()) if isinstance(k, str)}
        if (s, w, t) in played:
            out |= {k for k, w0 in reg.get((s, t), ()) if w0 < w and k not in played[(s, w, t)]}
        return sum(pay_of(tab, k, s) for k in out if k not in qb)
    return [of(r.season, r.week, r.ateam) - of(r.season, r.week, r.hteam) for r in R.itertuples()]


def fit(D):
    """Weights and walk-forward backtest for every version -> state/lab_model.json."""
    import pandas as pd
    from . import edge_fit as F
    G, P, sn, inj = F.load(D)
    last = int(G.season.max())
    L = pd.concat([pd.read_csv(os.path.join(D, f"play_by_play_{y}.csv.gz"), usecols=PBP, low_memory=False) for y in range(2014, last + 1)])
    base, _ = F.rows(G, P, sn, inj, save_base=False)
    rule, _ = F.rows(G, P, sn, inj, blend="rule5", save_base=False)
    assert list(base.game_id) == list(rule.game_id)
    g = G.set_index("game_id")
    lf, _ = E.elo(G, luck_adj(G, L)); bye = byes(G)
    ex = {"pay": missing_pay(base, sn, inj, pd.read_csv(os.path.join(D, "historical_contracts.csv.gz"), low_memory=False)),
          "elo_lf": [lf[i] for i in base.game_id],
          "bye": [bye[i] for i in base.game_id],
          "alt": [altitude(h, g.location[i] == "Neutral") for i, h in zip(base.game_id, base.hteam)]}
    out = {"fitAt": iso(), "seasons": f"2015-{last}", "games": len(base), "edge": F.backtest(base), "versions": {}}
    for vid, _, _, add, five in IDEAS:
        R = (rule if five else base).assign(**{k: ex[k] for k in add})
        mf = E.MARGIN_F + list(add)
        out["versions"][vid] = {**F.fit(R, last, mf), "backtest": F.backtest(R, mf=mf)}
    save_json(MODEL, out)
    return out


# ---------------- live ----------------
def build(season):
    """The ideas' own team and player numbers, from the same daily files the Edge uses -> state/lab_state.json."""
    import pandas as pd
    from .fetch import read_csv
    from .stats import full_key
    d = os.path.join(C.CACHE, "nflverse")
    at = lambda f: os.path.join(d, f)
    G = read_csv(at("games.csv"))
    G = G[(G.season >= 2014) & (G.season <= season) & (G.game_type != "PRE")]
    pbp = [at(f"play_by_play_{y}.csv.gz") for y in range(2021, season + 1)]
    L = pd.concat([read_csv(p, usecols=PBP) for p in pbp if os.path.exists(p)])
    _, er = E.elo(G, luck_adj(G, L))
    cols = sorted(set(PBP) | {"defteam", "success", "wp", "game_seconds_remaining", "sack", "qb_hit", "passing_yards", "rushing_yards",
                              "receiving_yards", "passer_player_id", "rusher_player_id", "receiver_player_id", "yardline_100"})
    P = pd.concat([read_csv(p, usecols=cols) for p in pbp[-2:] if os.path.exists(p)])
    T = E.team_games(G[G.season >= season - 1], P)
    td = E.ToDate(T, (load_json(E.MODEL, {}) or {}).get("LG"), blend="rule5")
    st = {"at": iso(), "season": season, "teams": {t: td.at(t, season, "2100-01-01") for t in sorted(set(T.team))},
          "elo_lf": E.elo_now(er, season), "pay": {}, "gone": {}}
    N = G[G.result.isna() & (G.season == season) & G.espn.notna()]
    bye = byes(G[G.season == season])
    st["bye"] = {str(int(e)): bye[i] for e, i in zip(N.espn, N.game_id)}
    ro, sn, co = (read_csv(at(f)) if os.path.exists(at(f)) else None
                  for f in (f"roster_{season}.csv", f"snap_counts_{season}.csv.gz", "historical_contracts.csv.gz"))
    if ro is not None and sn is not None and co is not None:
        tab = pay_table(co, season)
        ro = ro.dropna(subset=["gsis_id", "full_name"]).assign(team=ro.team.map(E.TM))
        st["pay"] = {full_key(t, n): round(pay_of(tab, i, season), 4) for t, n, i in zip(ro.team, ro.full_name, ro.gsis_id)
                     if pay_of(tab, i, season) > MIN_PAY}
        # regulars who are off the active roster now (injured reserve, released, traded): the fit counts them as missing too
        ids = dict(zip(ro.dropna(subset=["pfr_id"]).pfr_id, ro.dropna(subset=["pfr_id"]).gsis_id))
        act = set(zip(ro.team, ro.gsis_id, ro.status.isin(["ACT", "INA"])))
        sn = sn[(sn.game_type != "PRE") & (sn.position != "QB") & (sn[["offense_pct", "defense_pct"]].max(axis=1) >= REG_SNAPS)]
        for (t, pid), x in sn.groupby([sn.team.map(E.TM), "pfr_player_id"]):
            i = ids.get(pid)
            if (t, i, True) not in act:
                st["gone"].setdefault(t, []).append([full_key(t, x.player.iloc[-1]), round(pay_of(tab, i, season), 4)])
    save_json(FILE, st, compact=True)
    return st


def team_pay(g, st, t):
    """Pay of this team's missing non-QBs: Out / Doubtful players and regulars off the roster. A healthy scratch from last
    week still shows as Out ("Coach's Decision") until the new report, so it only counts once he is officially inactive."""
    from .stats import full_key
    who = dict((k, v) for k, v in st["gone"].get(t) or [])
    for i in g.get("injuries") or []:
        if i.get("team") == t and i.get("status") in ("Out", "Doubtful") and (i.get("pos") or "").upper() != "QB" \
                and (i.get("inactive") or not str(i.get("detail") or "").startswith("Coach")):
            k = full_key(t, i.get("player")); who[k] = st["pay"].get(k, MIN_PAY)
    return sum(who.values())


def extras(st):
    """game -> the extra inputs, for engine/edge.py game_edge()."""
    def f(g):
        h, a, e = g.get("home"), g.get("away"), st.get("elo_lf") or {}
        return {"pay": team_pay(g, st, a) - team_pay(g, st, h) if st.get("pay") else 0.0,
                "elo_lf": e[h] - e[a] if h in e and a in e else 0.0,
                "bye": (st.get("bye") or {}).get(str(g.get("id")), 0), "alt": altitude(h, g.get("neutral"))}
    return f


def for_board(board, games):
    """g["lab"] on every pregame game: the all-together pick in full, plus each version's pick and chance ("v")."""
    es, st, M = (load_json(f, {}) or {} for f in (E.FILE, FILE, MODEL))
    season = board.get("season")
    if not es.get("teams") or es.get("season") != season or st.get("season") != season or not M.get("versions"):
        return
    from .stats import load_tables
    tables, more, post = load_tables() or {}, extras(st), (board.get("week") or 0) >= 19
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
                g["lab"] = {**main, "v": v, "at": iso()}
        except Exception as ex:
            soft_fail(f"Test tab {g.get('short')}", ex)


def record(season):
    """Each version's record on the games this tab has saved before kickoff, next to the Edge on the very same games."""
    rows = {k: r for k, r in ((load_json(LOG, {}) or {}).get("games") or {}).items()
            if r.get("season") == season and (r.get("result") or {}).get("pick")}
    ed = (load_json(ET.FILE, {}) or {}).get("games") or {}
    out = {"edge": [0, 0], **{i[0]: [0, 0] for i in IDEAS}}
    for k, r in rows.items():
        won = r["home"] if r["result"]["home"] > r["result"]["away"] else r["away"]
        for vid, (pick, _) in (r.get("v") or {}).items():
            if vid in out:
                out[vid][0 if pick == won else 1] += 1
        e = (ed.get(k) or {}).get("result") or {}
        if e.get("pick"):
            out["edge"][0 if e["pick"] == "W" else 1] += 1
    return out


def summary(board):
    season = board.get("season")
    st = load_json(LOG, {}) or {}
    rows = [r for r in (st.get("games") or {}).values() if r.get("season") == season and r.get("result")]
    M = load_json(MODEL, {}) or {}
    rec = record(season)
    bt = lambda b: {k: [b[k]["won"], b[k]["games"]] for k in ("thisYear", "last2", "older") if k in (b or {})}
    board["labInfo"] = {"fitAt": M.get("fitAt"), "since": st.get("since"), "seasons": (M.get("edge") or {}).get("seasons"),
                        "rows": [{"id": "edge", "name": "The Edge", "about": "Same games, for comparison", "rec": rec["edge"], "bt": bt(M.get("edge"))}]
                        + [{"id": i, "name": n, "about": a, "rec": rec[i], "bt": bt((M.get("versions") or {}).get(i, {}).get("backtest"))}
                           for i, n, a, _, _ in IDEAS]}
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
