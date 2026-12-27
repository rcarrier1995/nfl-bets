"""nflverse-derived tables: team rankings/EPA, player_prior, backup_map, top-10 lists.

Built when the week turns over, then daily (prior-week stats don't change mid-game);
backup_map is rebuilt in the Sunday 10:30 inactives refresh. Live code only looks up.
"""
import os
import re

from . import config as C
from .fetch import soft_fail, nflverse_csv, read_csv, save_json, load_json, iso

TABLES = os.path.join(C.STATE, "tables.json")


def abbrev(full):
    """'Josh Sweat' -> 'J.Sweat' (nflverse/ESPN play-by-play style)."""
    if not isinstance(full, str) or not full.strip():
        return ""
    parts = [p for p in re.split(r"\s+", full.strip()) if p]
    parts = [p for p in parts if p.rstrip(".").upper() not in ("JR", "SR", "II", "III", "IV", "V")]
    if len(parts) == 1:
        return parts[0]
    return f"{parts[0][0]}.{' '.join(parts[1:])}"


TABLES_V = 5      # run.py rebuilds the depth part of older tables (3: player ids + fill-ins, 4: starters by full name + snaps,
                  # 5: safeties + tackles, matchup players by id)


def norm_name(s):
    return re.sub(r"[^a-z]", "", (s or "").lower())


def full_key(team, player):
    """Team + full name without Jr. / III, so two 'B.Robinson's on one team never get mixed up."""
    parts = [x for x in str(player or "").split() if x.rstrip(".").upper() not in ("JR", "SR", "II", "III", "IV", "V")]
    return f'{team}|{norm_name("".join(parts))}'


def starter_of(tables, team, player, short=None):
    """This player's starter entry, or None. Full name first; the short name only when nobody else on the team shares it
    (ATL has Bijan and Brian Robinson; ESPN's 'JuJu' Brents is 'Julius' elsewhere)."""
    t = tables or {}
    e = (t.get("starters") or {}).get(full_key(team, player))
    if e:
        return e
    k = f"{team}|{short or abbrev(player)}"
    return None if k in (t.get("twins") or []) else (t.get("backup_map") or {}).get(k)


def starter_by_key(tables, key):
    """Starter entry for a play-by-play name ('DET|P.Sewell'): the depth chart, or a regular the chart has moved down."""
    t = tables or {}
    return (t.get("backup_map") or {}).get(key) or next((e for e in (t.get("starters") or {}).values() if e.get("key") == key), None)


def stat_key(tables, team, player, short=None):
    """His key in the play-by-play stats ('ATL|Bi.Robinson')."""
    return ((tables or {}).get("names") or {}).get(full_key(team, player)) or f"{team}|{short or abbrev(player)}"


def starter_index(bmap, depth, snaps, prior, roster, kickoff_iso=None):
    """{full_key: starter entry}: everyone leading his spot on the depth chart, plus regulars (70%+ of snaps, RB 50%+, in 2+
    games for this team this season, as in the Edge backtest) the chart moved down, which it does once a man is hurt."""
    out = {full_key(k.split("|")[0], e["starter"]): {**e, "key": k} for k, e in bmap.items()}
    if snaps is None or not len(snaps) or depth is None or not len(depth):
        return out
    from . import playerval as PV
    s = snaps[snaps.game_type != "PRE"].copy() if "game_type" in snaps else snaps.copy()
    s["team"] = s.team.map(C.espn_abbr)
    s["grp"] = s.position.map(PV.group)
    s = s[s[["offense_pct", "defense_pct"]].max(axis=1) >= s.grp.map(PV.CUT).fillna(PV.STARTER_CUT)]
    reg = {}
    for (team, pid), x in s.groupby(["team", "pfr_player_id"]):
        if len(x) >= 2 and x.grp.iloc[-1] in PV.POS_W:
            reg[(team, pid)] = (x.player.iloc[-1], x.grp.iloc[-1])
    d = depth[depth.dt < kickoff_iso] if kickoff_iso else depth
    d = d if len(d) else depth
    d = d[d.dt == d.groupby("team")["dt"].transform("max")].copy()
    d["team"] = d.team.map(C.espn_abbr)
    pfr = roster.dropna(subset=["gsis_id", "pfr_id"]).set_index("gsis_id").pfr_id.to_dict() if roster is not None and "pfr_id" in roster else {}
    gsis = {v: k for k, v in pfr.items()}
    by_id = {v["id"]: k for k, v in prior.items()}
    d["pfr"] = d.gsis_id.map(pfr)
    d["grp"] = d.pos_abb.map(lambda a: C.POS_GROUP.get(str(a), str(a)))
    slots = [(t, x.sort_values("pos_rank")) for (t, _g, _s), x in d[d.grp.isin(list(PV.POS_W))].groupby(["team", "pos_grp", "pos_slot"])]
    row = lambda x: [{"name": r.player_name, "pfr": r.pfr if isinstance(r.pfr, str) else None} for r in x.itertuples()]
    have = {(k.split("|")[0], e.get("pfr")) for k, e in bmap.items() if e.get("pfr")}
    for (team, pid), (name, grp) in reg.items():
        k = full_key(team, name)
        if k in out or (team, pid) in have:
            continue
        mine = next((x for t, x in slots if t == team and pid in set(x.pfr)), None)
        nxt = row(mine) if mine is not None else [r for t, x in slots if t == team and x.grp.iloc[0] == grp for r in row(x)]
        nxt = [r for r in nxt if r["pfr"] != pid and full_key(team, r["name"]) != k]
        nxt.sort(key=lambda r: (team, r["pfr"]) in reg)     # the man filling in is not a regular himself
        out[k] = {"starter": name, "pos": grp, "pfr": pid, "next": nxt[:4], "key": by_id.get(gsis.get(pid)) or f"{team}|{abbrev(name)}", "by": "snaps"}
    return out


def load_frames(season):
    p = nflverse_csv("stats_player", f"stats_player_week_{season}.csv.gz")
    t = nflverse_csv("stats_team", f"stats_team_week_{season}.csv.gz")
    s = nflverse_csv("snap_counts", f"snap_counts_{season}.csv.gz")
    d = nflverse_csv("depth_charts", f"depth_charts_{season}.csv")
    r = nflverse_csv("rosters", f"roster_{season}.csv")
    return read_csv(p), read_csv(t), read_csv(s), read_csv(d), read_csv(r)


def team_tables(t, before_week):
    """Pass off / Run off / Pass def / Run def: EPA/play, yds/g and rank (# of 32)."""
    if t is None or len(t) == 0:
        return {}
    t = t[(t.season_type == "REG") & (t.week < before_week)].copy()
    if len(t) == 0:
        return {}
    t["team"] = t["team"].map(C.espn_abbr)
    t["opponent_team"] = t["opponent_team"].map(C.espn_abbr)
    t["dropbacks"] = t["attempts"].fillna(0) + t["sacks_suffered"].fillna(0)
    cols = ["passing_epa", "rushing_epa", "dropbacks", "carries", "passing_yards", "rushing_yards", "attempts"]
    off = t.groupby("team")[cols].sum()
    games = t.groupby("team")["game_id"].nunique()
    last = t.groupby("team")["week"].max()
    # what each team ALLOWED = the opponent's offensive rows
    dfn = t.groupby("opponent_team")[cols].sum()
    out = {}
    for team in off.index:
        g = int(games.get(team, 0))
        if g == 0:
            continue
        o = off.loc[team]
        d = dfn.loc[team] if team in dfn.index else None
        rec = {
            "games": g,
            "lastWeek": int(last.get(team, 0)),
            "passOff": {"epa": _div(o.passing_epa, o.dropbacks), "ypg": _div(o.passing_yards, g)},
            "runOff": {"epa": _div(o.rushing_epa, o.carries), "ypg": _div(o.rushing_yards, g)},
            "runShare": _div(o.carries, o.carries + o.dropbacks),
            "passShare": _div(o.dropbacks, o.carries + o.dropbacks),
            "playsPerGame": _div(o.carries + o.dropbacks, g),
            "offEpaPerPlay": _div(o.passing_epa + o.rushing_epa, o.carries + o.dropbacks),
        }
        if d is not None:
            rec["passDef"] = {"epa": _div(d.passing_epa, d.dropbacks), "ypg": _div(d.passing_yards, g)}
            rec["runDef"] = {"epa": _div(d.rushing_epa, d.carries), "ypg": _div(d.rushing_yards, g)}
            rec["defEpaPerPlay"] = _div(d.passing_epa + d.rushing_epa, d.carries + d.dropbacks)
        out[team] = rec
    # ranks: offense high EPA = #1; defense low EPA allowed = #1
    for key, desc in (("passOff", True), ("runOff", True), ("passDef", False), ("runDef", False)):
        vals = [(tm, r[key]["epa"]) for tm, r in out.items() if key in r and r[key]["epa"] is not None]
        vals.sort(key=lambda x: x[1], reverse=desc)
        for i, (tm, _) in enumerate(vals):
            out[tm][key]["rank"] = i + 1
    return out


def _div(a, b):
    try:
        a, b = float(a), float(b)
        return round(a / b, 4) if b else None
    except Exception:
        return None


DEF_COLS = ["def_tackles_solo", "def_tackles_with_assist", "def_sacks", "def_pass_defended",
            "def_qb_hits", "def_interceptions", "def_tackles_for_loss"]


def player_prior(p, snaps, before_week):
    """(team|abbrev) -> reliance, EPA/play, plays, snap %, games. Cumulative BEFORE the week."""
    if p is None or len(p) == 0:
        return {}, {}
    p = p[(p.season_type == "REG") & (p.week < before_week)].copy()
    p["team"] = p["team"].map(C.espn_abbr)
    for c in DEF_COLS + ["targets", "carries", "attempts", "sacks_suffered", "passing_epa",
                         "receiving_epa", "rushing_epa"]:
        if c in p:
            p[c] = p[c].fillna(0)
    p["defplays"] = p[DEF_COLS].sum(axis=1)
    p["dropbacks"] = p["attempts"] + p["sacks_suffered"]
    agg = p.groupby(["player_id", "team"]).agg(
        name=("player_name", "last"), full=("player_display_name", "last"), pos=("position", "last"),
        games=("week", "nunique"), targets=("targets", "sum"), carries=("carries", "sum"),
        attempts=("attempts", "sum"), dropbacks=("dropbacks", "sum"), defplays=("defplays", "sum"),
        passing_epa=("passing_epa", "sum"), receiving_epa=("receiving_epa", "sum"),
        rushing_epa=("rushing_epa", "sum")).reset_index()
    team_t = p.groupby("team").agg(targets=("targets", "sum"), carries=("carries", "sum"),
                                   defplays=("defplays", "sum"))
    snap = {}
    if snaps is not None and len(snaps):
        s = snaps[(snaps.week < before_week)].copy()
        s["team"] = s["team"].map(C.espn_abbr)
        for (team, player), g in s.groupby(["team", "player"]):
            pos = str(g.position.iloc[-1])
            col = "defense_pct" if C.POS_GROUP.get(pos, pos) in ("DL", "LB", "CB", "S") else "offense_pct"
            vals = g[col][g[col] > 0]
            snap[(team, norm_name(player))] = {
                "pct": round(float(vals.mean()), 3) if len(vals) else None,
                "games50": int((g[col] >= 0.5).sum())}
    out = {}
    for r in agg.itertuples():
        grp = C.POS_GROUP.get(str(r.pos), str(r.pos))
        tt = team_t.loc[r.team] if r.team in team_t.index else None
        rel, plays, epa, label = None, 0, None, ""
        if grp in ("WR", "TE"):
            rel = _div(r.targets, tt.targets) if tt is not None else None
            plays, epa, label = int(r.targets), _div(r.receiving_epa, r.targets), "target share"
        elif grp == "RB":
            rs = _div(r.carries, tt.carries) or 0
            ts = _div(r.targets, tt.targets) or 0
            rel = max(rs, ts)
            plays = int(r.carries + r.targets)
            epa = _div(r.rushing_epa + r.receiving_epa, r.carries + r.targets)
            label = "rush share" if rs >= ts else "target share"
        elif grp == "QB":
            rel, plays, epa, label = 1.0, int(r.dropbacks), _div(r.passing_epa, r.dropbacks), "QB"
        elif grp in ("DL", "LB", "CB", "S"):
            rel = _div(r.defplays, tt.defplays) if tt is not None else None
            plays, label = int(r.defplays), "def-play share"
        sn = snap.get((r.team, norm_name(r.full)), {})
        early = int(r.games) < 2
        out[f"{r.team}|{r.name}"] = {
            "id": r.player_id, "name": r.name, "full": r.full, "pos": grp, "games": int(r.games),
            "reliance": None if early else rel, "relianceLabel": label, "plays": plays,
            "epaPerPlay": epa, "targets": int(r.targets), "carries": int(r.carries),
            "attempts": int(r.attempts), "snapPct": sn.get("pct"), "games50": sn.get("games50", 0),
            "early": early,
            "rawEpa": float(r.passing_epa if grp == "QB" else r.receiving_epa if grp in ("WR", "TE")
                            else r.rushing_epa + r.receiving_epa if grp == "RB" else 0),
        }
    add_grades(out, agg)
    # league top-10 by cumulative EPA before the week (QB min 20 att; WR rec EPA; RB rush+rec EPA)
    top = {}
    for grp, cond in (("QB", lambda v: v["attempts"] >= 20), ("WR", lambda v: True), ("RB", lambda v: True)):
        cands = [(k, v) for k, v in out.items() if v["pos"] == grp and not v["early"] and cond(v)]
        cands.sort(key=lambda kv: kv[1]["rawEpa"], reverse=True)
        for i, (k, v) in enumerate(cands[:10]):
            out[k]["top10"] = i + 1
            top.setdefault(grp, []).append({"key": k, "rank": i + 1, "epa": round(v["rawEpa"], 1)})
    return out, top


GRADE_PRIOR = {"QB": 150, "WR": 40, "TE": 40, "RB": 60}
GRADE_MIN = {"QB": 60, "WR": 15, "TE": 10, "RB": 25, "DL": 3, "LB": 3, "CB": 3, "S": 3}


def add_grades(out, agg):
    """Our own 0-100 player grades from free nflverse data (percentile among same-position peers).
    Offense: shrunk EPA per play (small samples pulled to the position average).
    Defense: tackles + impact plays per game (sacks, QB hits, TFL, passes defended, INTs) - playmaking
    only; coverage and blocking aren't in free data, so OL gets no grade and DBs are partial."""
    from collections import defaultdict
    pools = defaultdict(list)
    for k, v in out.items():
        g = v["pos"]
        if g in GRADE_PRIOR and v["plays"] >= GRADE_MIN[g] and v["epaPerPlay"] is not None:
            pools[g].append((k, v["epaPerPlay"], v["plays"]))
        elif g in ("DL", "LB", "CB", "S") and v["games"] >= 3:
            pools[g].append((k, v["plays"] / max(v["games"], 1), v["games"]))
    for g, rows in pools.items():
        if len(rows) < 8:
            continue
        if g in GRADE_PRIOR:
            mu = sum(e * n for _, e, n in rows) / sum(n for _, _, n in rows)
            vals = [(k, (e * n + mu * GRADE_PRIOR[g]) / (n + GRADE_PRIOR[g])) for k, e, n in rows]
        else:
            vals = [(k, x) for k, x, _ in rows]
        vals.sort(key=lambda kv: kv[1])
        for i, (k, _) in enumerate(vals):
            out[k]["grade"] = round(100 * (i + 0.5) / len(vals))
            out[k]["gradeOf"] = len(vals)
            out[k]["gradeBasis"] = "EPA/play" if g in GRADE_PRIOR else "impact plays/game"


def key_players(p, before_week, roster=None):
    """The best players per team for the matchup box, best first, with season numbers and rank among league peers.
    {team: {"QB": [...], "WR1": [...], "RB1": [...], "Rush": [...], "Cover": [...]}}. Counted by player id, so two players
    with the same short name never mix and a traded man keeps his whole season. Team = today's roster, active men only;
    players_today() then picks who really plays."""
    if p is None or len(p) == 0:
        return {}
    p = p[(p.season_type == "REG") & (p.week < before_week)].copy()
    p["team"] = p["team"].map(C.espn_abbr)
    for c in DEF_COLS + ["targets", "carries", "attempts", "sacks_suffered", "passing_epa", "receiving_epa",
                         "rushing_epa", "receiving_yards", "rushing_yards", "passing_yards"]:
        if c in p:
            p[c] = p[c].fillna(0)
    a = p.sort_values("week").groupby("player_id").agg(
        team=("team", "last"), player_name=("player_name", "last"), full=("player_display_name", "last"),
        pos=("position", "last"), g=("week", "nunique"), att=("attempts", "sum"), sk=("sacks_suffered", "sum"),
        pepa=("passing_epa", "sum"), pyd=("passing_yards", "sum"), tg=("targets", "sum"), repa=("receiving_epa", "sum"),
        ryd=("receiving_yards", "sum"), car=("carries", "sum"), ruepa=("rushing_epa", "sum"), ruyd=("rushing_yards", "sum"),
        sacks=("def_sacks", "sum"), hits=("def_qb_hits", "sum"), pd=("def_pass_defended", "sum"),
        ints=("def_interceptions", "sum")).reset_index()
    a["on"] = True
    if roster is not None and len(roster) and {"gsis_id", "team", "status"} <= set(roster.columns):
        ro = roster.dropna(subset=["gsis_id"]).drop_duplicates("gsis_id", keep="last").set_index("gsis_id")
        a["on"] = a.player_id.map(ro.status).isin(["ACT", "INA"])      # not on injured reserve, cut or the practice squad
        a["team"] = a.player_id.map(ro.team).map(lambda t: C.espn_abbr(t) if isinstance(t, str) else None).fillna(a.team)
    a["grp"] = a["pos"].map(lambda x: C.POS_GROUP.get(str(x), str(x)))
    qb = a[(a.grp == "QB") & (a.att + a.sk > 0)].copy()
    qb["v"] = qb.pepa / (qb.att + qb.sk)
    # rank on EPA shrunk toward the pool average (150 dropbacks) so a few good games don't rank a backup top-5
    _db = qb.att + qb.sk
    _mu = qb.pepa.sum() / max(1, _db.sum())
    qb["vr"] = (qb.pepa + _mu * 150) / (_db + 150)
    qb["ok"] = qb.att >= 100
    rc = a[a.grp.isin(["WR", "TE"]) & (a.tg >= 20)].copy()
    rc["v"] = rc.repa / rc.tg
    rb = a[(a.grp == "RB") & (a.car >= 40)].copy()
    rb["v"] = rb.ruepa / rb.car
    pr = a[a.grp.isin(["DL", "LB"])].copy()
    pr["v"] = pr.sacks + 0.5 * pr.hits
    cv = a[a.grp.isin(["CB", "S"])].copy()
    cv["v"] = cv.pd + 2 * cv.ints
    txt = {"QB": lambda r: f"{r.v:+.2f} EPA/db · {r.pyd / max(1, r.g):.0f} yds/g" + (f" · only {int(r.att)} att" if r.att < 100 else ""),
           "WR1": lambda r: f"{int(r.tg)} tgt · {r.v:+.2f} EPA/tgt · {r.ryd / max(1, r.g):.0f} yds/g",
           "RB1": lambda r: f"{int(r.car)} car · {r.v:+.2f} EPA/car · {r.ruyd / max(1, r.g):.0f} yds/g",
           "Rush": lambda r: f"{r.sacks:.1f} sacks · {int(r.hits)} QB hits",
           "Cover": lambda r: f"{int(r.pd)} PD · {int(r.ints)} INT"}
    out = {}
    for key, df, by in (("QB", qb, "att"), ("WR1", rc, "tg"), ("RB1", rb, "car"), ("Rush", pr, "v"), ("Cover", cv, "v")):
        if key == "QB":      # ranked among QBs with 100+ attempts; the others get the spot they would have
            pool = df[df.ok].vr
            df["rank"] = [int((pool > x).sum()) + 1 for x in df.vr]
            n = len(pool)
        else:
            df["rank"] = df.v.rank(ascending=False, method="min").astype(int)
            n = len(df)
        for team, x in df[df.on | (key == "QB")].sort_values(by, ascending=False).groupby("team"):
            out.setdefault(team, {})[key] = [{"name": r.player_name, "full": r.full, "rank": min(int(r.rank_), n) if n else None,
                                              "of": n, "txt": txt[key](r)}
                                             for r in x.rename(columns={"rank": "rank_"}).head(6).itertuples()]
    return out


OUT_NOW = ("Out", "Doubtful")


def players_today(g, tables):
    """The matchup box shows who really plays (Rick 2026-12-27: "make sure you are getting the starting players correct"):
    this week's starting QB, and the best man at each other spot who isn't out. Sets g["matchup"][team]["players"]."""
    kp = (tables or {}).get("keyPlayers") or {}
    for t in (g.get("away"), g.get("home")):
        m = (g.get("matchup") or {}).get(t)
        if not m:
            continue
        st = {full_key(t, i.get("player")): i.get("status") for i in g.get("injuries") or [] if i.get("team") == t}
        st.update({full_key(t, p.get("player")): "Out" for p in (g.get("inactives") or {}).get(t) or []})
        out = {}
        for key, rows in (kp.get(t) or {}).items():
            if not isinstance(rows, list) or key == "QB":       # tables from before 2026-12-27
                continue
            r = next((r for r in rows if st.get(full_key(t, r["full"])) not in OUT_NOW), None)
            if r:
                out[key] = {k: v for k, v in r.items() if k != "full"}
                if st.get(full_key(t, r["full"])) == "Questionable":
                    out[key]["q"] = True
        qb = ((g.get("qbStart") or {}).get(t) or (g.get("qbs") or {}).get(t) or {}).get("qb")
        if qb:
            nm = full_key("", qb)
            r = next((r for x in [t] + sorted(kp) for r in (kp.get(x) or {}).get("QB") or []
                      if isinstance(r, dict) and full_key("", r["full"]) == nm), None)
            out["QB"] = ({k: v for k, v in r.items() if k != "full"} if r
                         else {"name": abbrev(qb), "rank": None, "of": None, "txt": "no NFL passes this season"})
            if st.get(full_key(t, qb)) == "Questionable":
                out["QB"]["q"] = True
        m["players"] = out or None


def backup_map(depth, prior, kickoff_iso=None, pfr=None):
    """Starter (pos_rank 1) -> backup (next pos_rank, same team/group/slot) from the depth
    snapshot closest BEFORE kickoff. Gate info only (proven / unproven)."""
    if depth is None or len(depth) == 0:
        return {}
    d = depth
    if kickoff_iso:
        dd = d[d.dt < kickoff_iso]
        d = dd if len(dd) else d
    latest = d.groupby("team")["dt"].transform("max")
    d = d[d.dt == latest].copy()
    d["team"] = d["team"].map(C.espn_abbr)
    by_id = {v["id"]: k for k, v in prior.items()}
    out = {}
    for (team, _grp, _slot), g in d.groupby(["team", "pos_grp", "pos_slot"]):
        g = g.sort_values("pos_rank")
        # receivers are ranked across all three WR slots (1-2-3, then 4-5-6), so WR2 and WR3 lead their slot at rank 2 / 3
        if len(g) == 0 or int(g.pos_rank.iloc[0]) > (3 if str(g.pos_abb.iloc[0]) == "WR" else 1):
            continue
        st = g.iloc[0]
        if str(st.pos_abb) in ("KR", "PR"):   # return men are not starters
            continue
        grp = C.POS_GROUP.get(str(st.pos_abb), str(st.pos_abb))
        skey = by_id.get(st.gsis_id) or f"{team}|{abbrev(st.player_name)}"
        sab = skey.split("|", 1)[1]
        if f"{team}|{sab}" in out:
            continue
        entry = {"starter": st.player_name, "pos": grp, "slot": str(st.pos_abb), "asOf": str(st["dt"]), "pfr": (pfr or {}).get(st.gsis_id),
                 "next": [{"name": b.player_name, "pfr": (pfr or {}).get(b.gsis_id)} for b in g.iloc[1:4].itertuples()]}
        if len(g) > 1:
            b = g.iloc[1]
            bkey = by_id.get(b.gsis_id) or f"{team}|{abbrev(b.player_name)}"
            bp = prior.get(bkey, {})
            sp = prior.get(skey, {})
            entry["backup"] = {"name": b.player_name, "key": bkey, "plays": bp.get("plays", 0),
                               "epaPerPlay": bp.get("epaPerPlay"), "snapPct": bp.get("snapPct"),
                               "games50": bp.get("games50", 0), "attempts": bp.get("attempts", 0)}
            entry["gate"] = backup_gate(grp, sp, bp)
        else:
            entry["backup"] = None
            entry["gate"] = {"proven": False, "halve": False, "note": "no backup on chart — full impact"}
        out[f"{team}|{sab}"] = entry
    return out


def backup_gate(grp, sp, bp):
    """Proven backup halves the impact; unproven = full impact. Never invent a number."""
    plays = bp.get("plays", 0) or 0
    se, be = sp.get("epaPerPlay"), bp.get("epaPerPlay")
    gap = None if se is None or be is None else round(se - be, 3)
    if grp == "QB":
        proven = (bp.get("attempts", 0) or 0) >= 50 and gap is not None and gap <= 0.10
        return {"proven": proven, "halve": proven, "gap": gap,
                "note": "proven backup QB" if proven else "unproven backup QB"}
    if grp in ("DL", "LB", "CB", "S"):
        proven = plays >= 20 and (bp.get("games50", 0) or 0) >= 3
        return {"proven": proven, "halve": proven, "gap": None,
                "note": "proven backup" if proven else "unproven backup"}
    if plays < 5:
        return {"proven": False, "halve": False, "gap": gap, "note": "unproven backup (<5 plays)"}
    if gap is None:
        return {"proven": False, "halve": False, "gap": None, "note": "backup EPA unmeasured"}
    if plays >= 20 and gap <= 0.10:
        return {"proven": True, "halve": True, "gap": gap, "note": "proven backup"}
    if 5 <= plays < 20 and gap <= 0.05:
        return {"proven": False, "halve": True, "gap": gap, "note": "thin backup, close EPA"}
    return {"proven": False, "halve": False, "gap": gap, "note": "backup gap too big"}


def build_tables(season, week, kickoff_iso=None, rebuild_backup_only=False):
    old = load_json(TABLES, {}) or {}
    p, t, s, d, r = load_frames(season)
    if rebuild_backup_only and old.get("player_prior") and old.get("v") == TABLES_V:
        prior = old["player_prior"]
        top = old.get("top10", {})
        teams = old.get("teams", {})
        stats_at = old.get("statsAt")
    else:
        stats_at = iso()
        teams = team_tables(t, week)
        prior, top = player_prior(p, s, week)
    ids = r.dropna(subset=["gsis_id", "pfr_id"]) if r is not None and len(r) and "pfr_id" in r else None
    bmap = backup_map(d, prior, kickoff_iso, dict(zip(ids.gsis_id, ids.pfr_id)) if ids is not None else None)
    roster = {}
    if r is not None and len(r):
        rr = r.copy()
        rr["team"] = rr["team"].map(C.espn_abbr)
        for x in rr.itertuples():
            pos = C.POS_GROUP.get(str(x.depth_chart_position), C.POS_GROUP.get(str(x.position), str(x.position)))
            roster[f"{x.team}|{abbrev(x.full_name)}"] = {"pos": pos, "full": x.full_name, "espn": str(x.espn_id).split(".")[0],
                                                         "id": x.gsis_id if isinstance(x.gsis_id, str) else None}
    seen = {}
    for x in (rr.itertuples() if roster else []):
        seen.setdefault(f"{x.team}|{abbrev(x.full_name)}", set()).add(full_key(x.team, x.full_name))
    try:
        starters = starter_index(bmap, d, s, prior, r, kickoff_iso)
    except Exception as ex:   # keep the depth-chart starters if the snap feed changes shape
        soft_fail("starters by snaps", ex)
        starters = {full_key(k.split("|")[0], e["starter"]): {**e, "key": k} for k, e in bmap.items()}
    try:
        kp = key_players(p, week, r) if p is not None else old.get("keyPlayers", {})
    except Exception:
        kp = old.get("keyPlayers", {})
    tables = {"season": season, "week": week, "builtAt": iso(), "statsAt": stats_at, "teams": teams, "player_prior": prior, "keyPlayers": kp,
              "top10": top, "backup_map": bmap, "roster": roster, "v": TABLES_V, "starters": starters,
              "twins": sorted(k for k, v in seen.items() if len(v) > 1),
              "names": {full_key(k.split("|")[0], v["full"]): k for k, v in prior.items()},
              "ok": bool(teams) and bool(prior)}
    if not tables["ok"] and old.get("ok"):
        old["staleNote"] = "nflverse refresh failed — using last good tables"
        return old
    save_json(TABLES, tables, compact=True)
    return tables


def load_tables():
    t = load_json(TABLES, {}) or {}
    t["_injHist"] = load_json(os.path.join(C.STATE, "injury_history.json"), {}) or {}
    return t
