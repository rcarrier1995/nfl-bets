"""Us against the odds (Rick 2026-12-29: "compare our win% vs predictions or sportsbook ... so we can show we are doing better
than the odds"). The top box of the Edge tab reads board["oddsRace"].

Two comparisons, always on games that have a sportsbook moneyline:
  the race       this season's win % of the Locks, of every Edge pick, and of the sportsbook's favorite
  the fair test  how many Locks won against how many the odds themselves expected to win. Locks are the surest games, and every
                 one so far was the sportsbook's favorite too, so their win % alone would flatter us
Both are also counted on the picks saved before kickoff only ("saved"): early weeks were rebuilt afterwards.

Odds: nflverse's closing moneylines (the daily games.csv), or our own last pregame sportsbook average (state/kickoff.json)
until that file has the game. The bookmaker's cut is taken out. Kept in state/odds_close.json. A game without odds is left out
and counted in "missing". Info only: never changes a pick, grade, price or call."""
import os

from . import config as C, edgetrack as ET, kickfile as KF, lab
from .fetch import load_json, read_csv, save_json

FILE = os.path.join(C.STATE, "odds_close.json")
CSV = os.path.join(C.CACHE, "nflverse", "games.csv")
ABBR = {"LA": "LAR", "WAS": "WSH"}


def implied(ml):
    ml = float(ml)
    return -ml / (100 - ml) if ml < 0 else 100 / (100 + ml)


def fair_home(home_ml, away_ml):
    """The home team's chance in the odds, with the bookmaker's cut taken out (percent)."""
    h, a = implied(home_ml), implied(away_ml)
    return round(100 * h / (h + a), 1)


def from_csv(G, season):
    out = {}
    for r in G[(G.season == season) & G.home_moneyline.notna() & G.away_moneyline.notna() & G.result.notna()].to_dict("records"):
        out[f"{int(r['week'])}|{ABBR.get(r['home_team'], r['home_team'])}|{ABBR.get(r['away_team'], r['away_team'])}"] = fair_home(r["home_moneyline"], r["away_moneyline"])
    return out


def closing(board):
    """{"week|home|away": home chance in the closing odds} for this season's games."""
    season, st = board.get("season"), load_json(FILE, {}) or {}
    old = st.get("games") or {} if st.get("season") == season else {}
    new = dict(old)
    kick = load_json(KF.FILE, {}) or {}
    for g in board.get("games") or []:
        k, T = f"{board.get('week')}|{g.get('home')}|{g.get('away')}", (kick.get(str(g.get("id"))) or {}).get("teams") or {}
        p = (T.get(g.get("home")) or {}).get("bookP")
        if g.get("state") == "post" and k not in new and p is not None:
            new[k] = p
    if os.path.exists(CSV):
        new.update(from_csv(read_csv(CSV), season))
    if new != old:
        save_json(FILE, {"season": season, "games": new}, compact=True)
    return new


def count(rows, odds):
    """rows: [(key, home, pick, won)]. Our record, what the odds expected of the same picks, and the favorite's record."""
    t = {"w": 0, "l": 0, "exp": 0.0, "fav": [0, 0]}
    for k, home, pick, won in rows:
        h = odds.get(k)
        if h is None:
            continue
        t["w" if won else "l"] += 1
        t["exp"] += (h if pick == home else 100 - h) / 100
        if h != 50:
            t["fav"][0 if ((pick == home) == won) == (h > 50) else 1] += 1      # home won = we picked home and hit, or away and missed
    t["exp"] = round(t["exp"], 1)
    return t


def summary(board, L, backtest):
    odds, season = closing(board), board.get("season")
    key = lambda w, h, a: f"{w}|{h}|{a}"
    edge = []
    for r in ET._rows(season):
        x = ET.game_line(r)
        if x["pick"] and x["r"] in ("W", "L"):
            edge.append((key(r.get("week"), r["home"], r["away"]), r["home"], x["pick"], x["r"] == "W", x["rb"]))
    locks = [(key(*k), k[1], x["pick"], x["r"] == "W", x["rb"]) for k, x in lab.locks(season, L, backtest).items() if x["gr"] != "cb"]
    part = lambda saved: {"locks": count([r[:4] for r in locks if not (saved and r[4])], odds),
                          "edge": count([r[:4] for r in edge if not (saved and r[4])], odds)}
    board["oddsRace"] = {**part(False), "saved": part(True), "missing": sum(r[0] not in odds for r in edge)}
