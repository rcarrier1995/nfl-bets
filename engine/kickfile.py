"""Everything the app knew about a game just before kickoff, kept so it can still be reviewed during and after the game
(Rick 2026-12-27: "make sure that all game data and everything is available to review for every game").

The board is rebuilt from scratch every run, and the pregame-only parts (who fills in for the injured, the matchup box,
the Edge's notes, the price-and-line chart, the starter check, each team's price and feeds) used to disappear at kickoff.
Every run saves them for games that haven't started; live and finished games get the last save back. Display only:
picks, grades and calls never read this file.
"""
import os
from datetime import timedelta

from . import config as C
from .board import parse_dt
from .fetch import iso, load_json, save_json

FILE = os.path.join(C.STATE, "kickoff.json")
KEEP_DAYS = 12
EDGE = ("notes", "fill", "qbIn", "matchup", "mlines")
GAME = ("hist", "bookRangeLine", "startCheck", "qbStart", "rest")
TEAM = ("price", "bid", "call", "buyAt", "dayLo", "dayHi", "bookP", "bookGap", "books", "poly", "polyLine", "fpi", "fpiNote", "news")


def pack(g, now):
    t = g.get("teams") or {}
    return {"at": iso(now), "kickoff": g.get("kickoff"),
            "edge": {k: g["edge"][k] for k in EDGE if (g.get("edge") or {}).get(k)},
            "lab": {k: g["lab"][k] for k in EDGE if (g.get("lab") or {}).get(k)},      # Test tab
            "game": {k: g[k] for k in GAME if g.get(k)},
            "teams": {c["team"]: {k: c[k] for k in TEAM if c.get(k) is not None} for c in t.values() if c.get("team")}}


def run(board, now):
    st = load_json(FILE, {}) or {}
    for g in board.get("games") or []:
        gid = str(g.get("id"))
        old = st.get(gid)
        if g.get("state") == "pre":
            new = pack(g, now)
            if old and not new["edge"]:      # the Edge step failed this run: keep what it said before
                new["edge"] = old.get("edge") or {}
            if old and not new["lab"]:
                new["lab"] = old.get("lab") or {}
            if old and not new["game"].get("hist") and (old.get("game") or {}).get("hist"):
                new["game"]["hist"] = old["game"]["hist"]
            for t, k in ((old or {}).get("teams") or {}).items():      # no price this run: keep the last one
                if new["teams"].get(t, {}).get("price") is None and k.get("price") is not None:
                    new["teams"][t] = k
            st[gid] = new
        elif old:
            for key in ("edge", "lab"):
                for k, v in (old.get(key) or {}).items() if g.get(key) else ():
                    g[key].setdefault(k, v)
            for k, v in (old.get("game") or {}).items():
                if not g.get(k):
                    g[k] = v
            g["kick"] = {"at": old.get("at"), "teams": old.get("teams") or {}}
    cut = now - timedelta(days=KEEP_DAYS)
    save_json(FILE, {k: v for k, v in st.items() if (parse_dt(v.get("kickoff")) or now) > cut}, compact=True)
