"""Core checks for Section 16. Run: python -m pytest -q tests  (or python tests/test_core.py)"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine import combos, injuries as I, model as M  # noqa


def L(g, t, f, p, call="Pass"):
    leg = {"gameId": g, "team": t, "opp": "", "fair": f, "price": p, "call": call, "state": "pre"}
    leg["tags"] = combos.leg_label(leg)
    return leg


def test_wait_example():
    c = M.classify(70, 60)
    assert c["call"] == "Wait" and c["edge"] == 8.0 and c["buyAt"] == 53


def test_value_and_pass():
    assert M.classify(80, 60)["call"] == "Value"
    assert M.classify(62, 65)["call"] == "Pass"


def test_fee_is_two_cents_inside_range():
    assert all(M.fee_cents(p) == 2.0 for p in (1, 40, 50, 70, 85, 99))


def test_spread_to_fair():
    fa, fb, _ = M.fair_pair(6.0)       # 6-pt favourite -> ~69-70c with the fitted k=1.15
    assert 68 <= fa <= 71 and abs(fa + fb - 100) < 0.01


def test_injury_not_double_counted():
    qb = [{"team": "X", "player": "Q B", "short": "Q.B", "pos": "QB", "status": "Out", "starter": True}]
    pts, notes = M.injury_pts(qb, baseline_inj=[], line_move=0.5)
    assert pts == 0.0 and notes == ["Q.B out (priced in)".replace("Q.B", "QB Q.B")]   # pregame QB-out always priced in
    wr = [{"team": "X", "player": f"P{i}", "short": f"P{i}", "pos": p, "status": "Out", "starter": True}
          for i, p in enumerate(("WR", "CB"))]
    assert M.injury_pts(wr, baseline_inj=[], line_move=0.5)[0] == -3.0      # fresh news, line hasn't moved
    assert M.injury_pts(wr, baseline_inj=[], line_move=3.0)[0] == 0.0       # line already moved
    assert M.injury_pts(wr, baseline_inj=wr, line_move=0.0)[0] == 0.0       # already out Thursday


def test_combo_exhaustive_16_and_picks_cheap_side(monkeypatch):
    from engine import config as C
    monkeypatch.setattr(C, "combo_markup", C._old_markup)   # tests the search, not the markup
    games = [(L("LVDEN", "DEN", 93, 90), L("LVDEN", "LV", 7, 11)),
             (L("JAXNYG", "NYG", 80, 78), L("JAXNYG", "JAX", 20, 23)),
             (L("MINSF", "SF", 81, 81), L("MINSF", "MIN", 19, 20)),
             (L("CINWSH", "WSH", 36, 28), L("CINWSH", "CIN", 64, 73))]
    r = combos.search(games, (4,))["4"]
    assert r["checked"] == 16
    teams = [l["team"] for l in r["combo"]["legs"]]
    assert teams == ["DEN", "NYG", "SF", "WSH"]
    assert abs(r["combo"]["hit"] - 21.7) < 0.1 and abs(r["combo"]["cost"] - 15.9) < 0.1
    assert r["combo"]["cost"] <= r["combo"]["maxPay"]


def test_shoe_in_only_at_70():
    for f in (40, 33, 22, 69.9):
        assert "Shoe-in" not in combos.sanitize({"fair": f, "tags": ["Shoe-in"]})["tags"]
    assert "Shoe-in" in combos.sanitize({"fair": 70, "tags": []})["tags"]


def test_pass_leg_allowed_and_tagged():
    assert "Pass single" in L("x", "A", 60, 50)["tags"]


def test_injury_worked_examples():
    q2 = I.time_factor(I.seconds_left(2, "7:30"))
    q1 = I.time_factor(I.seconds_left(1, "7:30"))
    wr = -2.0 * I.reliance_factor("WR", 0.25)
    assert -1.6 < wr * q2 < -1.3          # ~ -1.4 -> watch only
    assert -2.0 < wr * q1 < -1.8          # ~ -1.9 -> cut ~5c
    assert abs(I.matchup_factor("CB", {"passShare": 0.65}) - 1.09) < 1e-6
    assert -2.6 < -3.5 * q2 < -2.4        # QB out Q2 ~ -2.5


def test_combine_not_summed():
    imps = [{"impact": -2.0}, {"impact": -1.5}, {"impact": -1.0}]
    assert I.combine(imps) == -2.75
    assert I.combine([{"impact": -3.0}, {"impact": -3.0}]) == -3.0


def test_injury_confirmation_gate():
    plays = [{"q": 1, "clock": "10:00", "text": "X run. NYG-A.Bee was injured during the play.", "type": "Rush", "team": "NYG"},
             {"q": 2, "clock": "9:00", "text": "pass to C.Dee", "type": "Pass", "team": "NYG"}]
    ev = I.track_injuries(plays, 2, False, lambda a: a)
    assert ev[0]["state"] == "watch"                 # never fire on first mention
    ev = I.track_injuries(plays, 3, False, lambda a: a)
    assert ev[0]["state"] == "confirmed"             # no return by end of next quarter


def test_replay_live_plus_upcoming_combo():
    from tests.replay import replay
    b = replay()
    r = b["combos"]["standard"]["4"]
    assert b["combos"]["poolGames"] == 4               # 2 live + 2 scheduled, no finals
    assert r["checked"] == 16
    best = r.get("combo") or r.get("closest")
    assert best and len(best["legs"]) == 4
    assert {l["state"] for l in best["legs"]} == {"in", "pre"}   # live + upcoming mixed
    if r.get("combo"):
        assert r["combo"]["edge"] > 0
    else:
        assert r["none"] is True                         # never forced
    assert all(l["state"] != "post" for l in b["combos"]["pool"])


def test_slow_price_detects_kalshi_lag():
    from datetime import datetime, timezone, timedelta
    from engine.lag import detect
    now = datetime(2026, 11, 22, 17, 0, tzinfo=timezone.utc)
    t = lambda m: (now - timedelta(minutes=m)).isoformat()
    rows = [[t(50), -3.0, 40, 62], [t(5), -6.0, 40, 63]]       # home moved 3 pts, Kalshi +1c
    lag = detect(rows, now)
    assert lag and lag["side"] == "home"
    rows = [[t(50), -3.0, 40, 62], [t(5), -6.0, 33, 69]]       # Kalshi kept up
    assert detect(rows, now) is None


def test_combos_any_size_from_two():
    from engine import combos as CB
    pool = [({"gameId": str(i), "team": f"A{i}", "fair": 60, "price": 55},
             {"gameId": str(i), "team": f"B{i}", "fair": 40, "price": 45}) for i in range(5)]
    r = CB.search(pool)
    assert sorted(map(int, r)) == [2, 3, 4, 5]
    assert r["2"]["checked"] == 10 * 4


def test_best_time_lines():
    from engine.timing import best_time, threshold
    assert threshold(70) == 53                     # 70 - 53 - 2 = 15
    assert best_time({"state": "pre", "price": 50, "call": "Value", "edge": 18, "fair": 70}).startswith("Now")
    assert best_time({"state": "pre", "price": 60, "call": "Wait", "edge": 9, "fair": 71, "buyAt": 54}) == "When it drops to 54¢ before kickoff — phone alert"
    assert best_time({"state": "pre", "price": 60, "call": "Pass", "edge": 0, "fair": 62}) == "Only at 45¢ or less"
    assert best_time({"state": "pre", "price": 5, "call": "Pass", "edge": 0, "fair": 10}) == "No price works"
    assert best_time({"state": "in", "price": 40, "alertsOff": "late Q4"}).startswith("Too late")
    assert best_time({"state": "post"}) is None


def test_news_alerts_once_and_seeded():
    from datetime import datetime, timezone
    from engine import run as R
    sent = []
    R.P.send = lambda t, b, **k: sent.append(t)
    now = datetime(2026, 11, 22, 15, 0, tzinfo=timezone.utc)
    c = lambda t, side: {"gameId": "1", "team": t, "state": "pre", "price": 60, "fair": 62, "key": t, "liveLines": []}
    g = {"id": "1", "short": "A @ B", "away": "A", "home": "B", "state": "pre", "kickoff": "2026-11-23T18:00Z",
         "injuries": [], "teams": {"away": c("A", "away"), "home": c("B", "home")}}
    board = {"games": [g], "calls": [g["teams"]["away"], g["teams"]["home"]]}
    rs = {}
    g["injuries"] = [{"team": "A", "pos": "WR", "player": "Old News", "status": "Out", "starter": True}]
    R.news_alerts(board, rs, now)
    assert sent == []                                   # first run only records
    g["injuries"].append({"team": "A", "pos": "QB", "player": "Joe Q", "status": "Out", "starter": True})
    R.news_alerts(board, rs, now)
    R.news_alerts(board, rs, now)
    assert len(sent) == 1 and "Joe Q" in sent[0]


def test_odds_consensus_and_spread():
    from engine.odds import consensus_from, spread_from_p
    from engine.model import fair_pair
    ev = [{"home_team": "Denver Broncos", "away_team": "Las Vegas Raiders", "commence_time": "x",
           "bookmakers": [{"key": "pinnacle", "markets": [{"key": "h2h", "outcomes": [
               {"name": "Denver Broncos", "price": -300}, {"name": "Las Vegas Raiders", "price": 250}]}]},
                          {"key": "fanduel", "markets": [{"key": "h2h", "outcomes": [
               {"name": "Denver Broncos", "price": -320}, {"name": "Las Vegas Raiders", "price": 260}]}]}]}]
    c = consensus_from(ev)["LV@DEN"]
    assert c["books"] == 2 and c["pinnacle"] and 0.72 < c["pHome"] < 0.76
    sp = spread_from_p(c["pHome"])
    assert sp < 0                                   # home favoured
    h, a, _ = fair_pair(-sp)                        # home margin = -spread; round-trips
    assert abs(h - c["pHome"] * 100) < 0.6


def test_index_stamp_current():
    from engine.stamp import stamp
    assert stamp(write=False) == [], "run: python -m engine.stamp"


def test_combo_markup_estimate():
    from engine import config as C
    assert C.combo_markup(1) == 1.0 and C.combo_markup(2) == C.COMBO_MARKUP == C.combo_markup(10)   # ~26% (review 2026-11-23)
    assert C.combo_markup(12) > C.COMBO_MARKUP
    legs = [L(i, f"T{i}", 80, 60) for i in range(9)]
    card = combos.card_from(legs, 80 ** 9 / 100 ** 8, 60 ** 9 / 100 ** 8)
    assert card["est"] > card["cost"] and abs(card["edge"] - (card["maxPay"] - card["est"])) <= 0.011


def test_our_live_wp_sane():
    from engine import profiles as PF
    if not PF._wp_cache():
        return
    up = PF.live_wp(0.5, 14, 300, True, 40, 0)
    down = PF.live_wp(0.5, -14, 300, True, 40, 0)
    even = PF.live_wp(0.7, 0, 3500, None, 75, 0)
    assert up > 0.95 and down < 0.05 and 0.6 < even < 0.8


def test_no_pushes_from_local_runs(monkeypatch):
    import importlib
    from engine import push as P
    importlib.reload(P)          # another test swaps P.send for a recorder
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("NFL_PUSH", raising=False)
    assert P.send("t", "b") is False


def test_matchup_lines_use_real_ranks():
    from engine import profiles as PF
    PF._prof = {"AAA": {"rank": {"passOff": 2, "passDef": 10, "rushOff": 16, "rushDef": 16, "sackRate": 16, "sackAllowed": 16,
                                 "stuffRate": 16, "stuffAllowed": 16, "q4For": 16, "q4Against": 16, "q1For": 16,
                                 "q1Against": 16, "h2h1": 2}, "fumLuck": 0, "h2h1": 0.1},
                "BBB": {"rank": {"passOff": 20, "passDef": 30, "rushOff": 16, "rushDef": 16, "sackRate": 16, "sackAllowed": 16,
                                 "stuffRate": 16, "stuffAllowed": 16, "q4For": 16, "q4Against": 16, "q1For": 16,
                                 "q1Against": 16, "h2h1": 16}, "fumLuck": 0, "h2h1": 0}}
    PF._stud = {"rows": []}
    out = PF.matchup_lines("AAA", "BBB")
    assert any("AAA pass attack (2nd) vs BBB pass D (30th)" in x for x in out)
    assert PF.adjust_pts("AAA", "BBB") == (0.0, [])
    PF._prof = PF._stud = None


def test_sell_check():
    from engine import model as M
    assert M.sell_check(60, 80)["edge"] == 18.0      # 80 - 60 - 2c fee
    assert M.sell_check(60, 75) is None               # 13c, under the 15c bar
    assert M.sell_check(None, 80) is None and M.sell_check(60, None) is None


def test_search_safe_prefers_winners(monkeypatch):
    from engine import config as C
    monkeypatch.setattr(C, "combo_markup", C._old_markup)
    from engine import combos as CB
    mk = lambda gid, t, f, p: {"gameId": gid, "team": t, "opp": "X", "fair": f, "price": p, "state": "pre"}
    pool = [(mk(1, "A", 80, 78), mk(1, "a", 20, 22)),
            (mk(2, "B", 62, 50), mk(2, "b", 38, 50)),   # big value but less likely
            (mk(3, "C", 75, 74), mk(3, "c", 25, 26)),
            (mk(4, "D", 45, 30), mk(4, "d", 55, 70))]   # nothing at 60%+
    r = CB.search_safe(pool)
    c = r["2"]["combo"]
    assert {l["team"] for l in c["legs"]} == {"A", "C"}      # highest hit that still fits max pay
    assert all(l["fair"] >= 60 for l in c["legs"])
    assert c["est"] <= c["maxPay"]


def test_expert_stats_profit_at_price():
    from engine import experts as E
    st = {"weeks": {"2026-w1": {"cbs": {"su": {"experts": ["A", "B"], "games": [
        {"away": "X", "home": "Y", "picks": {"A": {"team": "X", "line": "+200"}, "B": {"team": "Y", "line": "-250"}}}]}}}},
          "results": {"2026-w1": {"X@Y": "X"}}}
    s = E.stats(st)["experts"]
    assert s["A"]["w"] == 1 and abs(s["A"]["profit"] - 2.0) < 0.01     # +200 underdog paid 2 units
    assert s["B"]["w"] == 0 and s["B"]["profit"] == -1.0
    assert s["A"]["dog"][:2] == [1, 1] and s["B"]["fav"][:2] == [1, 0]


def test_watch_track_fade_bets_other_side(tmp_path, monkeypatch):
    from engine import watch as W
    monkeypatch.setattr(W, "LOG", str(tmp_path / "log.json"))
    g = {"id": "1", "short": "A @ B", "state": "pre", "teams": {"away": {"team": "A", "price": 30}, "home": {"team": "B", "price": 72}},
         "watch": [{"team": "B", "tag": W.TAGS["hot"], "kind": "fade", "why": "x"}, {"team": "B", "tag": W.TAGS["qbwr"], "kind": "good", "why": "y"}]}
    b = {"season": 2026, "week": 12, "games": [g]}
    W.track(b)
    g["state"], g["result"] = "post", {"winner": "A", "tie": False}
    out = W.track(b)["live"]
    assert out[W.TAGS["hot"]]["w"] == 1 and out[W.TAGS["hot"]]["price"] == 30      # bet on A at A's price
    assert out[W.TAGS["qbwr"]]["w"] == 0 and out[W.TAGS["qbwr"]]["n"] == 1
    assert W._pct_rank({"x": 1, "y": 2, "z": 3})["z"] > W._pct_rank({"x": 1, "y": 2, "z": 3})["x"]


def test_top_combos_under_10c_and_spread_out():
    from engine import topcombos as T
    legs = []
    for i in range(12):
        p = 60 + i * 2
        legs.append({"gameId": str(i), "team": f"F{i}", "opp": f"D{i}", "price": p, "fair": p + 1, "est": p + 1, "dog": False, "why": []})
        legs.append({"gameId": str(i), "team": f"D{i}", "opp": f"F{i}", "price": 100 - p, "fair": 99 - p, "est": 99 - p, "dog": True, "why": []})
    cheap = T.pick(legs, "cheap")
    assert len(cheap) == 3 and all(c["cost"] <= 10 for c in cheap)
    assert all(len({l["gameId"] for l in c["legs"]}) == c["size"] for c in cheap)        # one leg per game
    assert not any(l["dog"] for c in cheap for l in c["legs"])                           # no longshots
    assert cheap[1]["reused"] < cheap[1]["size"]
    assert all(c["conf"] in ("A", "B", "C", "F") for c in T.pick(legs, "value"))


def test_backfilled_snapshots_repriced_with_current_model():
    from engine import backtest as BT, learning as LR
    snaps = {"2026-w11|1": {"backfilled": True, "spreadHome": -16.5, "home": "BUF", "away": "MIA",
                            "teams": {"BUF": {"fair": 78.8, "price": 91, "confidence": {"level": "B"}},
                                      "MIA": {"fair": 21.2, "price": 9, "confidence": {"level": "A"}}}}}
    assert BT.refresh_backfilled(snaps) == ["2026-w11|1"]
    t = snaps["2026-w11|1"]["teams"]
    assert t["BUF"]["fair"] == 92.0 and t["MIA"]["confidence"]["level"] == "F"
    assert BT.refresh_backfilled(snaps) == []          # idempotent
    L = {"graded": {"2026-w11|1": {"season": 2026, "week": 11}}, "windows": [{"season": 2026, "week": 11}, {"season": 2026, "week": 10}]}
    assert LR.regrade(L, ["2026-w11|1"]) == 1 and not L["graded"] and len(L["windows"]) == 1


def test_stale_line_turns_buy_into_check_the_line():
    from datetime import datetime, timezone, timedelta
    from engine import lag
    now = datetime(2026, 11, 29, 12, tzinfo=timezone.utc)
    iso = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
    g = {"book": "DraftKings", "spreadHome": -3.0}
    c = {"call": "Value", "price": 40.0, "bid": 39.0, "fee": 2.0, "buyAt": 40, "why": "x"}
    rows = [[iso(now - timedelta(hours=8)), -3.0, 60, 46], [iso(now), -3.0, 60, 40]]
    lag.line_check(g, c, "home", rows, now)
    assert c["call"] == "Wait" and c["buyAt"] == 29 and "no consensus" in c["why"] and "Kalshi fell 6" in c["why"]
    c2 = {"call": "Value", "price": 40.0, "bid": 39.0, "fee": 2.0}
    lag.line_check({"book": "Consensus of 9 books", "spreadHome": -3.0}, c2, "home", rows[-1:], now)
    assert c2["call"] == "Value" and "lineCheck" not in c2


def test_price_archive_appends_only_changes(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    from engine import archive as AR
    monkeypatch.setattr(AR, "FILE", str(tmp_path / "a.json"))
    g = {"id": "1", "away": "A", "home": "H", "kickoff": "k", "state": "pre", "espnSpread": -3, "total": 44.5,
         "teams": {"away": {"price": 40, "fair": 41}, "home": {"price": 61, "fair": 59}}}
    b = {"season": 2026, "week": 12, "games": [g]}
    now = datetime(2026, 11, 24, tzinfo=timezone.utc)
    AR.record(b, now); AR.record(b, now)
    g["teams"]["away"]["price"] = 38
    AR.record(b, now)
    g.update(state="in", period=1, clock="9:00", score={"away": 7, "home": 0})
    g["teams"]["away"]["liveFair"] = 55
    A = AR.record(b, now)
    assert len(A["1"]["pre"]) == 2 and A["1"]["pre"][0][1] == 40 and A["1"]["pre"][-1][1] == 38
    assert A["1"]["live"][0][3:5] == [7, 0]


def test_markup_shrinks_for_pricey_combos():
    # Rick's real quote: JAX+CIN+DAL legs 61.2c, Robinhood 60.1c -> near-zero markup on favourite combos
    from engine import config as C
    assert C.combo_markup(3, 61.2) < 1.03 and C.combo_markup(3, 5) > 1.15


def test_sanity_holds_bad_data():
    """Review 2026-11-25: odd prices or a stuck week put calls on hold instead of guessing."""
    import copy
    import json
    from datetime import datetime, timezone, timedelta
    from engine import sanity as SN
    now = datetime(2026, 11, 25, 4, 0, tzinfo=timezone.utc)
    g = lambda i, a, h, ko, st="pre": {"id": i, "away": a, "home": h, "kickoff": ko, "state": st}  # noqa
    c = lambda i, t, p, call="Value": {"key": f"w|{i}|{t}", "gameId": i, "team": t, "price": p, "state": "pre", "call": call}  # noqa
    good = {"week": 12, "games": [g("1", "GB", "LAR", "2026-11-26T01:00Z"), g("2", "CHI", "DET", "2026-11-26T18:00Z")],
            "calls": [c("1", "GB", 45), c("1", "LAR", 56, "Wait"), c("2", "CHI", 53), c("2", "DET", 47)],
            "top3": ["w|1|GB", "w|2|CHI"], "alerts": []}
    b = copy.deepcopy(good)
    assert SN.apply(b, now) == [] and b["dataCheck"]["ok"] and b["calls"][0]["call"] == "Value"
    b = copy.deepcopy(good)
    b["calls"][2]["price"] = 150
    probs = SN.apply(b, now)
    assert probs and b["calls"][2]["call"] == "Pass" and b["calls"][2]["dataHold"]
    assert b["calls"][0]["call"] == "Value" and b["top3"] == ["w|1|GB"]      # other game untouched
    b = copy.deepcopy(good)
    b["calls"][0]["price"] = 20                                                # 20 + 56 = 76c: off
    assert SN.apply(b, now) and b["calls"][1]["call"] == "Pass"
    b = copy.deepcopy(good)                                                    # week stuck: all final 3+ days ago
    for x in b["games"]:
        x["state"] = "post"
    later = now + timedelta(days=4)
    assert any("ended" in p for p in SN.apply(b, later))
    b = copy.deepcopy(good)
    b["games"][1]["home"] = "GB"
    assert any("twice" in p for p in SN.apply(b, now)) and all(x["call"] == "Pass" for x in b["calls"])
    b = json.load(open(os.path.join(os.path.dirname(__file__), "..", "docs", "data", "board.json")))
    SN.check(b, datetime.fromisoformat(b["generatedAt"].replace("Z", "+00:00")))   # live board shape works


def test_alarm_buzzes_once(tmp_path, monkeypatch):
    from engine import alarm as AL
    sent = []
    monkeypatch.setattr(AL, "FILE", str(tmp_path / "alarm.json"))
    monkeypatch.setattr(AL.P, "send", lambda t, b, **k: sent.append(t) or True)
    for _ in range(5):
        AL.tick_result(False)
    assert sent == ["App problem: updates failing"]
    AL.tick_result(True)
    AL.tick_result(True)
    assert sent[-1] == "App is updating again" and len(sent) == 2
    AL.data(["odd price for GB"])
    AL.data(["odd price for GB"])
    AL.data([])
    assert sent[2:] == ["Data looks off — calls on hold", "Data looks right again"]


def test_thin_market_note():
    from engine.board import thin_note
    assert thin_note(56, 55, 266000) is None                       # normal NFL market: quiet
    assert "sell only 37" in thin_note(42, 37, 500000)             # wide buy/sell gap
    assert "6,200 traded" in thin_note(50, 49, 6200)               # few trades
    assert thin_note(None, None, None) is None


def test_game_day_alert_and_gap_push(monkeypatch):
    from datetime import datetime, timezone
    from engine import run as R
    g = {"id": "1", "state": "pre", "kickoff": "2026-11-29T18:00Z"}
    calls = [{"key": "k|JAX", "team": "JAX", "opp": "TEN", "gameId": "1", "state": "pre", "price": 90, "fair": 88, "call": "Pass"},
             {"key": "k|TEN", "team": "TEN", "opp": "JAX", "gameId": "1", "state": "pre", "price": 11, "fair": 12, "call": "Pass",
              "bookP": 20.0, "bookGap": 9.0}]
    board = {"games": [g], "calls": calls, "topCombos": {"thisWeek": {"cheap": [{"legs": [{"team": "JAX"}, {"team": "CIN"}], "cost": 8.2, "oneIn": 9}]}}}
    sun = datetime(2026, 11, 29, 17, 0, tzinfo=timezone.utc)          # 11 AM Central, game day
    lines = R.top3_message(board, sun)
    assert lines[0] == "1 game today" and "JAX A+ 90c" in lines[1] and "JAX+CIN" in lines[-1]
    assert R.top3_message(board, datetime(2026, 11, 27, 17, 0, tzinfo=timezone.utc)) == []   # no game that day
    jobs = R.due_jobs(sun, {}, "2026-w12")
    assert "top3" in jobs and "top3" not in R.due_jobs(datetime(2026, 11, 29, 16, 0, tzinfo=timezone.utc), {}, "2026-w12")
    sent = []
    monkeypatch.setattr(R.P, "send", lambda t, b, **k: sent.append(t))
    rs = {}
    R.gap_alerts(board, rs)
    R.gap_alerts(board, rs)                                            # once per team per price
    assert sent == ["Gap: TEN 11c vs books 20%"]


def test_swing_alerts_push_once_and_grade(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    from engine import run as R
    sent = []
    monkeypatch.setattr(R.P, "send", lambda *a, **k: sent.append(a))
    monkeypatch.setattr(R, "SWING_LOG", str(tmp_path / "s.json"))
    now = datetime.now(timezone.utc)

    def b(wp, state="in"):
        return {"games": [{"id": "1", "short": "CIN @ WSH", "state": state, "home": "WSH", "away": "CIN", "period": 4,
                           "clock": "5:00", "score": {"away": 10, "home": 17},
                           "teams": {"home": {"team": "WSH", "espnWP": wp, "price": 60},
                                     "away": {"team": "CIN", "espnWP": 100 - wp, "price": 41}}}]}
    rs = {}
    for wp in (50, 55, 75):
        R.swing_alerts(b(wp), rs, now)
    assert len(sent) == 1 and "WSH 55% -> 75%" in sent[0][0]
    R.swing_alerts(b(75, "post"), rs, now)
    log = R.load_json(R.SWING_LOG)
    assert log[0]["team"] == "WSH" and log[0]["won"] == 1


def test_drive_odds_file_shape():
    import json, os
    t = json.load(open(os.path.join(os.path.dirname(__file__), "..", "docs", "data", "drive_odds.json")))["t"]
    td, fg, n = t["5|1|goal"]
    assert 60 <= td <= 95 and n > 1000


def test_polymarket_parse_and_gap():
    """Polymarket moneyline -> per-team buy price; 3c+ gap vs Robinhood shown, smaller gaps hidden."""
    from unittest import mock
    from datetime import datetime, timezone
    from engine import feeds as FD
    rows = [{"slug": "nfl-gb-la-2026-11-26", "bestBid": 0.40, "bestAsk": 0.41, "volume24hr": 1000,
             "gameStartTime": "2026-11-26 01:00:00+00"},
            {"slug": "nfl-was-ari-2026-11-29", "bestBid": 0.05, "bestAsk": 0.95, "gameStartTime": None}]  # no real market
    with mock.patch.object(FD, "cached", lambda *a: (rows, False)):
        idx = FD.poly_index()
    assert set(idx) == {frozenset(("GB", "LAR"))}
    assert idx[frozenset(("GB", "LAR"))]["LAR"]["ask"] == 60.0
    g = {"id": "x", "away": "GB", "home": "LAR", "state": "pre",
         "teams": {"away": {"team": "GB", "price": 45.0}, "home": {"team": "LAR", "price": 61.0}}}
    with mock.patch.object(FD, "save_json", lambda *a, **k: None):
        FD.poly_attach(g, idx, datetime(2026, 11, 26, 1, tzinfo=timezone.utc), datetime(2026, 11, 25, tzinfo=timezone.utc))
    assert "4¢ dearer" in g["teams"]["away"]["polyLine"]
    assert g["teams"]["home"]["polyLine"] is None


def test_fpi_missing_stays_missing():
    from engine import feeds as FD
    g = {"state": "pre", "teams": {"away": {"team": "A", "price": 40}, "home": {"team": "B", "price": 60}}}
    FD.fpi_attach(g, {"predictor": {"homeTeam": {"gameProjection": "61.0"}}})   # away side missing
    assert g["teams"]["home"]["fpi"] is None and g["teams"]["away"]["fpi"] is None


def test_sportsbook_mode():
    """Sports Book mode: American odds -> implied %, Buy/Wait/Pass vs the book's odds, ESPN moneyline parse."""
    from engine.board import espn_ml
    assert M.american_imp(-150) == 60.0 and M.american_imp("+150") == 40.0 and M.american_imp(None) is None
    assert M.american_from_p(60) == -150 and M.american_from_p(40) == 150
    assert M.sb_classify(60, -150)["call"] == "Pass"          # fair == book: the vig makes it a Pass
    assert M.sb_classify(60, 200)["call"] == "Value"          # 60% at +200 (33%)
    w = M.sb_classify(50, 110)                                # 50% vs 47.6%... Pass; 58% vs 47.6 -> Wait
    assert w["call"] == "Pass"
    w = M.sb_classify(58, 110)
    assert w["call"] == "Wait" and w["betAt"] >= 135
    assert M.sb_classify(None, -110)["call"] == "Pass" and M.sb_classify(55, None)["imp"] is None
    odds = {"moneyline": {"home": {"close": {"odds": "-141"}}, "away": {"close": {"odds": "+119"}}}}
    assert espn_ml(odds) == {"home": -141, "away": 119}
    assert espn_ml({}) == {}


def test_consensus_best_price():
    from engine.odds import consensus_from
    ev = [{"home_team": "Denver Broncos", "away_team": "Las Vegas Raiders", "bookmakers": [
        {"key": "draftkings", "title": "DraftKings", "markets": [{"key": "h2h", "outcomes": [
            {"name": "Denver Broncos", "price": -200}, {"name": "Las Vegas Raiders", "price": 170}]}]},
        {"key": "fanduel", "title": "FanDuel", "markets": [{"key": "h2h", "outcomes": [
            {"name": "Denver Broncos", "price": -190}, {"name": "Las Vegas Raiders", "price": 160}]}]}]}]
    b = consensus_from(ev)["LV@DEN"]["best"]
    assert b["DEN"] == {"odds": -190, "book": "FanDuel"} and b["LV"] == {"odds": 170, "book": "DraftKings"}


def test_playoff_weeks_get_their_own_numbers():
    from engine import fetch as F
    sb = {"season": {"year": 2026, "type": 3}, "week": {"number": 1},
          "events": [{"id": "1", "season": {"year": 2026, "type": 3}, "week": {"number": 1}},
                     {"id": "pb", "season": {"year": 2026, "type": 3}, "week": {"number": 4}}]}
    tbd = {"id": "t", "season": {"year": 2026, "type": 3}, "week": {"number": 2},
           "competitions": [{"competitors": [{"team": {"abbreviation": "TBD"}}, {"team": {"abbreviation": "TBD"}}]}]}
    sb["events"].append(tbd)
    F.normalize_scoreboard(sb)
    assert sb["week"]["number"] == 19 and sb["events"][0]["week"]["number"] == 19
    assert [e["id"] for e in sb["events"]] == ["1"]                         # Pro Bowl dropped
    F.normalize_scoreboard(sb)                                              # running twice changes nothing
    assert sb["week"]["number"] == 19
    reg = {"season": {"year": 2026, "type": 2}, "week": {"number": 12}, "events": []}
    assert F.normalize_scoreboard(reg)["week"]["number"] == 12
    assert F.week_label(12) == "Week 12" and F.week_label(19) == "Wild Card" and F.week_label(22) == "Super Bowl"
    assert F.ESPN_POST[22] == 5 and F.ESPN_POST[21] == 3


def test_game_day_alert_on_every_game_day(monkeypatch):
    from datetime import datetime, timezone
    from engine import run as R
    monkeypatch.setattr(R, "load_tables", lambda: {"ok": True, "week": 12})
    wed_kick = datetime(2026, 11, 26, 1, 0, tzinfo=timezone.utc)            # Wed 7 PM Central
    fri_kick = datetime(2026, 11, 27, 20, 0, tzinfo=timezone.utc)           # Fri 2 PM Central
    kicks = [wed_kick, fri_kick]
    wed11 = datetime(2026, 11, 25, 17, 0, tzinfo=timezone.utc)              # Wed 11 AM Central
    assert "top3" in R.due_jobs(wed11, {}, "2026-w12", kickoffs=kicks)
    assert "top3" in R.due_jobs(datetime(2026, 11, 27, 17, 5, tzinfo=timezone.utc), {}, "2026-w12", kickoffs=kicks)
    tue11 = datetime(2026, 11, 24, 17, 0, tzinfo=timezone.utc)              # no game Tuesday
    assert "top3" not in R.due_jobs(tue11, {}, "2026-w12", kickoffs=kicks)
    # inactives refresh 90 min before the first kickoff of the day
    assert "inactives" in R.due_jobs(datetime(2026, 11, 27, 18, 35, tzinfo=timezone.utc), {}, "2026-w12", kickoffs=kicks)
    assert "inactives" not in R.due_jobs(datetime(2026, 11, 27, 18, 0, tzinfo=timezone.utc), {}, "2026-w12", kickoffs=kicks)
    # London game 8:30 AM Central: alert at 7 AM, not after kickoff
    lon = datetime(2026, 10, 4, 13, 30, tzinfo=timezone.utc)
    assert "top3" in R.due_jobs(datetime(2026, 10, 4, 12, 5, tzinfo=timezone.utc), {}, "2026-w12", kickoffs=[lon])
    assert "top3" not in R.due_jobs(datetime(2026, 10, 4, 16, 5, tzinfo=timezone.utc), {}, "2026-w12", kickoffs=[lon])
    assert R.next_check(datetime(2026, 11, 25, 20, 0, tzinfo=timezone.utc), kicks) == "Next check: Thu 12pm"
    assert R.next_check(datetime(2026, 11, 26, 20, 0, tzinfo=timezone.utc), kicks) == "Next check: Fri 11am"


def test_lag_study_counts_only_real_gaps():
    from engine import lag_study as L
    A, P = {}, {}
    for i in range(30):
        wk = 12 + i % 3
        # away priced 40 while books say 46 (6c gap); closes at 44; away wins 2 of 3
        A[str(i)] = {"season": 2026, "week": wk, "kickoff": "2026-12-01T18:00Z", "final": [24, 17] if i % 3 else [10, 20],
                     "pre": [["2026-11-30T10:00:00Z", 40.0, 61.0, 1.5, 44.5, 46.0, 54.0],
                             ["2026-12-01T17:50:00Z", 44.0, 57.0, 1.0, 44.5, 46.0, 54.0],
                             ["2026-12-01T19:00:00Z", 60.0, 41.0, 1.0, 44.5, 46.0, 54.0]]}   # after kickoff: ignored
    r = L.study(A, P)
    assert len(r["weeks"]) == 3
    assert r["signals"]["book5"]["n"] == 30 and r["signals"]["book8"]["n"] == 0 and r["signals"]["poly3"]["n"] == 0
    assert r["signals"]["book5"]["avgClv"] == 4.0
    assert r["signals"]["book5"]["holds"] is True and "real edge" in r["summary"]
    assert L.study({}, {})["summary"].startswith("Waiting")


def test_sync_newest_wins_and_quotes_checked():
    import json as J
    from engine import sync as S
    stores, quotes = {}, []
    sf = lambda c: stores.setdefault(c, {"bets": {}, "deleted": {}, "quotes": []})
    msg = lambda d: {"message": J.dumps({"v": 1, "code": "AB12CD34", **d})}
    msgs = [msg({"op": "put", "bet": {"id": "b1", "upd": "2026-11-25T10:00Z", "team": "JAX", "price": 90, "evil": 1}}),
            msg({"op": "put", "bet": {"id": "b1", "upd": "2026-11-25T09:00Z", "team": "JAX", "price": 80}}),   # older: ignored
            msg({"op": "put", "bet": {"id": "b2", "upd": "2026-11-25T10:00Z", "team": "CIN", "price": 150}}),  # bad price
            msg({"op": "put", "bet": {"id": "b3", "upd": "2026-11-25T10:00Z", "team": "DAL", "price": 80}}),
            msg({"op": "del", "id": "b3", "upd": "2026-11-25T11:00Z"}),
            msg({"op": "quote", "quote": {"legs": 9.0, "quote": 11.0, "n": 4, "at": "2026-11-25T12:00Z"}}),
            msg({"op": "quote", "quote": {"legs": 9.0, "quote": 60.0, "n": 4, "at": "2026-11-25T12:01Z"}}),    # typo: ignored
            {"message": J.dumps({"v": 1, "code": "bad", "op": "put", "bet": {"id": "x", "price": 5}})}]
    assert S.apply(msgs, sf, quotes) == {"AB12CD34"}
    st = stores["AB12CD34"]
    assert st["bets"]["b1"]["price"] == 90 and "evil" not in st["bets"]["b1"]
    assert "b2" not in st["bets"] and "b3" not in st["bets"] and st["deleted"]["b3"] == "2026-11-25T11:00Z"
    assert len(quotes) == 1 and quotes[0]["quote"] == 11.0 and len(st["quotes"]) == 1
    assert S.apply([msg({"op": "put", "bet": {"id": "b3", "upd": "2026-11-25T10:30Z", "price": 80}})], sf, quotes) == set()
    assert "b3" not in st["bets"]                                       # deleted later than this edit


def test_sync_ideas_saved_cleaned_once():
    import json as J
    from engine import sync as S
    ideas = []
    m = lambda d, t=1764193200: {"message": J.dumps({"v": 1, "op": "idea", **d}), "time": t}
    msgs = [m({"idea": {"id": "i1", "name": "  Sam  ", "text": "Add  a dark\nmode " + "x" * 700}}),
            m({"idea": {"id": "i1", "name": "Sam", "text": "dup"}}),        # same id: ignored
            m({"idea": {"id": "i2", "text": "hi"}}),                        # too short
            m({"idea": {"id": "i3", "text": "More combos"}})]
    assert S.apply(msgs, lambda c: None, [], ideas) == set()
    assert [i["id"] for i in ideas] == ["i1", "i3"]
    assert ideas[0]["name"] == "Sam" and ideas[0]["text"].startswith("Add a dark mode") and len(ideas[0]["text"]) == 600
    assert ideas[1]["name"] == "Someone" and ideas[1]["at"] == "2025-11-26T21:40:00Z"
    assert S.apply(msgs, lambda c: None, []) == set()                   # no ideas list: still safe


def test_extra_books_parse():
    """TheRundown reply (documented shape) -> de-vigged win % per team, attached to the card as info."""
    from unittest import mock
    from engine import books as BK
    T = BK.Teams({"GB": "Packers", "LAR": "Rams"})
    rd = {"events": [{"teams": [{"team_id": 1, "mascot": "Packers", "is_away": True}, {"team_id": 2, "mascot": "Rams", "is_home": True}],
                      "markets": [{"market_id": 1, "participants": [
                          {"id": 1, "lines": [{"prices": {"19": {"price": 140}}}]},
                          {"id": 2, "lines": [{"prices": {"19": {"price": -160}}}]}]}]}]}
    with mock.patch.object(BK, "_get", lambda *a, **k: rd):
        r = BK.rundown("k", T, ["2026-11-25"])[frozenset(("GB", "LAR"))]["DraftKings"]
    assert r["LAR"] > r["GB"] and abs(r["GB"] + r["LAR"] - 100) < 0.2
    g = {"away": "GB", "home": "LAR", "state": "pre",
         "teams": {"away": {"team": "GB", "price": 46.0}, "home": {"team": "LAR", "price": 58.0}}}
    BK.attach(g, {frozenset(("GB", "LAR")): {"DraftKings": r}})
    assert g["teams"]["away"]["books"] == {"DraftKings": r["GB"]}


def test_extra_books_off_without_keys(monkeypatch, tmp_path):
    from datetime import datetime, timezone
    from engine import books as BK
    for k in BK.KEYS.values():
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(BK, "STATE_FILE", str(tmp_path / "b.json"))
    called = []
    monkeypatch.setattr(BK, "_get", lambda *a, **k: called.append(a) or {})
    now = datetime(2026, 11, 25, tzinfo=timezone.utc)
    assert BK.refresh({"GB": "Packers"}, [datetime(2026, 11, 27, tzinfo=timezone.utc)], now) == {}
    assert not called


def test_quota_schedule(monkeypatch):
    """Rick 2026-11-25: 20 min live, 30 min in the 2 h before kickoff, 9 AM + 6 PM CT otherwise, taps 30 min apart."""
    from datetime import datetime, timedelta, timezone
    from engine import quota as Q
    monkeypatch.delenv("NFL_FORCE_ODDS", raising=False)
    U = timezone.utc
    sun = datetime(2026, 11, 29, 18, 0, tzinfo=U)            # Sunday noon CT kickoff
    games = [(sun, "pre"), (sun + timedelta(hours=7, minutes=20), "pre")]
    # quiet Wednesday: 9 AM CT slot (15:00Z), not again until 6 PM CT
    wed9 = datetime(2026, 11, 25, 15, 5, tzinfo=U)
    assert Q.due(datetime(2026, 11, 25, 1, 0, tzinfo=U), wed9, games, 20, 30)
    assert not Q.due(wed9, wed9 + timedelta(hours=3), games, 20, 30)
    assert Q.due(wed9, datetime(2026, 11, 26, 0, 1, tzinfo=U), games, 20, 30)
    # 8:00 AM CT before any slot: nothing
    assert not Q.due(datetime(2026, 11, 25, 0, 30, tzinfo=U), datetime(2026, 11, 25, 14, 0, tzinfo=U), games, 20, 30)
    # pregame window: 30 min
    t = sun - timedelta(minutes=90)
    assert Q.window(games, t) == "pre"
    assert not Q.due(t - timedelta(minutes=20), t, games, 20, 30)
    assert Q.due(t - timedelta(minutes=31), t, games, 20, 30)
    # live: 20 min
    live = [(sun, "in"), (sun + timedelta(hours=7), "pre")]
    assert Q.due(sun, sun + timedelta(minutes=21), live, 20, 30)
    assert not Q.due(sun, sun + timedelta(minutes=15), live, 20, 30)
    # all games over this week: nothing, even at a slot
    done = [(sun, "post")]
    assert not Q.due(None, datetime(2026, 11, 30, 15, 5, tzinfo=U), done, 20, 30)
    # Refresh tap: allowed after 30 min, skipped inside 30 min
    monkeypatch.setenv("NFL_FORCE_ODDS", "1")
    assert Q.due(wed9, wed9 + timedelta(minutes=31), done, 20, 30)
    assert not Q.due(wed9, wed9 + timedelta(minutes=10), done, 20, 30)


def test_live_book_line():
    from datetime import datetime, timedelta, timezone
    from engine.odds import live_attach
    k = datetime(2026, 11, 29, 18, 0, tzinfo=timezone.utc)
    now = k + timedelta(hours=1)
    g = {"state": "in", "away": "GB", "home": "DET",
         "teams": {"away": {"team": "GB", "price": 40}, "home": {"team": "DET", "price": 61}}}
    cons = {"GB@DET": {"pHome": 0.65, "books": 8, "at": (now - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")}}
    live_attach(g, cons, k, now)
    assert g["teams"]["away"]["liveBookLine"] == "Sportsbooks now (8): GB 35% · Robinhood 5¢ dearer"
    assert g["teams"]["home"]["liveBookLine"] == "Sportsbooks now (8): DET 65% · Robinhood 4¢ cheaper"
    cons["GB@DET"]["at"] = (k - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")   # pregame pull: not live
    live_attach(g, cons, k, now)
    assert g["teams"]["away"]["liveBookLine"] is None


def test_eqwd_boost_rule():
    from engine import watch as WT
    st = {"qb": {"q1": [0.25, 50], "q2": [0.05, 50]}, "dsr": {"AAA": 0.47, "BBB": 0.40}}
    WT._EQ.clear()
    WT._EQ[(2026, 12)] = (st, {"AAA": ("q1", "Al Able"), "BBB": ("q2", "Bo Baker")})
    WT._EQ["at"] = __import__("time").time()
    assert WT.eqwd_team(2026, 12, "AAA", "BBB") == "AAA"
    # listed starter out: no boost
    assert WT.eqwd_team(2026, 12, "AAA", "BBB", [{"player": "Al Able", "status": "Out"}]) is None
    # opponent also qualifies: no boost
    st["qb"]["q2"] = [0.2, 50]
    st["dsr"]["BBB"] = 0.46
    assert WT.eqwd_team(2026, 12, "AAA", "BBB") is None
    assert WT.EQWD_BOOST == 3
    WT._EQ.clear()


def test_mid_tier_combo():
    from engine import topcombos as T
    mk = lambda gid, team, est, price, call="Pass": {"gameId": gid, "team": team, "opp": "X", "price": price, "fair": est,
                                                    "est": est, "call": call, "why": [], "dog": price < 50}
    legs = [mk("g1", "A", 88, 90), mk("g2", "B", 82, 84), mk("g3", "C", 79, 80), mk("g4", "D", 76, 78),
            mk("g5", "E", 68, 64, "Value"), mk("g6", "F", 55, 56), mk("g6", "G", 45, 46), mk("g7", "H", 72, 73)]
    c = T.mid_tier(legs, 4)
    assert [l["team"] for l in c["legs"]] == ["A", "B", "C", "E"] and c["mid"] == "E"
    assert c["allFav"]["teams"] == ["A", "B", "C", "D"]
    assert T.mid_tier(legs[:2], 4) is None


def test_last_call_once_per_game():
    from datetime import datetime, timezone
    from engine import recaps as RC
    now = datetime(2026, 11, 29, 17, 30, tzinfo=timezone.utc)
    g1 = {"id": "g1", "state": "pre", "kickoff": "2026-11-29T18:00Z", "away": "AAA", "home": "BBB"}
    g2 = {"id": "g2", "state": "pre", "kickoff": "2026-11-29T21:25Z", "away": "CCC", "home": "DDD"}
    calls = [{"gameId": "g1", "team": "AAA", "state": "pre", "price": 60.0, "fair": 70.0, "call": "Value"},
             {"gameId": "g1", "team": "BBB", "state": "pre", "price": 42.0, "fair": 30.0, "call": "Pass"},
             {"gameId": "g2", "team": "CCC", "state": "pre", "price": 50.0, "fair": 50.0, "call": "Pass"},
             {"gameId": "g2", "team": "DDD", "state": "pre", "price": 52.0, "fair": 50.0, "call": "Pass"}]
    board = {"games": [g1, g2], "calls": calls}
    rs, sent = {"buySeen": {"g1": ["BBB"]}}, []
    lines = RC.last_call(board, rs, now, lambda t, b: sent.append((t, b)))
    assert any(l.startswith("Still BUY AAA 60c") for l in lines)
    assert any("BBB no longer a Buy: now Pass at 42c" in l for l in lines)
    assert len(sent) == 1 and sent[0][0].startswith("Last call: 1 game")
    assert RC.last_call(board, rs, now, lambda t, b: sent.append((t, b))) == [] and len(sent) == 1
    # nothing worth saying -> no push, but the game is still marked done
    now2 = datetime(2026, 11, 29, 21, 0, tzinfo=timezone.utc)
    assert RC.last_call(board, rs, now2, lambda t, b: sent.append((t, b))) == [] and len(sent) == 1 and "g2" in rs["lastCall"]


def test_weekly_recap(monkeypatch):
    from engine import recaps as RC, edgetrack as ET
    monkeypatch.setattr(ET, "recap_line", lambda season, week: None)   # keep real state/edge_log.json out of this test
    mk = lambda gid, away, home, winner, calls, pf: {"key": f"2026-w13|{gid}", "season": 2026, "week": 13, "away": away, "home": home,
                                                     "winner": winner, "tie": winner is None, "pick": max(calls, key=lambda t: calls[t]["fair"]),
                                                     "pickFair": pf, "final": f"{away} {1 + (winner == away)} — {home} {1 + (winner == home)}", "calls": calls}
    c = lambda call, fair, price: {"call": call, "fair": fair, "price": price}
    g = {"a": mk("g1", "AAA", "BBB", "AAA", {"AAA": c("Value", 62, 50), "BBB": c("Pass", 38, 50)}, 62),
         "b": mk("g2", "CCC", "DDD", "CCC", {"CCC": c("Pass", 20, 22), "DDD": c("Pass", 80, 78)}, 80)}
    for r in g.values():
        r["right"] = r["pick"] == r["winner"]
    L = {"graded": g}
    store = {"bets": {"x": {"kind": "single", "team": "AAA", "gameId": "g1", "price": 50, "qty": 2, "result": "open", "season": 2026, "week": 13},
                      "y": {"kind": "combo", "legs": [{"gameId": "g1", "team": "AAA"}, {"gameId": "g2", "team": "DDD"}],
                            "price": 5, "qty": 100, "result": "open", "season": 2026, "week": 13}}}
    lines = RC.recap_lines(L, 2026, 13, store)
    assert lines[0] == "Picks 1-1" and "Buys 1-0 · +50c per contract" in lines and "A picks 0-1" in lines
    assert "Best: Buy AAA at 50c won (+50c)" in lines and lines[-2].startswith("Worst: DDD (80%) lost")
    assert lines[-1] == "Your bets 1-1 · -$4.00"   # +$1.00 single, -$5.00 combo
    rs, sent = {}, []
    RC.recap(L, 2026, 13, rs, lambda t, b: sent.append(t), store={})
    RC.recap(L, 2026, 13, rs, lambda t, b: sent.append(t), store={})
    assert sent == ["Week 13 recap"]


def _season(week18_home_first=True):
    """The real 2026 season so far would change daily, so: every team's 17 games, made up, with BUF far ahead in the AFC."""
    from engine import seeds as S
    ts = S.TEAMS
    games = []
    for w in range(1, 19):      # round robin: each week pairs every team once
        r = ts[:1] + ts[1:][w - 1:] + ts[1:][:w - 1]
        for k in range(16):
            h, a = r[k], r[31 - k]
            hs, as_ = (40 - ts.index(x) if x != "BUF" else 99 for x in (h, a))
            games.append({"h": h, "a": a, "week": w, "type": "REG", "res": None if w == 18 else (7 if hs > as_ else -7)})
    return games


def test_seeds_locked_and_open():
    from engine import seeds as S
    sched = _season()
    o = S.outlook(sched, 7, 300)
    assert all(sorted(s[s > 0]) == sorted(list(range(1, 8)) * 2) for s in o["seeds"])      # 7 seeds in each conference
    g = next(x for x in sched if x["week"] == 18 and "BUF" in (x["h"], x["a"]))
    x = S.stakes(o, g["h"], g["a"])
    assert x["BUF"]["locked"] == 1 and x["BUF"]["moves"] == 0
    assert S.stakes(o, "BUF", "XXX") == {}


def test_seeds_tiebreak_head_to_head():
    from engine import seeds as S
    import numpy as np
    V, N = np.zeros((32, 32)), np.zeros((32, 32))
    b, m = S.IX["BUF"], S.IX["MIA"]
    V[m, b], N[m, b], N[b, m] = 2, 2, 2
    z = np.zeros(32)
    sim = S._Sim(V, N, z, {k: z for k in ("div", "conf", "sov", "sos")}, z)
    assert sim.best([b, m], False) == m


def test_rest_situations_and_when_it_turns_on():
    from engine import rest as R
    sched = _season()
    g = next(x for x in sched if x["week"] == 18 and "BUF" in (x["h"], x["a"]))
    b = [{"id": "9", "state": "pre", "away": g["a"], "home": g["h"]}]
    s = R.situations(sched, b, {})
    assert s["9"]["BUF"]["kind"] == "one" and s["9"]["BUF"]["pts"] == 7.0
    assert "all but" in s["9"]["BUF"]["text"] and "all but" not in R.situations(sched, b, {"BUF": "*"})["9"]["BUF"]["text"]
    early = [{**x, "res": None if x["week"] >= 10 else x["res"]} for x in sched]
    assert R.situations(early, b, {}) == {}                                        # too early in the season
    assert R.situations([{**x, "res": x["res"] or 3} for x in sched], b, {}) == {}      # season over
    open_ = {"locked": None, "in": 1.0, "moves": .5, "win": {1: .6, 2: .4}, "lose": {2: 1.0}}
    assert R.situation(open_, None, 0) is None                                     # the bye is still in play
    assert R.situation({**open_, "win": {5: 1.0}, "lose": {6: 1.0}}, None, 0)["kind"] == "seed"
    assert R.situation({**open_, "win": {5: 1.0}, "lose": {6: 1.0}}, None, 1) is None
    assert R.situation({**open_, "locked": 0, "in": 0.0}, None, 0) is None         # eliminated teams play


def test_rest_news_reading():
    from engine import rest as R
    def r(h, t="KC", q="Patrick Mahomes", d=""):
        x = R.read_news([{"type": "Story", "published": "2027-01-06T12:00:00Z", "headline": h, "description": d}], t, q, "2027-01-01")
        return x and (x["says"], x["qb"])
    assert r("Patrick Mahomes among Chiefs starters who will sit Week 18 vs. Chargers") == ("rest", True)
    assert r("Chiefs plan to rest key starters in Week 18 with No. 1 seed locked up") == ("rest", False)
    assert r("Chiefs' Patrick Mahomes: Won't start in Week 18") == ("rest", True)
    assert r("Andy Reid says Chiefs will likely rest starters") == ("rest", False)
    assert r("Carolina Panthers Don't Have Plans to Rest Starters", "CAR", "Bryce Young") == ("play", False)
    assert r("Dave Canales: No thought to resting starters now for Panthers", "CAR", "Bryce Young") == ("play", False)
    assert r("Bills will play their starters against Jets", "BUF", "Josh Allen") == ("play", False)
    assert r("Should the Chiefs rest their starters?") == ("maybe", False)
    assert r("Broncos insist they don't care who sits out for Chiefs", "DEN", "Bo Nix") is None
    assert r("Chiefs to rest starters against Broncos", "BUF", "Josh Allen") is None
    assert r("Chiefs to rest starters against Broncos", "DEN", "Bo Nix") is None
    assert r("Chiefs to rest starters against Broncos") == ("rest", False)
    assert r("Patrick Mahomes won't play as Chiefs rest starters in Week 18") == ("rest", True)
    assert r("Bills' Josh Allen will not rest in Week 17", "BUF", "Josh Allen") == ("play", False)
    assert r("Josh Allen (foot) expected to play for Bills", "BUF", "Josh Allen") is None
    assert r("Chiefs' Patrick Mahomes throws 4 TDs in win") is None
    old = {"type": "Story", "published": "2026-12-20T00:00:00Z", "headline": "Chiefs to rest starters"}
    assert R.read_news([old], "KC", "Patrick Mahomes", "2027-01-01") is None


def test_rest_run_reaches_every_part(monkeypatch):
    from datetime import datetime, timezone
    from engine import rest as R, qbstart as QB, edge as E, playoffs as PO
    sched = _season()
    for i, x in enumerate(sched):
        x.update(eid=str(i), hq="q" + x["h"], aq="q" + x["a"])
    g = next(x for x in sched if x["week"] == 18 and "BUF" in (x["h"], x["a"]))
    now = datetime(2027, 1, 9, 12, tzinfo=timezone.utc)
    bg = {"id": "9", "state": "pre", "away": g["a"], "home": g["h"], "kickoff": "2027-01-10T18:00:00Z", "injuries": []}
    board = {"season": 2026, "week": 18, "games": [bg], "nextWeek": [],
             "calls": [{"key": "k", "gameId": "9", "team": "BUF", "state": "pre", "call": "Value"}], "top3": ["k"], "alerts": []}
    monkeypatch.setattr(R, "usual_qb", lambda t, tb: "Josh Allen" if t == "BUF" else None)
    story = lambda h: (lambda u: {"articles": [{"type": "Story", "published": "2027-01-08T12:00:00Z", "headline": h}]})
    ch = R.run(board, {}, now=now, sched=sched, codes={}, get=story("Nothing here"))
    assert [t for _, t, _ in ch if t == "BUF"] and "Nothing announced yet" in bg["rest"]["BUF"]["line"]
    assert R.run(board, {}, now=now, sched=sched, codes={}, get=story("Nothing here")) == []      # one push, not one per run
    st = R.load_json(R.FILE); st["news"] = {}; R.save_json(R.FILE, st)
    ch = R.run(board, {}, now=now, sched=sched, codes={}, get=story("Bills to rest Josh Allen in finale"))
    assert any("Josh Allen is not expected to play" in x for _, _, x in ch)
    assert QB.full_key("Josh Allen") in QB.ruled_out(bg, "BUF")
    assert R.no_buy(board) == 1 and board["calls"][0]["call"] == "Pass" and board["top3"] == []
    s = 1 if g["a"] == "BUF" else -1
    M = {"margin": {"b0": 0, "sd": 12, "w": {}}, "total": {"b0": 40, "sd": 10, "w": {}}}
    d = dict.fromkeys(E.BASE, 0.0)
    f = E.factors(d, d, {**dict.fromkeys(("qb_h", "qb_a", "qbout_h", "qbout_a", "wr_h", "wr_a", "cb_h", "cb_a", "te_h", "te_a"), 0),
                         "neutral": False, "dome": False, "season": 2026, "rest_h" if s < 0 else "rest_a": 7.0})
    assert E.predict(M, f)[0] == 7.0 * s
    played = [{**x, "res": x["res"] or 3, "hq": "backup" if x["week"] == 18 else x["hq"], "aq": "backup" if x["week"] == 18 else x["aq"]} for x in sched]
    assert PO.qb_ids({"season": 2026}, played)["BUF"] == "qBUF"      # the rested QB is still their playoff QB
    board["week"] = 19
    assert R.run(board, {}, now=now, sched=sched, codes={}) == [] and "rest" not in bg


def test_weekly_review_grades_rerun_and_recap_line(monkeypatch):
    from engine import weekreview as WR, recaps as RC
    monkeypatch.setattr("engine.watch.eqwd_team", lambda *a, **k: None)
    monkeypatch.setattr("engine.profiles.adjust_pts", lambda a, h: (0.0, []))
    rec = {"key": "2026-w11|1", "season": 2026, "week": 11, "away": "AAA", "home": "BBB", "winner": "BBB",
           "tie": False, "right": True, "pickFair": 80.0, "pick": "BBB", "final": "AAA 10 — BBB 20",
           "calls": {"AAA": {"call": "Pass", "fair": 20.0, "price": 21.0}, "BBB": {"call": "Pass", "fair": 80.0, "price": 79.0}}}
    L = {"graded": {rec["key"]: rec}, "weekly": [{"season": 2026, "week": 11}], "shrink": {"factor": 1.0}}
    snaps = {rec["key"]: {"spreadHome": -11.0, "inj": {}, "wx": None}}
    rv = WR.attach(L, 2026, 11, snaps)
    assert rv["byGrade"]["A"] == {"n": 1, "won": 1, "lost": 0, "net": 100 - 79 - M.fee_cents(79)}
    assert rv["byCall"]["Pass"]["n"] == 2
    assert rv["rerun"]["games"] == 1 and rv["rerun"]["changed"] == []
    assert rv["learned"].startswith("Learned: A picks 1-0") and "no change" in rv["learned"]
    assert WR.attach(L, 2026, 11, snaps) is None            # once per week
    assert RC.recap_lines(L, 2026, 11)[-1] == rv["learned"]


def test_shrink_needs_backtest(monkeypatch):
    from engine import learning as LR
    recs = {str(i): {"pickFair": 80.0, "right": i % 2 == 0} for i in range(60)}   # favorites hit 50% vs 80%
    monkeypatch.setattr("engine.weekreview.backtest_shrink", lambda f, **k: {"factor": f, "passed": False})
    L = {"graded": recs}
    assert LR.update_shrink(L)["factor"] == 1.0 and "failed the backtest" in L["shrink"]["note"]
    monkeypatch.setattr("engine.weekreview.backtest_shrink", lambda f, **k: {"factor": f, "passed": True})
    assert LR.update_shrink(L)["factor"] < 1.0


def test_team_line_and_week_note():
    from engine import teamtrack as TT
    r = {"team": "DAL", "record": "5-7", "appRight": 4, "appPicked": 9, "upsets": 1, "comebacks": 1, "blown": 2,
         "vsAppWeighted": -10.0, "home": "2-5", "away": "3-2"}
    line = TT.team_line(r)
    assert line.startswith("DAL: 5-7") and "2 blown 4th-quarter leads" in line and "10% less" in line
    L = {"graded": {"k": {"season": 2026, "week": 12, "right": False, "tie": False, "pick": "DAL", "home": "DAL",
                          "away": "PHI", "winner": "PHI", "pickFair": 78.8,
                          "quarters": [{"q": 3, "cumAway": 17, "cumHome": 31}]}}}
    n = TT.week_notes(L, 2026, 12, {"DAL": r})
    assert n.startswith("Team note: PHI beat DAL (79%, A); DAL led by 14 into the 4th")


def test_qbsplit_lean_and_info():
    from engine import qbsplit as QS
    st = {"teams": {"BAL": {"starters": [{"id": "a", "name": "Lamar Jackson", "g": 5, "record": "3-2", "w": 3, "l": 2, "t": 0, "offEpa": 0.06},
                                         {"id": "b", "name": "Jacoby Brissett", "g": 1, "record": "0-1", "w": 0, "l": 1, "t": 0, "offEpa": 0.1}],
                            "offEpa": 0.02, "last": "a"},
                    "HOU": {"starters": [{"id": "c", "name": "C.J. Stroud", "g": 10, "record": "6-4", "w": 6, "l": 4, "t": 0, "offEpa": 0.0}],
                            "offEpa": 0.0, "last": "c"}},
          "qbs": {"a": {"epa": 0.2, "plays": 900, "starts": "70-30"}, "b": {"epa": -0.03, "plays": 700, "starts": "23-51"},
                  "c": {"epa": 0.0, "plays": 900, "starts": "30-20"}}}
    b = QS.qb_info(st, "BAL", "b", "Jacoby Brissett")
    assert b["new"] and b["with"] == "0-1" and b["without"] == "3-2" and b["split"]
    h = QS.qb_info(st, "HOU", "c", "C.J. Stroud")
    assert not h["new"] and not h["split"]
    # Brissett's record (-0.03) is 5 points of EPA/play below BAL's offense (+0.02): lean 0.2 x 5 = 1c toward HOU (home, positive)
    assert QS.lean(b, h) == 1.0
    assert QS.lean(h, h) is None          # no new starter: no lean
    assert QS.qb_info(st, "BAL", None, None) is None   # missing starter: left out, never invented


def test_loss_check_week_then_this_season_only():
    import pandas as pd
    from engine import lossreview as LC, recaps as RC
    rows = []
    for wk in range(1, 23):   # 22 division games this season: favorite (home, -3) loses every time
        rows.append({"season": 2026, "game_type": "REG", "week": wk, "gameday": f"2026-09-{wk:02d}", "gametime": "13:00",
                     "away_team": "AAA", "home_team": "BBB", "result": -3, "spread_line": 3.0, "total_line": 44.0,
                     "div_game": 1, "location": "Home", "home_rest": 7, "away_rest": 7,
                     "home_qb_name": "Q1", "away_qb_name": "Q2"})
    rows.append({**rows[0], "season": 2025, "result": 30})   # prior years are ignored
    g = pd.DataFrame(rows)
    rec = {"key": "k", "season": 2026, "week": 22, "away": "AAA", "home": "BBB", "pick": "BBB", "pickFair": 60.0,
           "right": False, "tie": False, "final": "AAA 20 — BBB 17"}
    L = {"graded": {"k": rec}, "weekly": [{"season": 2026, "week": 22, "review": {"learned": "Learned: x."}}]}
    rv = LC.attach(L, 2026, 22, g)
    assert rv["lines"][0].startswith("Loss check: 0-1; prices expected 0.6 wins")
    assert "BBB (60%): division game" in rv["lines"][1]
    assert rv["season"]["div"]["n"] == 22 and rv["season"]["div"]["won"] == 0 and rv["season"]["div"]["pattern"]
    assert rv["lines"][2].startswith("Pattern: favorites in a division game are 0-22")
    assert LC.attach(L, 2026, 22, g) is None          # once per week
    assert RC.recap_lines(L, 2026, 22)[-2:] == [rv["lines"][0], rv["lines"][2]]


def test_division_caution_close_or_poor_form_only():
    import pandas as pd
    from engine import watch as W
    base = {"season": 2026, "game_type": "REG", "div_game": 0}
    rows = [  # AAA was a 7-pt home favorite in weeks 1-2 and lost both: behind its prices, no streak
        {**base, "week": 1, "gameday": "2026-09-10", "home_team": "AAA", "away_team": "CCC", "result": -3, "spread_line": 7.0},
        {**base, "week": 2, "gameday": "2026-09-17", "home_team": "AAA", "away_team": "DDD", "result": -3, "spread_line": 7.0},
        {**base, "week": 3, "gameday": "2026-09-24", "home_team": "AAA", "away_team": "BBB", "result": None, "spread_line": 7.0, "div_game": 1},
        {**base, "week": 3, "gameday": "2026-09-24", "home_team": "EEE", "away_team": "FFF", "result": None, "spread_line": 7.0, "div_game": 1},
        {**base, "week": 3, "gameday": "2026-09-24", "home_team": "GGG", "away_team": "HHH", "result": None, "spread_line": -2.5, "div_game": 1},
        {**base, "week": 3, "gameday": "2026-09-24", "home_team": "III", "away_team": "JJJ", "result": None, "spread_line": 2.5},
    ]
    g = pd.DataFrame(rows)
    t = W.div_caution(g, 2026, 3, "BBB", "AAA")
    assert t["team"] == "AAA" and t["poor"] and not t["close"] and t["kind"] == "caution"
    t = W.div_caution(g, 2026, 3, "FFF", "EEE")                       # 7-pt favorite, not in poor form: held-up note
    assert t["team"] == "EEE" and t["kind"] == "info" and "34-8" in t["why"]
    t = W.div_caution(g, 2026, 3, "HHH", "GGG")
    assert t["team"] == "HHH" and t["close"]                          # road favorite on a close line
    assert W.div_caution(g, 2026, 3, "JJJ", "III") is None            # not a division game
def test_edge_game_no_odds_grade_and_line_picks():
    """The Edge (Rick 2026-12-10): no odds anywhere. Pick + grade, spread / over-under picked against the line only,
    no Bet/Pass, no value, no sportsbook agree; QB-out and D-banged-up notes; scenario factors move the margin."""
    from engine import edge as E
    t = {k: 0.0 for k in E.BASE}
    good = {**t, "marg": 6.0, "offsr": .48, "desr": .42, "pf": 26, "pa": 20, "plays": 125, "n": 10}
    bad = {**t, "marg": -6.0, "offsr": .42, "desr": .48, "pf": 18, "pa": 24, "plays": 125, "n": 10}
    st = {"season": 2026, "teams": {"AAA": good, "BBB": bad}, "qb": {"q1": .15, "q2": -.05}, "q0": -.03,
          "extra": {"AAA": {"pdef": -.05, "luck": .1, "hot": 1}, "BBB": {"pdef": .1, "luck": 0, "hot": 0}}, "rematch": {}}
    M = {"margin": {"w": {"off_pts": .3, "def_pts": .3, "qb": 10, "wrcbout": -1, "qbout": -2, "qbxpd": 60, "dbu": 1, "hot": -1,
                          "thu_x": -.3, "luck": 2}, "b0": 1.5, "sd": 13.5},
         "total": {"w": {k: 0 for k in E.TOTAL_F} | {"pts": 0.5}, "b0": 0, "sd": 10}, "backtest": {}}
    g = {"home": "AAA", "away": "BBB", "state": "pre", "spreadHome": -3.5, "total": 44.5, "indoor": True, "kickoff": "2026-12-11T01:15:00Z",
         "qbs": {"AAA": {"id": "q1", "qb": "A One"}, "BBB": {"id": "q2", "qb": "B Two"}},
         "teams": {"home": {"sbOdds": -200}, "away": {"sbOdds": 170}},
         "injuries": [{"team": "BBB", "pos": "QB", "status": "Out", "starter": True},
                      {"team": "BBB", "pos": "CB", "status": "Out", "starter": True}, {"team": "BBB", "pos": "LB", "status": "Doubtful", "starter": True}]}
    assert E._thursday(g["kickoff"]) == 1                              # 8:15 PM ET Thursday = Friday in UTC
    e = E.game_edge(g, st, M, 2026)
    assert e["margin"] > 0 and e["score"]["AAA"] > 50 and e["score"]["AAA"] + e["score"]["BBB"] == 100
    assert e["pick"] == "AAA" and e["grade"] in ("A+", "A", "B", "C") and e["grade"] == E.grade(e["chance"] / 100)
    assert [b["type"] for b in e["bets"]] == ["Win/loss", "Spread", "Over/under"]
    for b in e["bets"]:
        assert not {"call", "value", "need", "odds"} & set(b)
    assert "lean" not in e and "agree" not in e
    assert any("QB out" in n for n in e["notes"]) and any("D banged up" in n for n in e["notes"])
    # sportsbook odds never change anything
    g3 = {**g, "teams": {"home": {"sbOdds": 300}, "away": {"sbOdds": -400}}}
    assert E.game_edge(g3, st, M, 2026) == e
    # no lines -> only the win/loss pick, never invented
    g2 = {**g, "spreadHome": None, "total": None, "teams": {"home": {}, "away": {}}}
    assert [b["type"] for b in E.game_edge(g2, st, M, 2026)["bets"]] == ["Win/loss"]
    assert E.grade(.86) == "A+" and E.grade(.75) == "A" and E.grade(.6) == "B" and E.grade(.55) == "C"


def test_edge_tracker_logs_last_pregame_and_grades(tmp_path, monkeypatch):
    """The saved pick is the last one before kickoff; finals grade the pick (by grade) and the spread / O-U picks. No money."""
    from engine import edgetrack as ET
    monkeypatch.setattr(ET, "FILE", str(tmp_path / "edge_log.json"))
    monkeypatch.setattr(ET, "CAND", str(tmp_path / "cand.json"))
    monkeypatch.setattr(ET, "SEED", str(tmp_path / "seed.json"))
    e = {"score": {"AAA": 60, "BBB": 40}, "margin": 3.0, "total": 44.0, "grade": "B",
         "bets": [{"type": "Win/loss", "pick": "AAA", "line": None, "chance": 60, "grade": "B"},
                  {"type": "Spread", "pick": "AAA", "line": -2.5, "chance": 51},
                  {"type": "Over/under", "pick": "Under", "line": 45.5, "chance": 51}]}
    g = {"id": "1", "key": "2026-w13|1", "short": "BBB @ AAA", "home": "AAA", "away": "BBB", "state": "pre", "edge": e}
    ET.log({"season": 2026, "games": [g]})
    e2 = {**e, "score": {"AAA": 55, "BBB": 45}}
    ET.log({"season": 2026, "games": [{**g, "edge": e2}]})            # injury news moved it: keep the latest
    r = ET.load_json(ET.FILE, {})["games"]["1"]
    assert r["score"]["AAA"] == 55 and r["changes"] == 1 and r["week"] == 13
    ET.grade({"games": [{"id": "1", "state": "post", "detail": "Final", "score": {"home": 24, "away": 20}}]})
    res = ET.load_json(ET.FILE, {})["games"]["1"]["result"]
    assert res["pick"] == "W" and "Win/loss" not in res["bets"]
    assert res["bets"]["Spread"]["o"] == "W" and res["bets"]["Over/under"]["o"] == "W" and "pnl" not in res["bets"]["Spread"]
    # a rebuilt (seed) game counts unless the same game was logged live
    ET.save_json(ET.SEED, {"games": {"1": {**r, "rebuilt": True, "result": {**res, "pick": "L"}},
                                     "2": {"season": 2026, "week": 12, "short": "CCC @ DDD", "home": "DDD", "away": "CCC", "rebuilt": True,
                                           "score": {"DDD": 80, "CCC": 20}, "result": {"home": 10, "away": 20, "pick": "L", "bets": {}}}}})
    b = {"season": 2026, "games": []}
    t = ET.summary(b)
    assert t["season"]["pick"] == [1, 1] and b["edgeTrack"]["weeks"][0]["week"] == 13
    assert t["season"]["grades"]["A"] == [0, 1] and t["season"]["grades"]["B"] == [1, 0] and t["rebuilt"] == 1
    assert ET.recap_line(2026, 13) == "Edge week 13: picks 1-0 · spread 1-0 · over/under 1-0"
    ET.log({"season": 2026, "games": [{**g, "edge": e}]})              # graded games are never overwritten
    assert ET.load_json(ET.FILE, {})["games"]["1"]["result"]["pick"] == "W"
def test_edge_live_and_final_games_keep_pregame_pick(tmp_path, monkeypatch):
    """Rick 2026-12-11: every game of the week stays on the Edge tab; live/final games show the last pregame pick."""
    from engine import edgetrack as ET
    monkeypatch.setattr(ET, "FILE", str(tmp_path / "edge_log.json"))
    monkeypatch.setattr(ET, "SEED", str(tmp_path / "seed.json"))
    e = {"score": {"AAA": 70, "BBB": 30}, "margin": 6.0, "total": 44.0, "grade": "B",
         "bets": [{"type": "Win/loss", "pick": "AAA", "line": None, "chance": 70}]}
    g = {"id": "1", "key": "2026-w14|1", "home": "AAA", "away": "BBB", "state": "pre", "edge": e}
    ET.log({"season": 2026, "games": [g]})
    live = {"id": "1", "home": "AAA", "away": "BBB", "state": "in", "score": {"home": 7, "away": 3}}
    pre = {"id": "2", "home": "CCC", "away": "DDD", "state": "pre"}            # no saved Edge: left alone
    ET.attach({"games": [live, pre]})
    assert live["edge"]["pick"] == "AAA" and live["edge"]["chance"] == 70 and live["edge"]["frozen"]
    assert live["edge"]["grade"] == "B" and "edge" not in pre
    fin = {"id": "1", "home": "AAA", "away": "BBB", "state": "post", "detail": "Final", "score": {"home": 10, "away": 17}}
    ET.grade({"games": [fin]}); ET.attach({"games": [fin]})
    assert fin["edge"]["result"]["pick"] == "L"


def test_avoid_notes_dog_qb_out_and_hot_cover_team():
    import pandas as pd
    from engine import watch as W
    base = {"season": 2026, "game_type": "REG", "div_game": 0, "gameday": "2026-09-10"}
    rows = [{**base, "week": w, "home_team": "AAA", "away_team": f"X{w}", "result": 10, "spread_line": 3.0} for w in range(1, 6)]
    rows.append({**base, "week": 6, "home_team": "AAA", "away_team": "BBB", "result": None, "spread_line": 3.0})
    dg = pd.DataFrame(rows)
    g = {"teams": {"away": {"team": "BBB"}, "home": {"team": "AAA"}}, "spreadHome": -3.0,
         "injuries": [{"team": "BBB", "pos": "QB", "starter": True, "status": "Out", "player": "Joe Q"}]}
    av = W.avoid_notes(g, dg, 6)
    assert {v["team"] for v in av} == {"AAA", "BBB"} and all(v["bet"] == "spread" for v in av)
    assert "5-0" in next(v["why"] for v in av if v["team"] == "AAA")
    g["injuries"][0]["status"] = "Questionable"                 # not out: no QB note; 4 games: no hot note
    assert W.avoid_notes(g, dg[dg.week >= 2], 6) == []
def test_road_division_dog_note():
    import pandas as pd
    from engine import watch as W
    base = {"season": 2026, "game_type": "REG", "week": 3, "gameday": "2026-09-24", "result": None}
    g = pd.DataFrame([{**base, "home_team": "AAA", "away_team": "BBB", "spread_line": 3.0, "div_game": 1},
                      {**base, "home_team": "CCC", "away_team": "DDD", "spread_line": 7.0, "div_game": 1},
                      {**base, "home_team": "EEE", "away_team": "FFF", "spread_line": -3.0, "div_game": 1},
                      {**base, "home_team": "GGG", "away_team": "HHH", "spread_line": 3.0, "div_game": 0}])
    t = W.road_div_dog(g, 3, "BBB", "AAA")
    assert t["team"] == "BBB" and t["kind"] == "info" and t["pts"] == 3
    assert W.road_div_dog(g, 3, "DDD", "CCC") is None        # too big
    assert W.road_div_dog(g, 3, "FFF", "EEE") is None        # road team favored
    assert W.road_div_dog(g, 3, "HHH", "GGG") is None        # not a division game


def test_playoff_sim_division_and_bracket():
    """Season sims: decided divisions stay decided, chances add up, played playoff games keep the real winner."""
    import numpy as np
    from engine import playoffs as PO
    games = []
    # every team plays a 2-game schedule vs a fixed opponent; first team of each division won both already
    T = PO.TEAMS
    for d, (name, v) in enumerate(PO.DIVS.items()):
        a, b, c, e = v.split()
        games += [dict(h=a, a=b, week=1, type="REG", res=10.0, neutral=False, hq=None, aq=None),
                  dict(h=c, a=e, week=1, type="REG", res=3.0, neutral=False, hq=None, aq=None),
                  dict(h=a, a=c, week=2, type="REG", res=7.0, neutral=False, hq=None, aq=None),
                  dict(h=e, a=b, week=2, type="REG", res=None, neutral=False, hq=None, aq=None)]
    p = np.zeros(32)
    r = PO.simulate(games, p, 1.5, 13.0, ns=2000)
    for name, v in PO.DIVS.items():
        assert r["div"][PO.IX[v.split()[0]]] == 1.0
    assert abs(r["sb"].sum() - 1) < 1e-9 and abs(r["conf"].sum() - 2) < 1e-9 and abs(r["po"].sum() - 14) < 1e-9
    br = PO.bracket(r, p, 1.5, 13.0, games)
    assert len(br["games"]) == 13 and br["champion"] in T
    # a finished playoff game is never re-picked
    g = br["games"][0]
    loser = g["pick"]; winner = g["away"] if loser == g["home"] else g["home"]
    games.append(dict(h=g["home"], a=g["away"], week=19, type="WC", res=-5.0 if winner == g["away"] else 5.0, neutral=False, hq=None, aq=None))
    br2 = PO.bracket(r, p, 1.5, 13.0, games)
    assert br2["games"][0]["pick"] == winner and br2["games"][0]["final"]
    s = PO.schedule_strength(games, p)
    assert s[T[0]]["pastRank"] >= 1


def test_edge_inactives_count_as_out_and_late_scratch_note():
    """Rick 2026-12-10: game-day inactives always reach the Edge. Questionable -> Out, a starter never on the
    report is a late scratch; the injury list other tabs use is left alone."""
    from engine import edge as E, inactives as IN
    tables = {"backup_map": {"BBB|C.Corner": {}, "BBB|D.Tackle": {}, "BBB|Q.Back": {}}}
    g = {"home": "AAA", "away": "BBB", "injuries": [{"team": "BBB", "player": "Dee Tackle", "short": "D.Tackle", "pos": "DL",
                                                       "status": "Questionable", "starter": True}],
         "inactives": {"BBB": [{"player": "Cee Corner", "pos": "CB"}, {"player": "Dee Tackle", "pos": "DT"},
                               {"player": "Bench Guy", "pos": "WR"}], "AAA": []}}
    m = IN.merged_injuries(g, tables)
    by = {i["player"]: i for i in m}
    assert by["Dee Tackle"]["status"] == "Out" and not by["Dee Tackle"].get("scratch")
    assert by["Cee Corner"]["status"] == "Out" and by["Cee Corner"]["scratch"] and by["Cee Corner"]["starter"] and by["Cee Corner"]["pos"] == "CB"
    assert not by["Bench Guy"]["starter"]
    assert g["injuries"][0]["status"] == "Questionable"               # other tabs keep the report as is
    c = E._inj_counts({**g, "injuries": m}, "BBB")
    assert c["def"] == 2 and c["cb"] == 1 and c["all"] == 2
    assert IN.merged_injuries({**g, "inactives": None}, tables) == g["injuries"]   # not posted yet: nothing added


def test_edge_missing_playmaker_moves_margin_and_notes():
    """Rick 2026-12-10: weigh missing players by how much they make plays (yards + TDs), not every starter the same."""
    from engine import edge as E
    t = {k: 0.0 for k in E.BASE}
    st = {"season": 2026, "teams": {"AAA": dict(t), "BBB": dict(t)}, "qb": {}, "q0": 0.0, "play": {"BBB|W.Star": 0.3, "BBB|B.Guy": 0.02}}
    M = {"margin": {"w": {"pm_top": 6.0}, "b0": 0.0, "sd": 13.5}, "total": {"w": {}, "b0": 44, "sd": 10}, "backtest": {}}
    g = {"home": "AAA", "away": "BBB", "qbs": {"AAA": {"id": "x"}, "BBB": {"id": "y"}}, "injuries": []}
    base = E.game_edge(g, st, M, 2026)
    g2 = {**g, "injuries": [{"team": "BBB", "player": "Wes Star", "short": "W.Star", "pos": "WR", "status": "Out", "starter": True},
                            {"team": "BBB", "player": "Bo Guy", "short": "B.Guy", "pos": "RB", "status": "Doubtful", "starter": False}]}
    e = E.game_edge(g2, st, M, 2026)
    assert abs(e["margin"] - base["margin"] - 1.8) < 0.01            # biggest missing playmaker only: 0.3 x 6
    assert any("missing playmaker: Wes Star" in n for n in e["notes"])
    g3 = {**g, "injuries": [{**g2["injuries"][0], "status": "Questionable"}]}
    assert E.game_edge(g3, st, M, 2026)["margin"] == base["margin"]  # Questionable is not missing


def test_edge_red_zone_total_and_matchup_info():
    """Rick 2026-12-10 team styles: both teams' red-zone TD rates feed the Edge total; the matchup (where each
    offense throws, how the other defense covers it) is shown on the card as info only and never moves the numbers."""
    from engine import edge as E
    t = {k: 0.0 for k in E.BASE}
    hi, lo = {**t, "orz": .3, "drz": .3}, {**t, "orz": .1, "drz": .1}
    mu = {"AAA": {"wr": 60, "te": 25, "rb": 15, "run": 40, "top": [], "alt": None, "def": {"WR": 3, "TE": 30, "RB": 10, "run": 5}},
          "BBB": {"wr": 50, "te": 30, "rb": 20, "run": 45, "top": [], "alt": None, "def": {"WR": 20, "TE": 2, "RB": 1, "run": 9}}}
    M = {"margin": {"w": {}, "b0": 0.0, "sd": 13.5}, "total": {"w": {"rz_t": 10.0}, "b0": 40, "sd": 10}, "backtest": {}}
    g = {"home": "AAA", "away": "BBB", "qbs": {"AAA": {"id": "x"}, "BBB": {"id": "y"}}, "injuries": []}
    st = lambda h, a, m: {"season": 2026, "teams": {"AAA": h, "BBB": a}, "qb": {}, "q0": 0.0, "matchup": m}
    e1, e2 = E.game_edge(g, st(hi, hi, mu), M, 2026), E.game_edge(g, st(lo, lo, mu), M, 2026)
    assert abs(e1["total"] - e2["total"] - 8.0) < 0.01               # (1.2 - 0.4) x 10
    assert e1["matchup"]["BBB"]["def"]["TE"] == 2
    assert E.game_edge(g, st(hi, hi, {}), M, 2026)["total"] == e1["total"] and "matchup" not in E.game_edge(g, st(hi, hi, {}), M, 2026)



def test_edge_wr_te_matchup_lines():
    """Rick 2026-12-12: top WR and TE vs the defense covering them, weakest defense first, with the player's own
    injury status and the other team's starting cover men on the report. Info only: numbers never change."""
    from engine import edge as E
    t = {k: 0.0 for k in E.BASE}
    mu = {"AAA": {"wr": 60, "te": 25, "rb": 15, "run": 40, "top": [], "alt": None,
                  "wr1": {"name": "Al Star", "rank": 3, "of": 96, "ypg": 95}, "te1": {"name": "Tim End", "rank": 30, "of": 45, "ypg": 20},
                  "def": {"WR": 3, "TE": 30, "RB": 10, "run": 5}},
          "BBB": {"wr": 50, "te": 30, "rb": 20, "run": 45, "top": [], "alt": None,
                  "wr1": {"name": "Bo Wide", "rank": 50, "of": 96, "ypg": 50},
                  "def": {"WR": 29, "TE": 2, "RB": 1, "run": 9}}}
    M = {"margin": {"w": {}, "b0": 0.0, "sd": 13.5}, "total": {"w": {}, "b0": 40, "sd": 10}, "backtest": {}}
    inj = [{"team": "AAA", "player": "Al Star", "short": "A.Star", "pos": "WR", "status": "Questionable", "starter": True},
           {"team": "BBB", "player": "Cy Back", "short": "C.Back", "pos": "CB", "status": "Out", "starter": True},
           {"team": "BBB", "player": "Lou Bee", "short": "L.Bee", "pos": "LB", "status": "Out", "starter": False}]
    g = {"home": "AAA", "away": "BBB", "qbs": {"AAA": {"id": "x"}, "BBB": {"id": "y"}}, "injuries": inj}
    st = {"season": 2026, "teams": {"AAA": t, "BBB": t}, "qb": {}, "q0": 0.0, "matchup": mu}
    e = E.game_edge(g, st, M, 2026)
    ml = e["mlines"]
    assert [(r["off"], r["pos"]) for r in ml][0] == ("AAA", "WR")        # #3 WR vs #29 D vs WRs = biggest weak spot
    assert ml[0]["inj"] == "Questionable" and ml[0]["dinj"] == ["CB C.Back (Out)"]
    assert len(ml) == 3                                                   # BBB has no TE1 -> left out, never invented
    assert e["margin"] == E.game_edge({**g, "injuries": []}, {**st, "matchup": {}}, M, 2026)["margin"]

def test_predictions_week_record_live_wins_over_rebuilt():
    """Rick 2026-12-11: Predictions season + week right/wrong list; live-graded games win over rebuilt ones."""
    from engine import learning as LR
    L = {"graded": {"k": {"season": 2026, "week": 2, "home": "AAA", "away": "BBB", "pick": "AAA", "pickFair": 70,
                          "right": False, "tie": False, "final": "BBB 20 — AAA 10"}}}
    bt = {"season": 2026, "list": [
        {"week": 1, "home": "CCC", "away": "DDD", "pick": "CCC", "pickFair": 60, "right": True, "tie": False, "final": "DDD 3 — CCC 7"},
        {"week": 2, "home": "AAA", "away": "BBB", "pick": "AAA", "pickFair": 66, "right": False, "tie": False, "final": "BBB 20 — AAA 10"}]}
    t = LR.pred_track(L, bt)
    assert t["pick"] == [1, 1] and t["rebuilt"] == 1
    assert [w["week"] for w in t["weeks"]] == [2, 1] and t["weeks"][0]["list"][0]["s"] == 70 and not t["weeks"][0]["rebuilt"]


def test_edge_live_follows_the_game():
    """Live Edge (2026-12-15): at kickoff it matches the pregame Edge; a big late lead makes it near certain;
    no live situation -> nothing (never guessed). The pregame pick is not changed."""
    from engine import edge_live as EL
    e = {"margin": 3.0, "total": 44.0, "score": {"H": 60, "A": 40}, "pick": "H",
         "bets": [{"type": "Spread", "pick": "A", "line": 6.0}, {"type": "Over/under", "pick": "Over", "line": 42.5}]}
    g = {"home": "H", "away": "A", "state": "in", "score": {"home": 0, "away": 0},
         "liveSit": {"secs": 3600, "yl": 75, "homeBall": True, "tod": 0, "imp": {}}}
    k = EL.live(g, e, 13.0)
    assert k and abs(k["homeWin"] - 59) < 6 and k["pick"] == "H"
    g2 = {**g, "score": {"home": 24, "away": 3}, "liveSit": {"secs": 300, "yl": 50, "homeBall": True, "tod": 0, "imp": {}}}
    k2 = EL.live(g2, e, 13.0)
    assert k2["homeWin"] > 97 and k2["grade"] == "A+" and k2["final"]["H"] >= 24
    assert [b["type"] for b in k2["bets"]] == ["Spread", "Over/under"] and e["pick"] == "H"
    assert EL.live({**g, "liveSit": None}, e, 13.0) is None


def test_my_alerts_prefs_price_and_flips(tmp_path, monkeypatch):
    """Rick 2026-12-15: starred teams + price alerts saved per code; alerts fire once on the owner's code;
    a pick flip buzzes once with the reason; 'only my teams' skips pushes about other teams."""
    import json as _j
    from engine import sync as SY, myalerts as MA
    st = {"bets": {}, "deleted": {}, "quotes": []}
    msg = lambda d: {"message": _j.dumps({"v": 1, "code": "AB12CD34", **d})}
    SY.apply([msg({"op": "prefs", "prefs": {"stars": ["KC", "bad!"], "starsOnly": True, "upd": "2026-12-15T10:00:00Z"}}),
              msg({"op": "alert", "alert": {"id": "a1", "team": "KC", "below": 70, "upd": "2026-12-15T10:00:00Z"}}),
              msg({"op": "alert", "alert": {"id": "a2", "team": "KC", "below": 150, "upd": "2026-12-15T10:00:00Z"}})],
             lambda c: st, [])
    assert st["prefs"]["stars"] == ["KC"] and list(st["alerts"]) == ["a1"]
    assert MA.allowed("Buy now: DAL 60c", "x", st) is False and MA.allowed("Buy now: KC 60c", "x", st)
    assert MA.allowed("Weekly re-test", "all good", st)
    p = tmp_path / "AB12CD34.json"; p.write_text(_j.dumps(st))
    monkeypatch.setattr(MA, "owner_store", lambda: (str(p), _j.loads(p.read_text())))
    board = {"calls": [{"team": "KC", "opp": "DEN", "side": "home", "price": 68.0, "state": "pre"}]}
    sent = []
    snd = lambda t, b, **k: sent.append(t) or True
    assert MA.price_alerts(board, None, snd) == 1 and "KC 68c" in sent[0]
    assert MA.price_alerts(board, None, snd) == 0          # fired once
    g = {"id": "1", "state": "pre", "away": "DEN", "home": "KC", "changes": ["KC QB P.Mahomes now Out"],
         "teams": {"away": {"team": "DEN", "fair": 40}, "home": {"team": "KC", "fair": 60}}}
    rs, sent = {}, []
    MA.flip_alerts({"games": [g]}, rs, None, snd); assert not sent
    g["teams"]["away"]["fair"], g["teams"]["home"]["fair"] = 58, 42
    MA.flip_alerts({"games": [g]}, rs, None, snd)
    assert len(sent) == 1 and "DEN @ KC" in sent[0]
    MA.flip_alerts({"games": [g]}, rs, None, snd); assert len(sent) == 1


def test_published_data_is_browser_json():
    """Browsers reject NaN/Infinity in JSON (2026-12-02 outage): every file the app reads must parse strictly."""
    import glob
    import json
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "data")

    def bad(x):
        raise ValueError(f"not valid JSON in a browser: {x}")
    for f in glob.glob(os.path.join(root, "*.json")):
        with open(f) as fh:
            json.loads(fh.read(), parse_constant=bad)


def test_save_json_never_writes_nan(tmp_path):
    import json
    from engine.fetch import save_json
    p = str(tmp_path / "x.json")
    save_json(p, {"a": float("nan"), "b": [float("inf"), 1.5]})
    assert json.loads(open(p).read(), parse_constant=lambda x: 1 / 0) == {"a": None, "b": [None, 1.5]}


def test_feed_retry_gives_up_on_client_errors(monkeypatch):
    import urllib.error
    from engine import fetch as F
    calls = []

    def fake(req, timeout=0):
        calls.append(1)
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)
    monkeypatch.setattr(F.urllib.request, "urlopen", fake)
    try:
        F._get("https://example.invalid/x", tries=3)
    except urllib.error.HTTPError:
        pass
    assert len(calls) == 1                      # a 404 is not retried


def test_side_job_failure_is_recorded():
    from engine import run as R
    R.STEP_FAILS.clear()
    try:
        raise KeyError("x")
    except Exception as e:
        R.soft_fail("watch", e)
    assert R.STEP_FAILS["watch"]["error"].startswith("KeyError")


def test_weeks_turn_over_on_tuesday():
    """Rick 2026-12-19: NFL weeks run Tuesday to Monday night (Central)."""
    from datetime import datetime, timezone
    from engine import config as C, fetch as F
    u = lambda s: datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
    ct = lambda s: F.week_turnover(u(s)).astimezone(C.CT).strftime("%a %Y-%m-%d %H:%M")
    assert ct("2026-12-22T01:15") == "Tue 2026-12-22 01:15"   # MNF Mon 7:15 PM CT -> Tue 1:15 AM (graded first)
    assert ct("2027-01-03T21:25") == "Tue 2027-01-05 00:00"   # week ends Sunday -> still Tuesday
    assert ct("2026-12-27T01:20") == "Tue 2026-12-29 00:00"   # SNF (Sat night UTC = Sun CT)
    assert F.week_turnover(u("2026-12-23T01:00")) == u("2026-12-23T09:00")   # postponed to Tuesday night


def test_scoreboard_moves_to_next_week_on_tuesday(monkeypatch):
    from datetime import datetime, timezone
    from engine import fetch as F
    ev = lambda wk: {"season": {"year": 2026, "type": 2}, "week": {"number": wk},
                     "events": [{"date": "2026-12-22T01:15Z", "status": {"type": {"state": "post"}}}]}
    calls = []
    def sb(dates=None, week=None, season=None):
        calls.append(week)
        return (ev(15), False) if week is None else ({"week": {"number": week}, "events": [{"date": "x"}]}, False)
    monkeypatch.setattr(F, "espn_scoreboard", sb)
    u = lambda s: datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
    assert F.current_scoreboard(now=u("2026-12-22T07:05"))[0]["week"]["number"] == 15   # Tue 1:05 AM CT
    assert F.current_scoreboard(now=u("2026-12-22T07:20"))[0]["week"]["number"] == 16   # Tue 1:20 AM CT


def test_edge_first_start_qb_without_id_still_gets_a_pick():
    """Week 16 2026: CAR @ PIT left the Edge tab when Will Howard (no NFL plays, no id) was named the starter."""
    from engine import edge as E
    t = {k: 0.0 for k in E.BASE}
    st = {"season": 2026, "teams": {"AAA": dict(t), "BBB": dict(t)}, "qb": {"x": 0.1}, "q0": -0.05, "play": {}}
    M = {"margin": {"w": {"qb": 20.0}, "b0": 0.0, "sd": 13.5}, "total": {"w": {}, "b0": 44, "sd": 10}, "backtest": {}}
    g = {"home": "AAA", "away": "BBB", "qbs": {"AAA": {"id": "x", "qb": "Vet"}, "BBB": {"id": None, "qb": "New Guy"}}, "injuries": []}
    e = E.game_edge(g, st, M, 2026)
    known = E.game_edge({**g, "qbs": {**g["qbs"], "BBB": {"id": "never-played", "qb": "New Guy"}}}, st, M, 2026)
    assert e and e["margin"] == known["margin"]
    assert E.game_edge({**g, "qbs": {"AAA": g["qbs"]["AAA"]}}, st, M, 2026) is None   # starter unknown: still no pick


def test_week_record_keeps_ties_out_of_losses():
    from engine import learning as LR, run as RN
    r = lambda right, tie=False: {"season": 2026, "week": 15, "right": right, "tie": tie}
    recs = [r(True)] * 9 + [r(False)] * 6 + [r(False, True)]
    assert LR.week_record(recs) == {"w": 9, "l": 6, "t": 1, "n": 16, "acc": 60.0}
    L = {"graded": dict(enumerate(recs)), "weekly": [{"season": 2026, "week": 15, "w": 9, "l": 7, "acc": 56.2}]}
    b = RN.weekly_banner({"season": 2026, "week": 15, "games": []}, L)
    assert b["label"] == "Week 15: 9–6–1 · 60%" and L["weekly"][0]["l"] == 6


def test_starting_qb_is_first_healthy_on_depth_chart(monkeypatch):
    """Rick 2026-12-27: a QB injury must move the Edge to the QB who really plays (NO: Rattler for Shough)."""
    from engine import qbstart as QB
    order = {"NO": [{"name": "Tyler Shough", "espn": "1", "status": "Out"}, {"name": "Spencer Rattler", "espn": "2", "status": ""}],
             "ARI": [{"name": "Carson Beck", "espn": "3", "status": ""}, {"name": "Kedon Slovis", "espn": "4", "status": "Out"}],
             "JAX": [{"name": "Al Hurt Jr.", "espn": "5", "status": "Questionable"}, {"name": "Bo Next", "espn": "6", "status": ""}]}
    monkeypatch.setattr(QB, "load_json", lambda p, d=None: {})
    monkeypatch.setattr(QB, "save_json", lambda *a, **k: None)
    monkeypatch.setattr(QB, "_split", lambda: {})   # not the saved QB list another test may have loaded
    monkeypatch.setattr(QB, "fetch_team", lambda t: order.get(t))
    monkeypatch.setattr(QB, "_split", lambda: {})      # the saved QB list holds real names: keep it out of this made-up game
    tables = {"roster": {"NO|S.Rattler": {"espn": "2", "id": "q-rattler"}}}
    g = {"away": "ARI", "home": "NO", "state": "pre", "kickoff": "2026-12-27T18:00Z", "injuries": []}
    nxt = {"away": "NO", "home": "JAX", "state": "pre", "kickoff": "2027-01-03T18:00Z", "injuries": []}
    done = {"away": "ARI", "home": "JAX", "state": "post", "injuries": []}
    b = {"games": [g, done], "nextWeek": [nxt]}
    QB.run(b, tables)
    assert g["qbStart"] == {"ARI": {"qb": "Carson Beck", "id": None}, "NO": {"qb": "Spencer Rattler", "id": "q-rattler"}}
    assert nxt["qbStart"]["JAX"]["qb"] == "Al Hurt Jr." and "qbStart" not in done      # Questionable still starts
    nxt["inactives"] = {"JAX": [{"player": "Al Hurt", "pos": "QB"}]}                    # late scratch: next man up
    QB.run(b, tables)
    assert nxt["qbStart"]["JAX"]["qb"] == "Bo Next"


def test_inactives_ignore_last_weeks_list(monkeypatch):
    """2026-12-27: ESPN's roster starts as a copy of last week's game, so last week's inactives looked like scratches."""
    from engine import inactives as IN
    ros = {"new": [{"playerId": 1, "didNotPlay": True}, {"playerId": 2, "didNotPlay": True}, {"playerId": 3, "didNotPlay": False}],
           "old": [{"playerId": 1, "didNotPlay": True}, {"playerId": 2, "didNotPlay": False}]}
    def get(u, **k):
        if "schedule" in u:
            return {"events": [{"id": "old", "competitions": [{"status": {"type": {"completed": True}}}]},
                               {"id": "new", "competitions": [{"status": {"type": {"completed": False}}}]}]}
        if u.endswith("/roster"):
            return {"entries": ros["old" if "/old/" in u else "new"]}
        if u.endswith("/competitors"):
            return {"items": [{"$ref": "http://x/team"}]}
        return {"id": "9", "homeAway": "home"}
    monkeypatch.setattr(IN, "_get", get)
    names = {"1": {"player": "Last Week", "pos": "QB"}, "2": {"player": "Out Today", "pos": "WR"}}
    assert IN.fetch_game("new", "H", "A", names, 2026, {}) == {"H": [{"player": "Out Today", "pos": "WR"}]}
    ros["new"][1]["didNotPlay"] = False                       # only the old copy so far: nothing posted
    assert IN.fetch_game("new", "H", "A", names, 2026, {}) is None


def test_edge_counts_who_fills_in_and_qb_record():
    """Rick 2026-12-27: every injury considers who plays instead; a QB's win-loss record counts."""
    from engine import edge as E
    t = {k: 0.0 for k in E.BASE}
    st = {"season": 2026, "teams": {"AAA": dict(t), "BBB": dict(t)}, "qb": {"vet": .1, "bk": -.1}, "q0": -.05, "qbn": {"vet": 5000, "bk": 700},
          "qbrec": {"vet": [60, 100], "bk": [2, 15]}, "players": {"p-cb1": [3000, 1.0], "p-cb2": [3000, 0.5], "p-old": [4000, 0.0], "p-new": [20, -0.5]}, "qbvs": {"bk": {"AAA": [0, 1, 0, 45, -.08]}}}
    M = {"margin": {"w": {"qb": 10.0, "qbrec": 10.0, "newfill": -1.0, "talent": -2.0}, "b0": 0.0, "sd": 13.5}, "total": {"w": {}, "b0": 44, "sd": 10}, "backtest": {}}
    out = lambda s, pos: {"team": "BBB", "player": s, "short": s, "pos": pos, "status": "Out", "starter": True}
    tb = {"backup_map": {"BBB|CB1": {"pfr": "p-cb1", "next": [{"name": "Old Hand", "pfr": "p-old"}, {"name": "New Kid", "pfr": "p-new"}]},
                         "BBB|CB2": {"pfr": "p-cb2", "next": [{"name": "Old Hand", "pfr": "p-old"}, {"name": "New Kid", "pfr": "p-new"}]}}}
    q = lambda i: {"id": i, "qb": i, "usual": {"id": "vet", "qb": "vet"}}
    g = {"home": "AAA", "away": "BBB", "qbs": {"AAA": q("vet"), "BBB": q("vet")}, "injuries": []}
    assert E.game_edge(g, st, M, 2026, tables=tb)["margin"] == 0
    one = E.game_edge({**g, "injuries": [out("CB1", "CB")]}, st, M, 2026, tables=tb)
    assert one["fill"][0]["in"] == "Old Hand" and not one["fill"][0]["new"] and one["margin"] == 2.0 and one["fill"][0]["pts"] == -2.0   # CB weight 1 x (1.0 - 0.0) x 2
    two = E.game_edge({**g, "injuries": [out("CB1", "CB"), out("CB2", "CB")]}, st, M, 2026, tables=tb)
    k = {x["out"]: x for x in two["fill"]}
    assert k["CB2"]["in"] == "New Kid" and k["CB2"]["new"] and two["margin"] == 5.0   # never the same man twice; 2 + 2 + 1 new
    star = {**st, "players": {**st["players"], "p-cb1": [3000, 2.0]}}
    assert E.game_edge({**g, "injuries": [out("CB1", "CB")]}, star, M, 2026, tables=tb)["margin"] == 4.0   # a better player costs more
    sw = E.game_edge({**g, "qbs": {"AAA": q("vet"), "BBB": q("bk")}}, st, M, 2026, tables=tb)
    c = sw["qbIn"][0]
    assert sw["margin"] == round(2.0 + 10 * (69 / 120 - 11 / 35), 1) and c["pts"] == -sw["margin"]
    assert (c["wins"], c["starts"], c["vs"][:3]) == (2, 15, [0, 1, 0])


def test_depth_chart_starters_count_all_three_receivers_not_return_men():
    """Receivers are ranked 1-2-3 across slots: WR2 and WR3 are starters too; a kick returner is not (Rick 2026-12-27)."""
    import pandas as pd
    from engine.stats import backup_map
    rows = [("3WR 1TE", 1, "WR", 1, "Al One"), ("3WR 1TE", 1, "WR", 4, "Bo Four"), ("3WR 1TE", 2, "WR", 2, "Cy Two"), ("3WR 1TE", 2, "WR", 5, "Di Five"),
            ("3WR 1TE", 8, "WR", 3, "Ed Three"), ("3WR 1TE", 11, "RB", 1, "Flo Back"), ("3WR 1TE", 11, "RB", 2, "Gus Next"),
            ("Special Teams", 5, "KR", 1, "Hal Return"), ("Special Teams", 5, "KR", 2, "Bo Four")]
    d = pd.DataFrame([dict(dt="2026-12-27", team="TB", pos_grp=g, pos_slot=s, pos_abb=p, pos_rank=r, player_name=n, gsis_id=n) for g, s, p, r, n in rows])
    m = backup_map(d, {})
    assert set(m) == {"TB|A.One", "TB|C.Two", "TB|E.Three", "TB|F.Back"}
    assert m["TB|C.Two"]["pos"] == "WR" and m["TB|C.Two"]["next"][0]["name"] == "Di Five"
    assert m["TB|F.Back"]["next"][0]["name"] == "Gus Next"


def test_starters_survive_name_twins_and_the_depth_chart_moving_hurt_men_down():
    """ATL has two B.Robinsons, and ESPN drops a hurt starter to the bottom of his spot (Rick 2026-12-27: get the starters right)."""
    import pandas as pd
    from engine import stats as S
    ch = lambda s, p, r, n: dict(dt="2026-12-27", team="ATL", pos_grp="Base", pos_slot=s, pos_abb=p, pos_rank=r, player_name=n, gsis_id="g" + n)
    d = pd.DataFrame([ch(11, "RB", 1, "Bijan Robinson"), ch(11, "RB", 2, "Brian Robinson Jr."), ch(4, "RG", 1, "Sub Guard"), ch(4, "RG", 2, "Hurt Guard")])
    names = ["Bijan Robinson", "Brian Robinson Jr.", "Sub Guard", "Hurt Guard"]
    ro = pd.DataFrame([dict(gsis_id="g" + n, pfr_id="p" + n) for n in names])
    sn = pd.DataFrame([dict(team="ATL", player=n, pfr_player_id="p" + n, position=p, offense_pct=x, defense_pct=0.0, week=w, game_type="REG")
                       for w in (1, 2, 3) for n, p, x in (("Bijan Robinson", "RB", .8), ("Hurt Guard", "G", 1.0), ("Sub Guard", "G", .1))])
    prior = {"ATL|Bi.Robinson": {"id": "gBijan Robinson", "full": "Bijan Robinson"}, "ATL|Br.Robinson": {"id": "gBrian Robinson Jr.", "full": "Brian Robinson"}}
    bm = S.backup_map(d, prior, pfr=dict(zip(ro.gsis_id, ro.pfr_id)))
    t = {"backup_map": bm, "starters": S.starter_index(bm, d, sn, prior, ro), "twins": ["ATL|B.Robinson"],
         "names": {S.full_key("ATL", v["full"]): k for k, v in prior.items()}}
    assert S.starter_of(t, "ATL", "Bijan Robinson", "B.Robinson")["next"][0]["name"] == "Brian Robinson Jr."
    assert S.starter_of(t, "ATL", "Brian Robinson Jr.", "B.Robinson") is None
    assert S.stat_key(t, "ATL", "Bijan Robinson", "B.Robinson") == "ATL|Bi.Robinson"
    assert S.starter_of(t, "ATL", "Hurt Guard")["next"][0]["name"] == "Sub Guard"


def test_injuries_past_the_fifth_player_are_counted():
    """ESPN's game summary stops at 5 injured players a team; the league list has the rest (Rick 2026-12-27)."""
    from datetime import datetime, timezone
    from engine.board import current_injuries
    row = lambda n, st, d="2026-12-26T12:00Z": {"athlete": {"displayName": n, "position": {"abbreviation": "WR"}}, "status": st, "date": d}
    summ = {"injuries": [{"team": {"abbreviation": "SF"}, "injuries": [row("Al A", "Out"), row("Only Here", "Out"), row("Now Fine", "Questionable")]}]}
    lg = {"SF": [row("Al A", "Out"), row("Mike Evans", "Out"), row("Now Fine", "Active"), row("Long Ago", "Out", "2026-11-01T12:00Z")]}
    got = {i["player"] for i in current_injuries(summ, "SF", {}, lg, datetime(2026, 12, 27, tzinfo=timezone.utc))}
    assert got == {"Al A", "Mike Evans", "Only Here"}
    assert {i["player"] for i in current_injuries(summ, "SF", {})} == {"Al A", "Only Here", "Now Fine"}


def test_last_weeks_healthy_scratch_is_not_out_this_week():
    """2026-12-28: ESPN keeps "Out, Coach's Decision" on a healthy scratch until his next update, so ten healthy starters
    counted as out for the next week's games. He counts for the game he sat out, and never for the one after."""
    from datetime import datetime, timezone
    from engine.board import current_injuries
    row = lambda n, why, d: {"athlete": {"displayName": n, "position": {"abbreviation": "G"}}, "status": "Out", "date": d, "details": {"type": why}}
    lg = {"LAC": [row("Healthy Guard", "Coach's Decision", "2026-12-27T16:30Z"), row("Hurt Guard", "Knee", "2026-12-27T16:30Z")]}
    summ = {"injuries": [{"team": {"abbreviation": "LAC"}, "injuries": lg["LAC"]}]}
    now = datetime(2026, 12, 28, tzinfo=timezone.utc)
    names = lambda ko, league=lg: {i["player"] for i in current_injuries(summ, "LAC", {}, league, now, ko)}
    assert names(datetime(2027, 1, 3, 21, tzinfo=timezone.utc)) == {"Hurt Guard"}                  # next Sunday
    assert names(datetime(2026, 12, 31, 1, tzinfo=timezone.utc), {}) == {"Hurt Guard"}             # short week, from the game's own list
    assert names(datetime(2026, 12, 27, 18, tzinfo=timezone.utc)) == {"Hurt Guard", "Healthy Guard"}      # the game he sat out


def _start_case():
    """A game an hour before kickoff where everything matches, plus its tables and league injury list."""
    from datetime import datetime, timezone
    now = datetime(2026, 12, 27, 17, 5, tzinfo=timezone.utc)          # Sunday 11:05 AM Central
    g = {"id": "1", "short": "SF @ KC", "away": "SF", "home": "KC", "state": "pre", "kickoff": "2026-12-27T18:00Z",
         "injuries": [{"team": "SF", "player": "Mike Evans", "short": "M.Evans", "pos": "WR", "status": "Out", "starter": True}],
         "inactives": {"SF": [{"player": "X Y", "pos": "G"}], "KC": [{"player": "Z W", "pos": "G"}]},
         "qbStart": {"SF": {"qb": "Brock Purdy"}, "KC": {"qb": "Patrick Mahomes"}},
         "qbs": {"SF": {"qb": "Brock Purdy"}, "KC": {"qb": "Patrick Mahomes"}}, "edge": {"fill": []}}
    bm = {f"{t}|P{n}": {"starter": f"{t} Man{n}", "pos": "OL", "asOf": "2026-12-27T07:00:00Z"} for t in ("SF", "KC") for n in range(22)}
    bm["SF|M.Evans"] = {"starter": "Mike Evans", "pos": "WR", "asOf": "2026-12-27T07:00:00Z"}
    from engine.stats import full_key
    tb = {"backup_map": bm, "starters": {full_key(k.split("|")[0], e["starter"]): e for k, e in bm.items()}}
    row = lambda n, d: {"athlete": {"displayName": n}, "status": "Out", "date": d}
    lg = {t: [row("A B", "2026-12-18T12:00Z")] for t in ("SF", "KC")}
    sl = {"1": {"team": "SF", "full_name": "Brock Purdy", "position": "QB", "depth_chart_order": 1},
          "2": {"team": "KC", "full_name": "Patrick Mahomes", "position": "QB", "depth_chart_order": 1},
          "3": {"team": "SF", "full_name": "Mike Evans", "position": "WR", "injury_status": "Out"}}
    return now, g, tb, lg, sl


def test_starter_check_passes_when_sources_agree_and_catches_each_real_mistake():
    """The mistakes of 2026-12-27: wrong QB, hurt starter missing, list cut off, no inactives yet (Rick: rules that will not fail)."""
    from engine import startcheck as SC
    now, g, tb, lg, sl = _start_case()
    two = SC.second_source(sl)
    chk = lambda g: SC.check_game(g, tb, {}, now)
    dif = lambda g: SC.second_diff(g, tb, two)
    assert chk(g) == ([], []) and dif(g) == []
    ruled = dict(g, injuries=g["injuries"] + [{"team": "KC", "player": "Patrick Mahomes", "short": "P.Mahomes", "pos": "QB", "status": "Out", "starter": False}])
    assert "KC QB Patrick Mahomes is ruled out" in chk(ruled)[0]
    assert "KC starting QB unknown" in chk(dict(g, qbStart={"SF": {"qb": "Brock Purdy"}}, qbs={"SF": {"qb": "Brock Purdy"}}))[0]
    assert "KC QB: the card says Old Guy, the depth chart says Patrick Mahomes" in chk(dict(g, qbs={"SF": {"qb": "Brock Purdy"}, "KC": {"qb": "Old Guy"}}))[0]
    assert dif(dict(g, qbStart={"SF": {"qb": "Brock Purdy"}, "KC": {"qb": "Other Man"}}, qbs={})) == ["KC QB: ESPN says Other Man, second source says Patrick Mahomes"]
    assert dif(dict(g, injuries=[])) == ["SF WR Mike Evans: second source says out"]
    assert "KC official inactive list not in yet" in chk(dict(g, inactives={"SF": [{"player": "X Y"}]}))[1]
    assert SC.second_diff(g, tb, None) == []                             # no second source: the rest still runs
    row = lambda d: {"athlete": {"displayName": "A"}, "status": "Out", "date": d}
    f = lambda L, h={"ok": True}: SC.feed_issues(L, h, now, ["SF", "KC"])
    assert f(lg) == {} and "*" in f(None) and "*" in f(lg, {"ok": False, "lastOk": "2026-12-27T10:00:00Z"})
    assert f({"SF": [row("2026-12-26T12:00Z")] * 25, "KC": lg["KC"]}) == {"SF": "SF injury list may be cut off"}
    assert f({"SF": lg["SF"]}) == {"KC": "no injury list for KC"}


def test_starter_check_times_and_hold(monkeypatch):
    """11 AM Central on Sundays and an hour before every game; a QB problem turns that game's calls off."""
    from datetime import datetime, timedelta, timezone
    from engine import sanity as SN, startcheck as SC
    from engine.run import ct
    now, g, tb, lg, sl = _start_case()
    late = dict(g, kickoff="2026-12-28T01:20Z")
    assert SC.slot(g, now, ct) == "1 hour before" and SC.slot(late, now, ct) == "11 AM"
    assert SC.slot(late, now - timedelta(minutes=10), ct) is None                   # 10:55 AM
    assert SC.slot(dict(g, kickoff="2026-12-29T01:15Z"), now, ct) is None             # Monday night, on Sunday
    assert SC.slot(dict(g, kickoff="2026-12-29T01:15Z"), datetime(2026, 12, 29, 0, 15, tzinfo=timezone.utc), ct) == "1 hour before"
    monkeypatch.setitem(SC.HEALTH.data, "injuries", {"ok": True})
    calls = []
    get = lambda u: calls.append(u) or sl
    bad = dict(g, qbStart={}, qbs={})
    board = {"games": [bad], "calls": [{"key": "k", "gameId": "1", "team": "SF", "price": 50, "call": "Value", "state": "pre"},
                                       {"key": "k2", "gameId": "1", "team": "KC", "price": 52, "call": "Pass", "state": "pre"}], "week": 16}
    SC.save_json(SC.FILE, {})                                                         # not the live file's real read
    def down(u):
        calls.append(u); raise OSError("down")
    SC.save_json(SC.FILE, {})      # not today's real file: once the app has made its daily call, no call is due
    for _ in range(5):
        SC.run(board, tb, lg, now, ct, get=down)
    assert len(calls) == SC.SECOND_TRIES                                              # down: a few tries, never a crash
    calls.clear(); SC.save_json(SC.FILE, {})
    al = SC.run(board, tb, lg, now, ct, get=get)
    assert al and "SF starting QB unknown" in al[0][1] and "1 hour before" in bad["startCheck"]["slots"]
    SC.run(board, tb, lg, now, ct, get=get)
    assert len(calls) == 1                                                            # second source: once a day
    assert SN.apply(board, now) == [] and board["calls"][0]["call"] == "Pass" and "QB unknown" in board["calls"][0]["dataHold"]


def test_every_position_code_in_the_feeds_is_known():
    """2026-12-27: the stats feed's SAF and OT weren't in the table, so 67 safeties had no grade."""
    from engine import config as C
    feeds = ("LB WR CB DT SAF RB TE DE QB K P OT G DB C OLB FS FB LS MLB DL S ILB NT T HB OL SS PK OG EDGE "
             "LDE RDE LDT RDT WLB SLB LILB RILB LCB RCB NB LT LG RG RT PR KR H").split()
    assert [p for p in feeds if p not in C.POS_GROUP] == []


def test_matchup_box_shows_who_really_plays():
    """2026-12-27: ATL showed Dalton (Jones started) and PIT an injured Rudolph; hurt receivers looked healthy; twins were added together."""
    import pandas as pd
    from engine.stats import DEF_COLS, key_players, players_today
    base = {c: 0 for c in DEF_COLS + ["targets", "carries", "attempts", "sacks_suffered", "passing_epa", "receiving_epa", "rushing_epa",
                                      "receiving_yards", "rushing_yards", "passing_yards"]}
    row = lambda i, t, n, full, pos, wk, **k: {**base, "player_id": i, "team": t, "player_name": n, "player_display_name": full, "position": pos,
                                            "week": wk, "season_type": "REG", **k}
    p = pd.DataFrame([
        row("q1", "ATL", "A.Dalton", "Andy Dalton", "QB", 2, attempts=200, passing_yards=1500, passing_epa=10),
        row("q2", "IND", "D.Jones", "Daniel Jones", "QB", 1, attempts=300, passing_yards=2500, passing_epa=60),
        row("w1", "ATL", "D.London", "Drake London", "WR", 1, targets=90, receiving_epa=30, receiving_yards=900),
        row("w2", "ATL", "K.Pitts", "Kyle Pitts Sr.", "TE", 1, targets=60, receiving_epa=10, receiving_yards=500),
        row("w3", "ATL", "R.Hurt", "Reserve Hurt", "WR", 1, targets=99, receiving_epa=10, receiving_yards=500),
        row("r1", "ATL", "B.Robinson", "Bijan Robinson", "RB", 1, carries=200, rushing_yards=1000),
        row("r2", "ATL", "B.Robinson", "Brian Robinson Jr.", "RB", 1, carries=80, rushing_yards=300),
        row("s1", "ATL", "J.Bates", "Jessie Bates III", "SAF", 1, def_interceptions=4, def_pass_defended=8)])
    ro = pd.DataFrame([{"gsis_id": i, "team": "ATL", "status": s} for i, s in
                       (("q1", "ACT"), ("q2", "ACT"), ("w1", "ACT"), ("w2", "INA"), ("w3", "RES"), ("r1", "ACT"), ("r2", "ACT"), ("s1", "ACT"))])
    kp = key_players(p, 16, ro)
    g = {"away": "ATL", "home": "TB", "matchup": {"ATL": {"runShare": 0.5}, "TB": None}, "qbStart": {"ATL": {"qb": "Daniel Jones"}},
         "injuries": [{"team": "ATL", "player": "Drake London", "status": "Out"}, {"team": "ATL", "player": "Jessie Bates III", "status": "Questionable"}]}
    players_today(g, {"keyPlayers": kp})
    x = g["matchup"]["ATL"]["players"]
    assert (x["QB"]["name"], x["WR1"]["name"], x["RB1"]["txt"].split(" car")[0]) == ("D.Jones", "K.Pitts", "200")
    assert x["Cover"]["name"] == "J.Bates" and x["Cover"]["q"] and "q" not in x["QB"]
    g["qbStart"]["ATL"]["qb"] = "Will Howard"
    players_today(g, {"keyPlayers": kp})
    assert g["matchup"]["ATL"]["players"]["QB"] == {"name": "W.Howard", "rank": None, "of": None, "txt": "no NFL passes this season"}


def test_records_move_as_soon_as_a_game_ends():
    """2026-12-27: HOU won Thursday and still read 5-9 on Sunday. A rebuilt file is never counted twice."""
    from engine.form import with_finals
    T = {"HOU": {"w": 5, "l": 9, "t": 0, "last5": "WWLLL", "streak": -3, "lastDay": "2026-12-20", "lastOpp": "JAX", "toLast3": 5},
         "PHI": {"w": 4, "l": 10, "t": 0, "last5": "WWLLL", "streak": -3, "lastDay": "2026-12-20"}}
    f = [{"state": "post", "kickoff": "2026-12-25T01:15Z", "away": "HOU", "home": "PHI", "score": {"away": 24, "home": 20}},
         {"state": "in", "kickoff": "2026-12-27T18:00Z", "away": "HOU", "home": "PHI", "score": {"away": 0, "home": 7}}]
    a = with_finals(T, f)
    assert (a["HOU"]["w"], a["HOU"]["l"], a["HOU"]["last5"], a["HOU"]["streak"], a["HOU"]["lastMargin"], a["HOU"]["lastDay"]) == (6, 9, "WLLLW", 1, 4, "2026-12-24")
    assert (a["PHI"]["l"], a["PHI"]["streak"]) == (11, -4) and T["HOU"]["w"] == 5
    assert with_finals(a, f) == a


def test_live_injuries_count_for_every_team():
    """2026-12-27: the play text says ARZ, BLT, CLV and HST, so injuries to ARI, BAL, CLE and HOU never counted in live games."""
    from engine import config as C, injuries as I
    for code, team in (("ARZ", "ARI"), ("BLT", "BAL"), ("CLV", "CLE"), ("HST", "HOU"), ("LA", "LAR"), ("WAS", "WSH")):
        ev = I.track_injuries([{"q": 1, "clock": "9:00", "text": f"Run. {code}-J.Hill was injured during the play."},
                               {"q": 1, "clock": "8:00", "text": "J.Hillman left tackle for 2 yards."}], 3, False, C.espn_abbr)
        assert [(e["team"], e["name"], e["state"]) for e in ev] == [(team, "J.Hill", "confirmed")]
    two = "Injury Update: MIA-K.Cooper has returned to the game. MIA-Z.Anderson has been ruled out"
    assert [m.group(2) for m in I.OUT_RE.finditer(two)] == ["Z.Anderson"]
    assert I.INJ_RE.search("DET-A.St. Brown was injured during the play").group(2) == "A.St. Brown"
    # a regular the depth chart moved down is still a starter
    e = {"starter": "Penei Sewell", "pos": "DL", "key": "DET|P.Sewell"}
    im = I.impact({"team": "DET", "name": "P.Sewell", "q": 1, "opp": "NYG"}, {"starters": {"DET|peneisewell": e}, "player_prior": {
        "DET|P.Sewell": {"pos": "DL", "full": "Penei Sewell"}}}, 3000)
    assert im["starter"] and im["impact"] < 0


# ---------------- audit 2026-12-27: every piece connected ----------------
def _odds(spread, first, ml_open=("-125", "+105"), ml_now=("OFF", "OFF")):
    side = lambda i: {"open": {"odds": ml_open[i]}, "close": {"odds": ml_now[i]}}
    return {"spread": spread, "moneyline": {"home": side(0), "away": side(1)}, "pointSpread": {"home": {"open": {"line": first}, "close": {"line": str(spread)}}}}


def test_old_opening_moneyline_never_sets_the_price():
    """SF was favored by 16.5 and shown at 55%: the book had pulled its moneyline and the weeks-old opening one was used."""
    from engine import board as B
    assert B.espn_ml_p(_odds(-16.5, "-1.5")) is None and B.espn_ml(_odds(-16.5, "-1.5")) == {}
    assert B.espn_ml_p(_odds(-1.5, "-1.5")) > 0.5                                   # the line never moved: still good
    assert B.espn_ml(_odds(-16.5, "-1.5", ml_now=("-1400", "+800"))) == {"home": -1400, "away": 800}
    assert B.espn_ml(_odds(-16.5, "-1.5", ml_now=("-1400", "OFF"))) == {}           # never one old side with one new side
    assert B.espn_ml(_odds(-16.5, None)) == {}                                      # can't tell how old: use the spread


def test_next_week_price_matches_its_line():
    """On the whole saved board, no price may sit far from the sportsbook line it says it comes from."""
    import json as J
    from engine import board as B, model as M
    from engine.fetch import load_json
    ev = {"id": "x1", "date": "2027-01-03T21:25Z", "season": {"year": 2026, "type": 2}, "week": {"number": 17},
          "status": {"type": {"state": "pre", "shortDetail": ""}},
          "competitions": [{"competitors": [{"homeAway": "home", "team": {"abbreviation": "SF", "id": "25"}}, {"homeAway": "away", "team": {"abbreviation": "PHI", "id": "21"}}],
                            "odds": [_odds(-16.5, "-1.5")]}]}
    from datetime import datetime, timezone
    g = B.build_game(J.loads(J.dumps(ev)), load_json(B.C.STATE + "/tables.json") or {}, {}, [], {}, {}, {}, {}, datetime(2026, 12, 27, 19, tzinfo=timezone.utc), 1.0, None)
    assert g["spreadHome"] == -16.5 and abs(g["teams"]["home"]["fair"] - M.fair_pair(16.5)[0]) < 7
    assert set(g["priceQB"]) <= {"PHI", "SF"}


def _depth(monkeypatch, tmp_path, qbs, now):
    from engine import qbstart as Q
    from engine.fetch import iso, save_json
    p = str(tmp_path / "depth.json")
    save_json(p, {t: {"at": iso(now), "qbs": [{"name": n, "espn": e, "status": s} for n, e, s in v]} for t, v in qbs.items()})
    monkeypatch.setattr(Q, "FILE", p)
    return Q


def test_one_starting_qb_in_every_tab(monkeypatch, tmp_path):
    """Predictions priced MIA with Kyle McCord from the schedule file while the Edge used Malik Willis from the depth chart."""
    from datetime import datetime, timezone
    from engine import model as M, startcheck as SC, watch as W
    now = datetime.now(timezone.utc)
    Q = _depth(monkeypatch, tmp_path, {"MIA": [("Hurt Guy", "1", "Active"), ("Malik Willis", "2", "Active")], "BUF": [("Josh Allen", "3", "Active")]}, now)
    tables = {"roster": {"MIA|M.Willis": {"espn": "2", "id": "idW"}, "BUF|J.Allen": {"espn": "3", "id": "idA"}}}
    inj = [{"team": "MIA", "player": "Hurt Guy", "status": "Out", "pos": "QB", "starter": True}]
    qbs = Q.known("g1", "BUF", "MIA", inj, tables, now)
    assert qbs == {"BUF": {"qb": "Josh Allen", "id": "idA"}, "MIA": {"qb": "Malik Willis", "id": "idW"}}
    board = {"games": [{"id": "g1", "state": "pre", "away": "BUF", "home": "MIA", "injuries": inj, "kickoff": "2099-01-01T00:00Z"}]}
    Q.run(board, tables, now)
    assert board["games"][0]["qbStart"] == qbs                              # the Edge's lookup gives the same answer
    monkeypatch.setitem(M._NGS, "x", None)
    import os
    from engine import edge as E
    key = (2026, 17, os.path.getmtime(E.FILE))
    M._NGS.clear()
    M._NGS[key] = ({"MIA": ("idOld", "Old"), "BUF": ("idA", "Josh Allen")}, {"_mu": [2.8, 15.0], "idW": [3.0, 15.0], "idA": [2.8, 15.0], "idOld": [2.5, 15.0]})
    assert M.ngs_pts(2026, 17, "MIA", "BUF", inj, qbs)[0] > 0 and M.ngs_pts(2026, 17, "MIA", "BUF")[0] < 0
    M._NGS.clear()
    st = {"qb": {"idW": [0.3, 50], "idA": [0.0, 90]}, "dsr": {"MIA": 0.5, "BUF": 0.4}}
    monkeypatch.setattr(W, "load_json", lambda *a: st)
    monkeypatch.setattr(W, "games", lambda: (_ for _ in ()).throw(FileNotFoundError("no file yet")))
    W._EQ.clear()
    assert W.eqwd_team(2026, 17, "BUF", "MIA", inj, qbs) == "MIA" and W.eqwd_team(2026, 17, "BUF", "MIA", inj) is None
    W._EQ.clear()
    g = {**board["games"][0], "priceQB": {"MIA": "Kyle McCord"}, "injuries": []}
    assert any("Predictions still uses Kyle McCord" in x for x in SC.check_game(g, {}, {}, now)[1])


def test_division_notes_use_todays_line():
    """KC @ LAC said "KC favored by 7.5" and "KC is a road underdog" on the same card (an old line in the schedule file)."""
    import pandas as pd
    from engine import watch as W
    d = pd.DataFrame([{"week": 17, "home_team": "LAC", "away_team": "KC", "spread_line": -7.5, "div_game": 1, "result": None, "season": 2026}])
    assert W.div_caution(d, 2026, 17, "KC", "LAC")["team"] == "KC"
    x = W.div_caution(d, 2026, 17, "KC", "LAC", -1.5)
    assert (x["team"], x["close"]) == ("LAC", True)
    assert W.book_line({"espnSpread": 7.5, "spreadHome": -0.96}) == 7.5 and W.book_line({"espnSpread": None, "spreadHome": 3}) == 3
    assert W._short("Marvin Harrison Jr.") == W._short("M.Harrison") and W._short("Kenneth Walker III") == W._short("K.Walker")


def test_injured_top_receiver_drops_the_qb_wr1_tag(monkeypatch):
    """The "QB + WR1" tag never noticed that the WR1 was out (two name formats compared)."""
    import pandas as pd
    from engine import watch as W
    st = {"qb": {"q1": [0.2, 90], "q2": [0.0, 90]}, "dsr": {}, "passD": {}, "names": {}, "streaks": {},
          "wrLead": {"CIN": [["w1", "J.Chase", 99], ["w2", "T.Higgins", 60]]}, "wr": {"w1": [0.5, 99], "w2": [0.4, 99]}}
    seen = []
    monkeypatch.setattr(W, "load_json", lambda *a: st)
    monkeypatch.setattr(W, "games", lambda: pd.DataFrame(columns=["season", "week", "team", "qb", "qbn"]))
    monkeypatch.setattr(W, "_pct_rank", lambda v, **k: seen.append(dict(v)) or {})
    monkeypatch.setattr(W, "_key_defenders", lambda *a: set())
    monkeypatch.setattr(W, "_key_players", lambda *a: set())
    monkeypatch.setattr(W, "_div_rows", lambda s: pd.DataFrame(columns=["week", "home_team", "away_team", "div_game", "spread_line", "result"]))
    g = {"id": "1", "state": "pre", "teams": {"away": {"team": "BAL"}, "home": {"team": "CIN"}}, "qbStart": {"CIN": {"qb": "Joe Burrow", "id": "q1"}},
         "injuries": [{"team": "CIN", "player": "Ja'Marr Chase", "status": "Out"}]}
    W.for_board({"season": 2026, "week": 17, "games": [g]})
    assert seen[0]["CIN"] == 0.2 and seen[1]["CIN"] == 0.4


def test_edge_spread_pick_uses_the_real_line():
    from engine import edge as E
    src = open(E.__file__).read()
    assert 'sh = g["espnSpread"] if g.get("espnSpread") is not None else g.get("spreadHome")' in src


def test_stats_refresh_daily_and_until_monday_night_is_in():
    """Stats were built once a week, right after the week turned over: from 2026-12-29 that is before Monday night's game is posted."""
    from datetime import datetime, timedelta, timezone
    from engine import run as R
    now = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
    L = {"graded": {"a": {"season": 2026, "week": 16, "away": "NYG", "home": "DET", "kickoff": "2026-12-29T01:15Z"}}}
    T = {"week": 17, "statsAt": (now - timedelta(hours=2)).isoformat(), "teams": {"NYG": {"lastWeek": 15}, "DET": {"lastWeek": 16}}}
    gaps = R.stats_gaps(L, T, {"season": 2026, "lastGame": "2026-12-27"}, 2026, now)
    assert gaps == ["NYG @ DET not in the Edge's numbers", "NYG week 16 not in the team stats"]
    assert R.stats_gaps(L, T, {"season": 2026, "lastGame": "2026-12-27"}, 2026, now - timedelta(hours=20)) == []      # not posted yet: normal
    assert R.stats_due(now, {}, T, gaps, False) and not R.stats_due(now, {}, T, gaps, True)                            # never during games
    assert not R.stats_due(now, {"statsTry": (now - timedelta(hours=1)).isoformat()}, T, gaps, False)
    assert not R.stats_due(now, {}, T, [], False)
    assert R.stats_due(now, {}, {**T, "statsAt": (now - timedelta(hours=21)).isoformat()}, [], False) and R.stats_due(now, {}, {}, [], False)


def test_alerts_that_need_the_finished_board_go_out_last(monkeypatch):
    """The game-day alert never named the top combo and Edge pick changes never buzzed: both ran before those were built."""
    import inspect
    from datetime import datetime, timezone
    from engine import myalerts as MA, run as R
    src = inspect.getsource(R.tick)
    at = src.index("late_pushes(board")
    assert at > src.index("ED.for_board(board)") and at > src.index('board["topCombos"]') and at > src.index("SC.run(board")
    sent = []
    monkeypatch.setattr(R.P, "send", lambda t, b, **k: sent.append((t, b)) or True)
    monkeypatch.setattr(MA, "owner_store", lambda: (None, {}))
    g = {"id": "1", "state": "pre", "away": "SF", "home": "KC", "kickoff": "2026-12-27T21:25Z", "teams": {"away": {"team": "SF", "fair": 47}, "home": {"team": "KC", "fair": 53}},
         "edge": {"pick": "KC", "chance": 58.0}}
    combo = {"legs": [{"team": "DET"}, {"team": "KC"}], "cost": 9, "oneIn": 9}
    board = {"games": [g], "calls": [], "topCombos": {"thisWeek": {"cheap": [combo]}}}
    rs, now = {"flipSeen": {"1": {"edge": ["SF", 61.0]}}}, datetime(2026, 12, 27, 17, 0, tzinfo=timezone.utc)      # numbers from before a repair: no push
    R.late_pushes(board, rs, now, {"top3"}, [])
    assert "Top combo under 10c: DET+KC" in sent[0][1] and rs["flipSeen"]["1"]["edge"] == ["KC", 58.0]
    g["edge"] = {"pick": "SF", "chance": 57.0}
    g["startCheck"] = {"hold": ["KC starting QB unknown"]}
    R.late_pushes(board, rs, now, set(), [])
    assert len(sent) == 1 and rs["flipSeen"]["1"]["edge"] == ["KC", 58.0]          # on hold: wait, don't forget
    g["startCheck"] = {"hold": []}
    R.late_pushes(board, rs, now, set(), [])
    assert "Edge pick flipped: now SF" in sent[1][1]


def test_a_job_that_keeps_failing_or_stops_is_reported(monkeypatch, tmp_path):
    from datetime import datetime, timedelta, timezone
    from engine import alarm as AL, run as R
    sent = []
    monkeypatch.setattr(AL, "FILE", str(tmp_path / "alarm.json"))
    monkeypatch.setattr(AL.P, "send", lambda t, b, **k: sent.append(t) or True)
    now = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
    for h in (0, 3, 7, 8):
        AL.steps({"edge": {"error": "KeyError"}}, now + timedelta(hours=h))
    assert sent == ["App problem: edge"]
    AL.steps({}, now + timedelta(hours=9))
    assert sent[1:] == ["Working again: edge"]
    monkeypatch.setattr(R, "load_json", lambda p, d=None: {"at": "2026-12-15T00:00:00Z", "studies": {"form": {"ok": False}}} if "retest_log" in p else {})
    o = R.overdue(now)
    assert "Edge numbers" not in R.overdue(now, now - timedelta(days=1)) and "Edge numbers" in R.overdue(now, now - timedelta(days=3))
    assert o["weekly re-test"]["error"] == "failed: form" and o["Edge numbers"]["error"] == "never updated"
    rs = {}
    R.STEP_FAILS.clear()
    R.STEP_FAILS["weekly review"] = {"at": now.isoformat(), "error": "x"}
    R.keep_rare_fails(rs, now)
    R.STEP_FAILS.clear()
    R.keep_rare_fails(rs, now + timedelta(hours=5))
    assert "weekly review" in R.STEP_FAILS                                          # a once-a-week failure stays visible for a day
    R.STEP_FAILS.clear()
    R.keep_rare_fails(rs, now + timedelta(hours=25))
    assert not R.STEP_FAILS and not rs["rareFails"]


def test_edge_record_failure_is_not_hidden(monkeypatch):
    import pytest
    from engine import edgetrack as ET
    ran = []
    monkeypatch.setattr(ET, "grade", lambda b: 1 / 0)
    for n in ("log", "attach", "candidate_flips", "summary"):
        monkeypatch.setattr(ET, n, lambda b, n=n: ran.append(n))
    with pytest.raises(ZeroDivisionError):
        ET.run({})
    assert len(ran) == 4


def test_old_edge_candidate_is_ignored(monkeypatch):
    from engine import edgetrack as ET
    monkeypatch.setattr(ET, "load_json", lambda p, d=None: {"fitAt": "2026-12-27T16:50:00Z"})
    assert not ET.newer({"fitAt": "2026-12-22T17:53:00Z"}) and ET.newer({"fitAt": "2026-12-29T11:00:00Z"}) and not ET.newer({})


def test_jobs_keep_each_other_running(monkeypatch):
    from datetime import datetime, timezone
    from engine import keepalive as K
    u = lambda *a: datetime(*a, tzinfo=timezone.utc)
    assert K.retest_due(u(2026, 12, 29, 11, 5), "2026-12-22T17:51:00Z")             # Tuesday 5:05 AM Central
    assert not K.retest_due(u(2026, 12, 29, 10, 0), "2026-12-22T17:51:00Z")         # 4 AM: Monday night may not be posted
    assert not K.retest_due(u(2026, 12, 30, 0, 0), "2026-12-29T11:30:00Z")          # done this week
    assert not K.retest_due(u(2026, 12, 29, 14, 0), "2026-12-22T17:51:00Z", ["2026-12-29T11:05:00Z"])      # just tried
    calls, state = [], {K.WATCH: [], K.LOOP: [{"databaseId": 7, "status": "in_progress", "createdAt": "2026-12-27T19:00:00Z"}], K.RETEST: []}
    monkeypatch.setenv("GITHUB_REPOSITORY", "x/y")
    monkeypatch.setenv("GITHUB_RUN_ID", "7")
    monkeypatch.setattr(K, "runs", lambda wf: state[wf])
    monkeypatch.setattr(K, "retest_due", lambda *a: False)
    fails = [2]

    def gh(*a):
        if a[:2] == ("workflow", "run") and fails[0]:
            fails[0] -= 1
            raise RuntimeError("GitHub hiccup")
        calls.append(a[2])
    monkeypatch.setattr(K, "gh", gh)
    assert K.main("next") == 0 and calls == [K.LOOP, K.WATCH]                       # retried, and the watchdog was missing
    monkeypatch.setenv("GITHUB_RUN_ID", "8")
    assert K.main("loop") == 0 and len(calls) == 2                                  # a loop is running: leave it


def test_weekly_review_rerun_is_todays_engine(monkeypatch):
    from engine import model as M, weekreview as WR
    r = {"key": "k", "season": 2026, "week": 15, "away": "NE", "home": "KC", "calls": {}}
    snap = {"spreadHome": -3.0, "inj": {}, "qbs": {"KC": {"qb": "P", "id": "a"}}}
    got = []
    base = WR.rerun_game(r, snap, {})["KC"]["fair"]
    monkeypatch.setattr(M, "ngs_pts", lambda s, w, h, a, i, q: got.append(q) or (2.0, "x"))
    assert WR.rerun_game(r, snap, {})["KC"]["fair"] > base and got == [snap["qbs"]]


# ---------- getting ready to sell (2026-12-27): sources in one place, owner settings, public track record ----------
def test_every_outside_address_is_in_sources():
    """A licensed feed can only replace a free one easily if no other engine file holds an address of its own."""
    import glob
    import re
    root = os.path.join(os.path.dirname(__file__), "..", "engine")
    bad = [f"{os.path.basename(p)}: {u}" for p in glob.glob(os.path.join(root, "*.py")) if not p.endswith("sources.py")
           for u in re.findall(r"https?://[^\s\"')]+", open(p).read()) if not u.startswith("https://ntfy.sh")]
    assert not bad, bad


def test_replacement_feed_is_used(monkeypatch):
    from engine import fetch as F, sources as SRC
    assert SRC.name_of(SRC.url("espn_summary") + "?event=1") == "espn_summary"
    assert SRC.name_of(SRC.url("espn_depth").format(t="kc")) == "espn_depth"
    assert SRC.name_of(SRC.url("espn_roster").format(e=9) + "/3/roster") == "espn_roster"
    assert SRC.name_of("https://example.invalid/x") is None
    monkeypatch.setitem(SRC.REPLACE, "espn_", lambda u: {"from": "all", "url": u})
    monkeypatch.setitem(SRC.REPLACE, "espn_summary", lambda u: {"from": "summary"})
    assert F._get(SRC.url("espn_injuries"))["from"] == "all"
    assert F._get(SRC.url("espn_summary") + "?event=1")["from"] == "summary"
    assert SRC.replacement(SRC.url("kalshi")) is None


def test_track_record_counts_only_picks_saved_before_the_game():
    from engine import record as RD
    ko = "2026-12-20T18:00Z"
    g = {"season": 2026, "week": 15, "kickoff": ko, "away": "KC", "home": "BUF", "final": "KC 10 — BUF 20", "pick": "BUF",
         "pickFair": 71.0, "right": True, "tie": False, "winner": "BUF", "calls": {"BUF": {"call": "Value"}, "KC": {"call": "Pass"}}}
    L = {"graded": {"2026-w15|1": g, "2026-w15|2": {**g, "right": False, "winner": "KC"}, "2026-w15|3": g, "2026-w15|4": g, "2026-w15|5": {**g, "tie": True, "right": False}}}
    snaps = {"2026-w15|1": {"at": "2026-12-20T17:55:00Z"}, "2026-w15|2": {"at": "2026-12-20T18:03:00Z"},
             "2026-w15|3": {"at": "2026-12-20T17:55:00Z", "backfilled": True},   # rebuilt: never counted
             "2026-w15|4": {"at": "2026-12-20T19:00:00Z"}, "2026-w15|5": {"at": "2026-12-20T17:00:00Z"}}
    e = {"season": 2026, "week": 15, "kickoff": ko, "at": "2026-12-20T17:55:00Z", "away": "KC", "home": "BUF", "grade": "A",
         "score": {"BUF": 80, "KC": 20}, "result": {"home": 20.0, "away": 10.0, "pick": "W"}}
    d = RD.build(L, snaps, {"1": e, "2": {**e, "rebuilt": True}, "3": {**e, "result": None}})
    p = d["predictions"]
    assert (p["all"]["w"], p["all"]["l"], p["all"]["t"], p["leftOut"]) == (1, 1, 1, 1)
    assert p["all"]["won"] == 50 and p["all"]["said"] == 71 and p["grades"][0]["grade"] == "B"
    assert d["edge"]["all"]["w"] == 1 and len(d["edge"]["rows"]) == 1 and d["edge"]["leftOut"] == 0
    assert d["buys"] == {"n": 3, "won": 2}      # games 1, 2 and 5; the test data calls BUF the winner in 1 and 5


def test_track_record_audit_spots_a_changed_pick():
    from engine import record as RD
    from datetime import datetime, timezone
    row = {"id": "1", "kickoff": "2026-12-20T18:00Z", "pick": "BUF", "chance": 71.0, "wk": "Week 15", "game": "KC @ BUF"}
    d = {"edge": {"rows": []}, "predictions": {"rows": [row]}}
    t = [("b", datetime(2026, 12, 20, 18, 5, tzinfo=timezone.utc)), ("a", datetime(2026, 12, 20, 17, 50, tzinfo=timezone.utc))]

    def pub(fair):
        up = {"games": [{"id": "1", "state": "pre"}], "calls": [{"gameId": "1", "team": "BUF", "fair": fair}, {"gameId": "1", "team": "KC", "fair": 100 - fair}]}
        return {"a": up, "b": {"games": [{"id": "1", "state": "in"}]}}
    assert RD.audit(d, t, pub(71.0).get)["matched"] == 1
    assert RD.audit(d, t, pub(40.0).get)["problems"] == ["predictions Week 15 KC @ BUF: different"]
    assert RD.audit(d, [], pub(71.0).get)["problems"] == ["predictions Week 15 KC @ BUF: no public copy found"]


def test_owner_settings_are_only_in_site_js():
    """Renaming or moving the app is one file: the app and engine never spell out the address or repo themselves."""
    import glob
    from engine import config as C, sync, watchdog
    root = os.path.join(os.path.dirname(__file__), "..")
    for p in [os.path.join(root, "docs", "app.js")] + glob.glob(os.path.join(root, "engine", "*.py")):
        s = open(p).read()
        for k in ("url", "repo", "syncTopic"):
            assert C.SITE[k] not in s, (p, k)
    assert sync.topic({}) == C.SITE["syncTopic"] and watchdog.site_url() == C.SITE["url"]


def test_strongest_picks_need_both_at_70_on_the_same_team():
    from engine import both_study as BS, record as RD
    assert BS.both("BUF", 70, "BUF", 70.0) and not BS.both("BUF", 69, "BUF", 90) and not BS.both("BUF", 80, "KC", 80)
    assert not BS.both("BUF", None, "BUF", 90)
    g = lambda e, f: {"edge": {"score": {"BUF": e, "KC": 100 - e}}, "teams": {"home": {"team": "BUF", "fair": f}, "away": {"team": "KC", "fair": None if f is None else 100 - f}}}
    b = {"games": [g(75, 72.0), g(65, 90.0), g(20, 80.0), g(75, None), {"teams": {}}], "nextWeek": [g(20, 25.0)]}
    BS.for_board(b)
    assert [x.get("both") for x in b["games"]] == ["BUF", None, None, None, None] and b["nextWeek"][0]["both"] == "KC"
    row = {"id": "1", "kickoff": "2026-12-20T18:00Z", "saved": "2026-12-20T17:00Z", "pick": "BUF", "chance": 71.0, "grade": "B", "r": "W"}
    pr = [row, {**row, "id": "2", "kickoff": "2027-01-03T18:00Z", "r": "L"}, {**row, "id": "3"}, {**row, "id": "4"}]
    er = [{**row, "chance": 81}, {**row, "id": "2"}, {**row, "id": "3", "pick": "KC"}]
    s = RD.strongest_rows(pr, er)
    assert [(r["id"], r["chance"], r["early"]) for r in s] == [("1", 76.0, True), ("2", 71.0, False)]


def test_strongest_picks_study_counts():
    from engine import both_study as BS
    rows = [(2026, 75, 80.0, True), (2026, 25, 20.0, True), (2026, 75, 60.0, True), (2025, 80, 25.0, False), (2018, 10, 10.0, False)]
    t = BS.summarize(rows)
    assert [(x["label"], x["w"], x["l"], x["restW"], x["restL"]) for x in t] == \
        [("2026", 1, 1, 1, 0), ("2024–2025", 0, 0, 1, 0), ("2018–2023", 1, 0, 0, 0)]


def test_edge_strongest_list_keeps_weeks_apart():
    """2026-12-27: SF's A+ for next week's PHI @ SF sat unlabeled above its C for today's SF @ KC."""
    js = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "app.js")).read()
    view = js[js.index("function edgeView()"):js.index("// ---------- Playoffs (Rick 2026-12-04)")]
    assert "lockGroups(nw" in view[view.index("nextHead("):] and view.count("lockGroups(") == 1      # next week's picks only inside its section
    assert "nextTag(l.gameId)" in js                                                                 # and always labeled
    assert "games.concat(late" not in view


def test_next_week_stays_shut_until_tapped():
    """Rick 2026-12-27: "I shouldn't be seeing next week games unless I'm trying to"."""
    js = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "app.js")).read()
    assert "lateWeek" not in js                                                    # never opens by itself
    assert 'next ? S.nextOpen.has(key)' in js and "S.nextOpen.clear()" in js      # an opened one is not remembered
    import re
    for line in js.splitlines():
        if "<h2" in line and re.search(r"<h2[^>]*>(\$\{label\}|Next week)", line):
            assert 'data-next="1"' in line, line[:120]
    from engine import myalerts as MA
    g = {"id": "9", "state": "pre", "away": "PHI", "home": "SF", "edge": {"pick": "SF", "chance": 86.0}}
    assert MA._picks({"games": [], "nextWeek": [g]}) == {} and "9" in MA._picks({"games": [g]})      # no pushes about it either
    assert ': "nextWeek";' not in js                                               # builders never fall over to next week


def test_pregame_details_stay_on_live_and_finished_games(monkeypatch, tmp_path):
    """Rick 2026-12-27: "make sure that all game data and everything is available to review for every game"."""
    from datetime import datetime, timedelta, timezone
    from engine import kickfile as KF
    monkeypatch.setattr(KF, "FILE", str(tmp_path / "kickoff.json"))
    now = datetime(2026, 12, 27, 17, 55, tzinfo=timezone.utc)
    game = lambda **k: dict({"id": "1", "kickoff": "2026-12-27T18:00Z", "teams": {"away": {"team": "TB"}, "home": {"team": "ATL"}}}, **k)
    pre = game(state="pre", edge={"pick": "TB", "notes": ["ATL WR out"], "fill": [{"team": "TB"}], "matchup": {"TB": {}}}, hist=[["t", -3, 62, 39]],
               teams={"away": {"team": "TB", "price": 62.0}, "home": {"team": "ATL", "price": 39.0}})
    KF.run({"games": [pre]}, now)
    KF.run({"games": [game(state="pre", edge=None)]}, now)                       # one failed Edge run doesn't wipe what was saved
    for state in ("in", "post"):
        g = game(state=state, edge={"pick": "TB", "frozen": True})
        KF.run({"games": [g]}, now + timedelta(hours=3))
        assert g["edge"]["notes"] == ["ATL WR out"] and g["edge"]["fill"] and g["edge"]["matchup"] and g["edge"]["frozen"]
        assert g["kick"]["teams"]["TB"]["price"] == 62.0
    KF.run({"games": []}, now + timedelta(days=KF.KEEP_DAYS + 1))
    assert KF.load_json(KF.FILE, None) == {}


def test_quarter_table_never_breaks_words_into_letters():
    """The finished-game table broke QB names one letter a line, so each row was a screen tall (Rick 2026-12-27)."""
    import re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    css = open(os.path.join(root, "docs", "style.css")).read()
    assert not re.search(r"\.qtr[^{}]*\{[^}]*(overflow-wrap:\s*anywhere|break-all)", css)


def test_sure_edge_picks_are_counted_apart():
    from engine import both_study as BS, record as RD
    t = BS.edge_only([(2026, 65, 50, True), (2026, 35, 50, True), (2026, 64, 50, True), (2025, 20, 50, False), (2018, 90, 50, False)])
    assert [(x["w"], x["l"], x["games"]) for x in t] == [(1, 1, 3), (1, 0, 1), (0, 1, 1)]
    e = {"season": 2026, "week": 15, "kickoff": "2026-12-20T18:00Z", "at": "2026-12-20T17:55:00Z", "away": "KC", "home": "BUF", "grade": "B",
         "score": {"BUF": 65, "KC": 35}, "result": {"home": 20.0, "away": 10.0, "pick": "W"}}
    late = {**e, "kickoff": "2027-01-03T18:00Z", "at": "2027-01-03T17:55:00Z", "result": {"home": 3.0, "away": 10.0, "pick": "L"}}
    u = RD.build({"graded": {}}, {}, {"1": e, "2": late, "3": {**e, "score": {"BUF": 64, "KC": 36}}})["edge"]["sure"]
    assert (u["all"]["w"], u["all"]["l"], u["clean"]["w"], u["clean"]["l"]) == (1, 1, 0, 1)


def test_wins_go_to_the_qb_who_really_played():
    """The schedule file listed Mariota for games Jayden Daniels played (found 2026-12-27)."""
    import pandas as pd
    from engine import edge as E
    G = pd.DataFrame([dict(game_id=f"2024_0{w}_WAS_NYG", gameday=f"2024-09-0{w}", week=w, season=2024, home_team="NYG", away_team="WAS",
                           home_qb_id="jones", away_qb_id=q, home_qb_name="Jones", away_qb_name=q, result=-3.0)
                      for w, q in ((1, "daniels"), (2, "mariota"), (3, "mariota"), (4, None))])
    P = pd.DataFrame([dict(game_id=f"2024_0{w}_WAS_NYG", posteam=t, passer_player_id=q, qb_dropback=1)
                      for w, t, q, n in ((1, "WAS", "daniels", 30), (2, "WAS", "daniels", 30), (2, "WAS", "wr_trick", 1),
                                         (3, "WAS", "mariota", 5), (3, "WAS", "daniels", 9), (1, "NYG", "jones", 20)) for _ in range(n)])
    now = E.qb_records(E.real_starters(G, P))[1]
    assert now["daniels"] == [2.0, 2]        # week 2 corrected
    assert now["mariota"] == [1.0, 1]        # week 3: he did start, then left
    assert now["jones"] == [0.0, 4]          # no plays on file for weeks 2-4: left as listed
    assert G.away_qb_id[1] == "mariota"      # the input is not changed


def test_started_game_is_never_lost_under_the_finished_list():
    """2026-12-27: JAX @ DAL kicked off and sat under 14 finished games, marked not started, until the next cloud check."""
    import json
    import subprocess
    js = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "app.js")).read()

    def cut(start, end):
        i = js.index(start)
        return js[i:js.index(end, i) + len(end)]
    code = cut("const due = g", ";\n") + cut("const liveOrDue = g", ";\n") + cut("const dayKey = t", ";\n") + cut("function weekSplit(", "\n}\n") + """
      Date.now = () => Date.parse("2026-12-28T01:25:00Z");
      const G = [["fin", "post", "2026-12-27T18:00Z"], ["jax", "pre", "2026-12-28T01:20Z"], ["on", "in", "2026-12-28T01:00Z"],
                 ["late", "pre", "2026-12-28T03:20Z"], ["mnf", "pre", "2026-12-29T01:15Z"]].map(([id, state, kickoff]) => ({ id, state, kickoff }));
      const W = weekSplit(G);
      console.log(JSON.stringify([Object.fromEntries(Object.entries(W).map(([k, l]) => [k, l.map(g => g.id)])), G.filter(liveOrDue).map(g => g.id)]));"""
    split, polled = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert split == {"live": ["on"], "due": ["jax"], "today": ["late"], "later": ["mnf"], "fin": ["fin"]}
    assert polled == ["jax", "on"]
    lists = js[js.index("function weekLists("):js.index("const nextHead")]
    assert lists.index("Live now") < lists.index("W.due.length") < lists.index("if (today.length)") < lists.index("if (top) h += past") < lists.index("if (up.length)")
    # the phone asks ESPN once kickoff has passed, even when no game is marked live yet
    assert "if (b.games.some(liveOrDue)) await liveScores();" in js and "!S.B.games.some(liveOrDue)) return;" in js


# ---------- Test tab (Rick 2026-12-28: "truly test it and keep it separate from the edge") ----------
def test_lab_merged_grades():
    """Rick 2026-12-28: "can we combine the a and b?": only games both grade A or B on the SAME team, split by pairing."""
    from engine import lab as LB
    P = lambda *a: set(LB.pairs(*a))
    assert P(["KC", 75], ["KC", 91]) == {"edge", "pred", "both", "aa"}
    assert P(["KC", 74.9], ["KC", 75]) == P(["KC", 80], ["KC", 60]) == {"edge", "pred", "both", "ab"}
    assert P(["KC", 60], ["KC", 74]) == {"edge", "pred", "both", "bb"}
    assert P(["KC", 80], ["HOU", 80]) == {"edge", "pred"}                     # different teams never merge
    assert P(["KC", 80], ["KC", 59.9]) == {"edge"} and P(None, ["KC", 62]) == {"pred"} and P(["KC", None], None) == set()
    # the C + B group (Rick 2026-12-28): the Edge a C and Predictions a B, same team, never a Lock
    assert P(["KC", 59.9], ["KC", 60]) == P(["KC", 51], ["KC", 74.9]) == {"pred", "cb"}
    assert P(["KC", 55], ["HOU", 65]) == P(["KC", 55], ["KC", 75]) == {"pred"} and P(["KC", 65], ["KC", 55]) == {"edge"}


def test_lab_keeps_only_ideas_ahead_of_the_edge_and_predictions():
    """Rick 2026-12-28: "eliminate ideas that aren't giving an advantage over edge and prediction"."""
    from engine import lab as LB
    M = LB.load_json(LB.MODEL, {})
    assert set(M["versions"]) == {i[0] for i in LB.IDEAS}
    for k, v in M["versions"].items():
        assert LB.ahead(v["backtest"], M["edge"], M["pred"]), k
    m = M["merged"]
    assert LB.ahead(m["both"], m["edge"], m["pred"])
    for b in LB.WEIGHT:
        assert sum(m[k][b]["games"] for k in ("aa", "ab", "bb")) == m["both"][b]["games"]


def test_lab_never_touches_the_edge(tmp_path, monkeypatch):
    """Its picks sit in g["lab"], its record in its own file, and the Edge's own picks and files stay byte for byte the same."""
    import copy
    from engine import edge as E, edgetrack as ET, lab as LB
    for n in ("FILE", "LOG"):
        monkeypatch.setattr(LB, n, str(tmp_path / f"lab_{n}.json"))
    monkeypatch.setattr(ET, "FILE", str(tmp_path / "edge_log.json"))
    b = ET.load_json(os.path.join(os.path.dirname(E.__file__), "..", "docs", "data", "board.json"), {})
    pre = [g for g in b["games"] + b["nextWeek"] if g["state"] == "pre" and (g.get("edge") or {}).get("pick")]
    es = ET.load_json(E.FILE, {})
    if not pre or es.get("season") != b["season"]:
        import pytest
        pytest.skip("no upcoming games in the saved board")
    teams = es["teams"]
    ET.save_json(LB.FILE, {"at": "9999", "season": b["season"], "teams": teams})
    ET.save_json(ET.FILE, {"games": {}})
    edge0, log0 = copy.deepcopy([g["edge"] for g in pre]), open(ET.FILE).read()
    board = {"season": b["season"], "week": 17, "games": pre, "nextWeek": []}
    from datetime import datetime, timezone
    LB.run(board, b["season"], datetime(2026, 12, 28, tzinfo=timezone.utc))
    assert [g["edge"] for g in pre] == edge0 and open(ET.FILE).read() == log0
    # the other tests stay silent: only games on a combination carry anything, and only both picks and the pairing
    log = ET.load_json(LB.LOG, {})
    ids = [i[0] for i in LB.IDEAS]
    assert set(log["games"]) == {str(g["id"]) for g in pre} and log["since"].startswith("2026-12-28")
    for g in pre:
        v = log["games"][str(g["id"])]["v"]
        assert set(v) - {"pred"} == {*ids, "edge"} and v["edge"] == [g["edge"]["pick"], g["edge"]["chance"]]
        assert (g.get("lab") or {}).get("pair") == LB.pair(v) and (not g.get("lab") or set(g["lab"]["v"]) == {"edge", "pred"})
    assert "edgeTrack" not in board and [m["id"] for m in board["labInfo"]["past"]] == ["aa", "ab", "bb", "both", "cb"] and set(board["labInfo"]) == {"seasons", "past"}
    # the new inputs are zero, with no weight, in the Edge's own model
    assert not set(E.LAB_X) & set(E.MARGIN_F) and not set(E.LAB_X) & set((ET.load_json(E.MODEL, {})["margin"]["w"]))
    # a final grades every silent idea, the Edge, Predictions and the combination on the picks saved before kickoff
    g = pre[0]
    log["games"][str(g["id"])]["v"].update(edge=[g["home"], 80], pred=[g["home"], 62]); ET.save_json(LB.LOG, log)
    done = {"season": b["season"], "week": 17, "nextWeek": [], "games": [{**g, "lab": None, "state": "post", "detail": "Final", "score": {"home": 30, "away": 3}}]}
    LB.run(done, b["season"], datetime(2026, 12, 29, tzinfo=timezone.utc))
    ideas, merged = LB.record(b["season"])
    for i in ids:
        assert ideas[i] == ([1, 0] if log["games"][str(g["id"])]["v"][i][0] == g["home"] else [0, 1])
    assert ideas["edge"] == ideas["pred"] == merged["ab"] == merged["both"] == [1, 0] and merged["aa"] == merged["bb"] == [0, 0]
    assert done["games"][0]["lab"]["pair"] == "ab"


def test_locks_record_is_the_other_tabs_own_picks(monkeypatch):
    """Rick 2026-12-28: "Just like the other tabs": the season from week 1, built from the picks the Edge and Predictions records show."""
    from engine import edgetrack as ET, lab as LB
    row = lambda h, s, gr, r, **k: {"season": 2026, "week": 3, "short": f"X @ {h}", "home": h, "away": "X", "kickoff": "2026-09-27", "score": {h: s, "X": 100 - s}, "grade": gr,
                                    "result": {"home": 20.0, "away": 10.0, "pick": r}, **k}
    monkeypatch.setattr(ET, "_rows", lambda s: [row("A", 80, "A", "W", rebuilt=True), row("B", 62, "B", "L"), row("C", 90, "A+", "W"), row("D", 70, "B", "W"), row("E", 70, "B", "W"), row("F", 55, "C", "W")])
    g = lambda h, pick, p: {"season": 2026, "week": 3, "home": h, "away": "X", "pick": pick, "pickFair": p, "right": True, "final": ""}
    L = {"graded": {i: r for i, r in enumerate([g("B", "B", 74.9), g("C", "C", 66), g("D", "X", 66), g("E", "E", 59), g("F", "F", 68)])}}
    bt = {"season": 2026, "list": [{"week": 3, "home": "A", "away": "X", "pick": "A", "pickFair": 88, "right": True, "tie": False, "final": ""}]}
    b = {"season": 2026, "week": 3, "games": [{"home": "A", "away": "X", "state": "post"}, {"home": "D", "away": "X", "state": "post"},
                                                  {"home": "F", "away": "X", "state": "post"}]}
    LB.summary(b, L, bt)
    t = b["labTrack"]
    assert t["season"]["pick"] == [2, 1] and t["rebuilt"] == 1      # D: they picked different teams; E: a C
    assert {x["pick"]: (x["gr"], x["r"]) for x in t["weeks"][0]["list"]} == {"A": ("aa", "W"), "B": ("bb", "L"), "C": ("ab", "W")}
    assert b["games"][0]["lab"]["pair"] == "aa" and "lab" not in b["games"][1]
    # an Edge C with a Predictions B has its own record and is never in the Locks record
    assert b["cbTrack"]["season"]["pick"] == [1, 0] and b["cbTrack"]["weeks"][0]["list"][0]["pick"] == "F" and b["games"][2]["lab"]["pair"] == "cb"


def test_one_edge_tab_with_locks_first():
    """Rick 2026-12-29: two tabs, Edge and Playoffs. Locks score every game; C + B is never counted as a Lock."""
    import json
    import re
    import subprocess
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")
    js, page = open(os.path.join(root, "app.js")).read(), open(os.path.join(root, "index.html")).read()
    assert re.findall(r'data-mode="(\w+)"', page) == ["edge", "po"] and '["edge", "po"]' in js      # buttons and swipe alike
    assert "labInfo.rows" not in js                                                                 # silent tests never show

    def cut(start, end):
        i = js.index(start)
        return js[i:js.index(end, i) + len(end)]
    code = cut("const PAIRS = ", ";\n") + cut("const isLock = ", ";\n") + cut("const isNextBest = ", ";\n") + cut("const GROUPS = ", ";\n") + """
      const G = ["aa", "ab", "bb", "cb", null].map(p => ({ lab: p && { pair: p } })).concat({});
      console.log(JSON.stringify(GROUPS.map(([n, is]) => G.filter(is).length)));"""
    assert json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout) == [3, 1, 2]      # every game in exactly one group


def test_bracket_in_the_app_matches_the_engine():
    """Rick 2026-12-29: tap a team to play your own road. Without taps the app must draw the engine's own bracket."""
    import json
    import subprocess
    import numpy as np
    from engine import playoffs as PO
    js = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "app.js")).read()
    rng = np.random.default_rng(3)
    p = np.round(rng.normal(0, 5, 32), 1)
    res = {k: rng.random(32) for k in ("div", "wins", "po")}
    br = PO.bracket(res, p, 1.8, 12.7, [])
    P = {"bracket": br, "teams": {t: {"rating": float(p[PO.IX[t]])} for t in PO.TEAMS}}

    def cut(start, end):
        i = js.index(start)
        return js[i:js.index(end, i) + len(end)]
    code = cut("const PHI = ", ";\n") + cut("const brKey = ", ";\n") + cut("function brPlay(", "\n}\n") + f"const P = {json.dumps(P)};" + """
      const g0 = P.bracket.games[0], lose = g0.pick === g0.home ? g0.away : g0.home, a = brPlay(P, {}), b = brPlay(P, { [brKey(g0.home, g0.away)]: lose });
      const blind = brPlay({ ...P, bracket: { ...P.bracket, games: [] } }, {});
      console.log(JSON.stringify([a, b.games.filter(g => g.round === "DIV").some(g => [g.home, g.away].includes(lose)), b.games.length, blind.games.map(g => g.pHome)]));"""
    a, moved, n, blind = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    key = lambda x: [(g["round"], g["home"], g["away"], g["pick"], g["pHome"]) for g in x["games"]]
    assert key(a) == key(br) and a["champion"] == br["champion"] and moved and n == 13
    assert all(abs(x - g["pHome"]) <= 1 for x, g in zip(blind, br["games"]))      # the app's own chance formula agrees


def test_record_against_the_odds():
    from engine import race as RA
    assert RA.fair_home(-150, 130) == 58.0 and RA.fair_home(100, 100) == 50.0
    odds = {"1|A|B": 70.0, "1|C|D": 40.0}
    t = RA.count([("1|A|B", "A", "A", True), ("1|C|D", "C", "C", True), ("1|E|F", "E", "E", False)], odds)
    assert t == {"w": 2, "l": 0, "exp": 1.1, "fav": [1, 1]}      # no odds = left out; the favorite D lost


def test_lab_ideas_are_never_repeated():
    """Rick 2026-12-28: "Do not repeat the same idea". Every live idea is on the list of ideas tried, once."""
    import re
    from engine import lab as LB
    t = LB.load_json(LB.TRIED, {})["ideas"]
    norm = [re.sub(r"[^a-z0-9]", "", x["name"].lower()) for x in t]
    assert len(set(norm)) == len(norm) and all(x["out"] in ("live", "edge", "no", "removed") and x["when"] for x in t)
    live = {x["id"] for x in t if x["out"] == "live"}
    assert live == {i[0] for i in LB.IDEAS} - {LB.MAIN} | {"both", "cb"}
    assert "pay" not in live and sum(LB.WEIGHT.values()) == 1 and max(LB.WEIGHT, key=LB.WEIGHT.get) == "thisYear"


def _par_legs(n=16, locks=2):
    from engine import parlays as P
    out = []
    for i in range(n):
        est = 85 - i if i < locks else 74 - i
        out.append(P.mark({"gameId": str(i), "team": f"T{i}", "opp": f"O{i}", "label": "", "price": est, "fair": est, "est": est, "dog": False, "why": []},
                          f"T{i}", 80 if i < locks else 65))
        out.append(P.mark({"gameId": str(i), "team": f"O{i}", "est": 100 - est, "price": 100 - est, "fair": 100 - est, "dog": True, "why": []}, f"T{i}", 65))
    return out


def test_first_spread_out_rule_reuses_only_locks():
    """The first rule for "one team (Cleveland) sank several bets", still compared behind the scenes."""
    from collections import Counter
    from engine import parlays as P
    legs = _par_legs()
    mix, top = P.mix_set(legs), P.top_set(legs)
    assert {k: len(t) for k, t in mix.items()} == {k: len(t) for k, t in top.items()} == {3: 3, 4: 4, 5: 5, 6: 6}
    use = Counter(l["team"] for t in mix.values() for l in t)
    assert use["T0"] == use["T1"] == 4 and max(n for t, n in use.items() if t not in ("T0", "T1")) == 1
    assert all(len({l["gameId"] for l in t}) == k for s in (mix, top) for k, t in s.items())      # one leg per game
    assert P.any_hits(mix.values()) > P.any_hits(top.values()) == round(math.prod(l["est"] / 100 for l in top[3]) * 100, 1)
    no_locks = Counter(l["team"] for t in P.mix_set(_par_legs(locks=0)).values() for l in t)
    assert max(no_locks.values()) <= P.MAX_USE
    assert list(P.mix_set(_par_legs(4))) == [3, 4] and P.mix_set(_par_legs(2)) == {}              # few games left: fewer sizes
    split = P.mark({"gameId": "x", "team": "A", "est": 90}, "B", 90)                              # the Edge picks the other team
    assert not split["agree"] and not split["lock"] and split["edge"] == 10


def test_built_tickets_never_lean_on_one_team():
    """Rick 2026-12-28: teams must not "get spread through multiple tickets too many times". Two tickets at most, Locks too."""
    from collections import Counter
    from engine import parlays as P
    legs = _par_legs(12)
    for sizes, most in (([3, 3], 1), ([3, 3, 3], 2), ([3, 4, 5], 2), ([3, 4, 5, 6], 2), ([3] * 6, 2), ([4] * 4, 2)):
        ts = P.cap_set(legs, sizes)
        assert [len(t) for t in ts] == sorted(sizes) and len({frozenset(l["gameId"] for l in t) for t in ts}) == len(ts)
        assert max(Counter(l["team"] for t in ts for l in t).values()) == most, sizes
        assert all(len({l["gameId"] for l in t}) == len(t) for t in ts)
    few = P.cap_set(_par_legs(4), [3, 3, 3])                      # 9 spots, 4 games: repeats are needed, but never the same ticket twice
    assert len({frozenset(l["gameId"] for l in t) for t in few}) == 3
    assert P.cap_set(_par_legs(3), [3, 3])[1:] == [] and P.cap_set(_par_legs(2), [3]) == []


def test_shown_spread_out_parlays_use_a_team_twice_at_most():
    """Rick 2026-12-28 said yes to the same 2-ticket limit on the ready-made set, Locks included."""
    from collections import Counter
    from engine import parlays as P
    cs = P.cards(_par_legs(12))["mix"]["cards"]
    assert [c["size"] for c in cs] == [3, 4, 5, 6]
    use = Counter(l["team"] for c in cs for l in c["legs"])
    assert max(use.values()) == use["T0"] == use["T1"] == 2
    assert [c["size"] for c in P.cards(_par_legs(4))["mix"]["cards"]] == [3, 4] and P.cards(_par_legs(2))["mix"]["cards"] == []


def test_points_leg_uses_the_other_teams_no_side():
    """Rick 2026-12-29: "whatever helps the odds". KC +7.5 = No on "LAC wins by over 7.5", at what No really costs."""
    from engine import points as PT
    mk = lambda t, strike, bid, ask: {"ticker": f"KXNFLSPREAD-27JAN02KCLAC-{t}", "floor_strike": strike, "status": "active",
                                      "yes_bid_dollars": str(bid), "yes_ask_dollars": str(ask)}
    side = lambda t, fair, price: {"team": t, "ticker": f"KXNFLGAME-27JAN02KCLAC-{t}", "fair": fair, "price": price}
    game = lambda **k: {"state": "pre", "teams": {"away": side("KC", 62, 63), "home": side("LAC", 38, 39)}, **k}
    curve = [[50, 78], [60, 82], [70, 90]]
    ms = [mk("LAC8", 7.5, .17, .18), mk("LAC4", 3.5, .30, .31), mk("KC8", 7.5, .40, .41)]
    g = game()
    PT.for_games([g], ms, curve)
    assert g["teams"]["away"]["plus"] == {"pts": 7.5, "price": 83.0, "est": 83.6} and "plus" not in g["teams"]["home"]   # favorites only
    for bad in ([mk("LAC8", 7.5, .17, .30)], [mk("LAC8", 7.5, 0, .02)], [mk("LAC8", 7.5, .50, .51)], [{"ticker": None}], None):
        PT.for_games([g], bad, curve)                          # wide, empty or stale market, or none at all: the choice goes away
        assert "plus" not in g["teams"]["away"], bad
    live = game(state="in")
    PT.for_games([live], ms, curve)
    assert "plus" not in live["teams"]["away"] and PT.chance(62, None) is None


def test_parlays_saved_until_first_kickoff_then_graded(tmp_path, monkeypatch):
    from engine import parlays as P
    monkeypatch.setattr(P, "LOG", str(tmp_path / "p.json"))
    legs = _par_legs(6)
    games = [{"id": str(i), "state": "pre"} for i in range(6)]
    b = {"season": 2026, "week": 17, "games": games}
    assert P.track(b, P.cards(legs), None, None)["weeks"] == []            # nothing started: not in the record yet
    games[0]["state"] = "in"
    later = [l for l in legs if l["gameId"] != "0"]
    w = P.track(b, P.cards(later), None, None)["weeks"][0]
    from engine import topcombos as TC
    monkeypatch.setattr(TC, "LOG", str(tmp_path / "c.json"))
    TC.save_json(TC.LOG, {"rows": {"2026-w17|cheap|1": {"kind": "cheap", "hit": 9, "legs": [{"gameId": "0", "team": "T0"}]},
                                   "2026-w17|cheap|2": {"kind": "cheap", "hit": 8, "legs": [{"gameId": "1", "team": "T1"}]},
                                   "2026-w1|cheap|1": {"kind": "cheap", "hit": 8, "legs": [{"gameId": "0", "team": "T0"}]}}})
    on = P.playing(b)                                                      # only this week's combos with a game under way
    assert all(any(l["gameId"] == "0" for l in c["legs"]) for c in on) and [c["hit"] for c in on if c["kind"] == "cheap"] == [9]
    assert any(c["kind"] == "top" and [l["team"] for l in c["legs"]] == ["T0", "T1", "T2"] for c in on)
    assert w["top"]["3"]["teams"] == ["T0", "T1", "T2"]                    # frozen at the first kickoff, not swapped after it
    for i, g in enumerate(games):
        g.update(state="post", result={"winner": f"O{i}" if i == 3 else f"T{i}"})
    r = P.track(b, P.cards([]), None, None)["record"]["top"]
    assert r["3"] == [1, 1] and r["4"] == [0, 1] and r["any"] == [1, 1]
    assert P.track({**b, "week": 18, "games": []}, P.cards([]), None, None)["record"]["top"] == r      # kept after the week turns


def test_cheap_and_value_combos_skip_teams_the_edge_is_against():
    from engine import topcombos as T
    legs = [{"agree": True, "edge": 60}, {"agree": False, "edge": 40}]
    assert T.agreed(legs) == legs[:1]
    none = [{"agree": False, "edge": None}] * 2
    assert T.agreed(none) == none                                          # Edge down: keep working from Predictions


def test_parlay_rules_are_compared_behind_the_scenes(tmp_path, monkeypatch):
    """Rick 2026-12-28: also count the parlays that hit but were never suggested."""
    from engine import parlays as P
    monkeypatch.setattr(P, "LOG", str(tmp_path / "p.json"))
    wk = [{**l, "won": l["team"] != "T5"} for l in P.pool(_par_legs(6), P.avg)]
    c = P.compare([wk])
    assert c["every"]["3"]["all favorites"] == [10, 20]                    # C(5,3) of C(6,3)
    assert c["rules"]["top"]["3"] == [1, 1] and c["rules"]["top"]["6"] == [0, 1] and c["back"]["top"] > 0
    games = [{"id": str(i), "state": "pre", "home": f"T{i}"} for i in range(6)]
    b = {"season": 2026, "week": 17, "games": games}
    P.track(b, P.cards(_par_legs(6)), None, None, _par_legs(6))
    for i, g in enumerate(games):
        g.update(state="post", result={"winner": f"T{i}"})
    P.track(b, P.cards([]), None, None, [])
    saved = P.load_json(P.LOG, {})["weeks"]["2026-17"]["legs"]
    assert len(saved) == 6 and all(l["won"] and l["price"] and l["home"] for l in saved.values())
    p = P.build({"season": 2026, "week": 18, "games": [], "nextWeek": []})
    assert p["weeks"][0]["week"] == 17 and "every" not in str(p) and [t["label"] for t in p["tested"]][0] == "2026"


def test_injuries_that_fall_off_the_league_list_are_kept(monkeypatch, tmp_path):
    """2026-12-29: 25 routine updates pushed BAL's Rashod Bateman (out) off ESPN's list, so the app counted him as playing."""
    from datetime import datetime, timezone
    from engine import config as C, fetch as F, startcheck as SC
    now = datetime(2026, 12, 29, 15, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(C, "CACHE", str(tmp_path))
    top = [{"id": str(i), "date": "2026-12-28T12:00Z", "status": "Active", "athlete": {"displayName": f"P{i}", "links": [{"href": f"https://x/player/_/id/{i}/p"}]}} for i in range(25)]
    old = {"100": ("7", "Out", "2026-12-27T12:00Z"), "101": ("50", "Out", "2026-12-22T12:00Z"), "102": ("50", "Questionable", "2026-12-21T18:00Z"),
           "103": ("51", "Out", "2026-12-01T12:00Z")}        # player 7 has a newer update on top; 102 is older news on player 50
    calls = []

    def get(u, **k):
        calls.append(u)
        if "/teams/33/" in u:
            return {"items": [{"$ref": f"http://e/athletes/1/injuries/{i}?lang=en"} for i in [r["id"] for r in top] + list(old)]}
        i = u.split("?")[0].rsplit("/", 1)[-1]
        if "/injuries/" in u:
            p, st, d = old[i]
            return {"id": i, "status": st, "date": d, "athlete": {"$ref": f"http://e/athletes/{p}?lang=en"}}
        return {"displayName": f"Man {i}", "position": {"abbreviation": "WR"}}
    monkeypatch.setattr(F, "_get", get)
    more = F.older_injuries("33", top, now)
    assert [(r["athlete"]["displayName"], r["status"]) for r in more if r["athlete"]["displayName"]] == [("Man 50", "Out")]
    assert "BAL" in SC.feed_issues({"BAL": top}, {"ok": True}, now, ["BAL"])                     # could not be filled in: warned
    assert SC.feed_issues({"BAL": top + more}, {"ok": True}, now, ["BAL"]) == {}
    n = len(calls)
    assert F.older_injuries("33", top, now) == more and len(calls) == n                          # nothing new fell off: not read again
    assert F.older_injuries("33", top[:9], now) == []


# ---------- track record page and weekly report card (Rick 2026-12-29) ----------
def _saved_week(n=3, week=16):
    """n games, home team picked by both; the last one lost."""
    ko, snaps, graded, edge = "2026-12-27T18:00Z", {}, {}, {}
    for i in range(n):
        won, h, a = i < n - 1, f"H{i}", f"A{i}"
        graded[f"2026-w{week}|{i}"] = {"season": 2026, "week": week, "kickoff": ko, "away": a, "home": h, "pick": h, "pickFair": 80.0 - 10 * i, "right": won,
                                       "tie": False, "winner": h if won else a, "calls": {}, "final": f"{a} {10 if won else 30} \u2014 {h} 20"}
        snaps[f"2026-w{week}|{i}"] = {"at": "2026-12-27T17:55:00Z"}
        edge[str(i)] = {"season": 2026, "week": week, "kickoff": ko, "at": "2026-12-27T17:55:00Z", "away": a, "home": h, "grade": "B",
                        "score": {h: 65, a: 35}, "result": {"home": 20.0, "away": 10.0 if won else 30.0, "pick": "W" if won else "L"}}
    return {"graded": graded}, snaps, edge


def test_track_record_locks_and_the_odds():
    from engine import record as RD
    L, snaps, edge = _saved_week()
    snaps["2026-w16|0"]["backfilled"] = True      # rebuilt afterwards: never a saved Lock
    edge["9"] = {**edge["0"], "rebuilt": True}
    odds = {"season": 2026, "16|H1|A1": 40.0, "16|H2|A2": 70.0}
    d = RD.build(L, snaps, edge, odds)
    assert [(r["pick"], r["grade"], r["r"]) for r in d["locks"]["rows"]] == [("H2", "B + B", "L"), ("H1", "B + B", "W")]
    assert d["locks"]["vs"] == {"w": 1, "l": 1, "exp": 1.1, "fav": [0, 2], "diff": [1, 0], "missing": 0}
    assert d["edge"]["vs"]["missing"] == 1 and d["edge"]["rows"][-1]["odds"] is None      # no odds saved: left out, never made up
    assert RD.build(L, snaps, edge, {**odds, "season": 2025})["locks"]["vs"]["missing"] == 2
    edge["1"]["grade"] = "C"
    assert [r["pick"] for r in RD.build(L, snaps, edge, odds)["locks"]["rows"]] == ["H2"]


def test_saved_locks_match_the_app(monkeypatch):
    """The page's Locks are the app's own Locks, minus the weeks rebuilt later. Read from the real files: other tests change the copies."""
    from engine import edgetrack as ET, lab as LB, record as RD
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    load = lambda *f: LB.load_json(os.path.join(root, *f), {}) or {}
    monkeypatch.setattr(ET, "FILE", os.path.join(root, "state", "edge_log.json")); monkeypatch.setattr(ET, "SEED", os.path.join(root, "state", "edge_seed.json"))
    L, season = load("state", "learning.json"), load("docs", "data", "board.json")["season"]
    d = RD.build(L, load("state", "snapshots.json"), load("state", "edge_log.json").get("games") or {})
    app = LB.locks(season, L, load("state", "backtest.json"))
    want = {(k[0], f"{k[2]} @ {k[1]}", x["pick"], x["r"]) for k, x in app.items() if x["gr"] != "cb" and not x["rb"]}
    assert {(r["week"], r["game"], r["pick"], r["r"]) for r in d["locks"]["rows"] if r["season"] == season and r["r"] != "T"} == want


def test_weekly_report_card(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from PIL import Image
    from engine import record as RD, reportcard as RC
    monkeypatch.setattr(RC, "DIR", str(tmp_path / "cards")); monkeypatch.setattr(RC, "FILE", str(tmp_path / "cards.json"))
    d = RD.build(*_saved_week(16), {"season": 2026, **{f"16|H{i}|A{i}": 60.0 for i in range(16)}})
    t = lambda won: {"teams": ["X"] * len(won), "won": won}
    b = {"season": 2026, "week": 16, "games": [{"state": "post"}, {"state": "in"}],
         "parlays": {"weeks": [{"week": 16, "top": {"3": t([True] * 3), "4": t([True, False, None, True])}, "mix": {"3": t([True, None, True])}}]}}
    now = datetime(2026, 12, 29, 7, 30, tzinfo=timezone.utc)      # Tuesday 1:30 AM Central
    assert RC.run(d, b, now) == 0                                  # a game is still on
    b["games"][1]["state"] = "post"
    assert RC.run(d, b, now) == 1 and RC.run(d, b, now) == 0       # drawn once
    assert Image.open(tmp_path / "cards" / "2026-w16.png").size == (1080, 1350)
    f = RC.facts(d, b, 2026, 16)
    assert f["parlays"] == [["Strongest teams", [[3, True], [4, False]]]]      # the other set still has a game to play
    assert f["edge"] == [15, 1, 0] and f["fav"] == [15, 1] and f["rows"][0]["s"][0][0] == f["rows"][0]["team"]
    b["parlays"]["weeks"][0]["rb"] = True
    assert RC.facts(d, b, 2026, 16)["parlays"] is None             # replayed parlays are never shown
    assert RC.facts(d, b, 2026, 12) is None and RC.run(d, {**b, "week": 17}, now) == 1      # its facts changed: drawn again
    b, sent, rs = {**b, "week": 17}, [], {}
    push = lambda at: RC.push(b, rs, at, lambda *a, **k: sent.append((a, k)))
    assert not push(now) and not push(now - timedelta(days=1))
    assert push(now + timedelta(hours=8)) and not push(now + timedelta(hours=9)) and len(sent) == 1
    assert sent[0][1]["picture"].startswith("https://") and "2026-w16.png" in sent[0][1]["picture"]
    assert not RC.push({**b, "week": 19}, {}, now + timedelta(hours=8), print)      # never an old card


def test_the_edge_tab_keeps_only_the_week_and_season_count():
    """Rick 2026-12-29: "leave the weekly and season count but move the rest" to the track record page."""
    docs = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")
    app, page = (open(os.path.join(docs, f), encoding="utf-8").read() for f in ("app.js", "record.js"))
    assert "weekCard() + lockCards()" in app and not any(x in app for x in ("oddsRace", "gradeTable", "edgeTested", "weekBreak"))
    assert all(x in page for x in ("oddsRace", "edgeBacktest", "labInfo", "cbTrack", "predTrack", "learned"))


# ---------- bets from a screenshot, one-tap bets, self-grading (Rick 2026-12-29) ----------
def _shot(cases):
    import json
    import subprocess
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    games = [["1", "KC", "LAC"], ["2", "BUF", "MIA"], ["3", "NO", "ATL"], ["4", "NYG", "DAL"], ["5", "MIN", "NYJ"], ["6", "DEN", "NE"], ["9", "KC", "LV"]]
    code = f"const S=require({json.dumps(os.path.join(root, 'docs', 'shot.js'))});const G={json.dumps(games)}.map(([id,away,home])=>({{id,away,home}}));" \
           f"console.log(JSON.stringify({json.dumps(cases)}.map(t=>S.parse(t,G))))"
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


def test_screenshot_reader_takes_only_what_it_can_read():
    team = lambda r: [(x["gid"], x["team"], x.get("pts")) for x in r["legs"]]
    r = _shot([
        "Kansas City at Los Angeles C\nYes · Kansas City\nContracts 10\nAverage cost $0.73\nTotal cost $7.30\nMarket value $7.80\nCurrent price 78¢",
        "Buffalo Bills\nBuffalo vs Miami\n5 contracts at 84¢\nPayout if Buffalo wins $5.00",
        "Pro Football 3-leg Combo\nKansas City at Los Angeles C, Buffalo at\nMiami, New Orleans at Atlanta\nKansas City\nBuffalo\nAtlanta\nAvg price 8.4¢\nTotal cost $5.04",
        "MIN 9-3 7 - 3 NE 7-5\nMIN 78¢ NE 24¢",                                  # a game page: nothing was bought
        "Kansas City at Los Angeles C\nNo · Kansas City\n4 contracts\nAverage price 30¢",
        "Dallas Cowboys\nNew York at Dallas\nQuantity 3\nAverage price $0.61\nTotal cost $4.90",
        "Buffalo wins by over 3.5 points\nBuffalo at Miami\nContracts 2\nPrice 55¢",
        "Kansas City at Los Angeles C\nOver 45.5 points scored\nContracts 2\nPrice 51¢",
        "3-leg combo\nBuffalo\nBuffalo at Miami\nAtlanta\nNew Orleans at Atlanta\n2 contracts\nAverage price 40¢",
        "Q3 2:18 - NE 27\nTackled by MIN at NE\n27.\nad 4c Q", "Order NO longer open\nHello", "",
    ])
    assert team(r[0]) == [("1", "KC", None)] and (r[0]["price"], r[0]["qty"]) == (73, 10) and not r[0]["notes"]
    assert team(r[1]) == [("2", "BUF", None)] and (r[1]["price"], r[1]["qty"]) == (84, 5)
    assert team(r[2]) == [("1", "KC", None), ("2", "BUF", None), ("3", "ATL", None)] and (r[2]["price"], r[2]["qty"], r[2]["calc"]) == (8.4, 60, "contracts")
    assert r[3]["price"] is None and r[3]["qty"] is None and all(x["team"] is None for x in r[3]["legs"])
    assert team(r[4]) == [("1", None, None)] and r[4]["notes"]["no"]                 # a No contract: he picks the side himself
    assert team(r[5]) == [("4", "DAL", None)] and r[5]["notes"]["sum"] == 4.9        # the numbers don't add up: says so
    assert team(r[6]) == [("2", "BUF", -3.5)] and not r[6]["other"]
    assert r[7]["other"]
    assert team(r[8]) == [("2", "BUF", None), ("3", "ATL", None)]
    assert all(all(y["team"] is None for y in x["legs"]) and x["price"] is None and x["qty"] is None for x in r[9:])


def test_screenshot_reader_takes_every_bet_on_the_positions_screen():
    """Rick's own Positions screen (2026-12-31) has several bets on it: each one comes out on its own, and nothing from History."""
    tail = "\nHistory\n6-leg combo limit buy -$21.25 >\nYes - Dec 29, 2026 - Filled 250 @8.5¢\nKC\n9 Yes @ 5¢ - Combo"
    r = _shot(["$52.10\n-$1.20 Open P&L\n3 positions\nKC, BUF, ATL\n20 Yes @ 45.5¢ - Combo\nNO, DEN,\nMIN\n1,250 Yes @ 8.5¢ - Combo\nKC -$2.15\n40 Yes @ 28.35¢ - 2027 Pro Football Cha..." + tail,
               "KC, XQ, BUF\n10 Yes @ 20¢ - Combo\nDEN, MIN, AT...\n10 Yes @ 20¢ - Combo\nKC\n5 No @ 30¢ - Kansas City at Los Angeles C\nKC\n5 Yes @ 61¢ - Las Vegas at Kansas City",
               "9:24\nMIN NE\nTackled by MIN at NE\nContracts\n84 a"])
    got = lambda x: [([y["team"] for y in b["legs"]], b["price"], b["qty"], b.get("text")) for b in x["bets"]]
    assert got(r[0]) == [(["KC", "BUF", "ATL"], 45.5, 20, None), (["NO", "DEN", "MIN"], 8.5, 1250, None), ([], 28.35, 40, "KC · 2027 Pro Football Cha...")]
    a = r[1]["bets"]
    assert [x["team"] for x in a[0]["legs"]] == ["KC", None, "BUF"]                 # a team it can't read stays as a blank to fill in
    assert a[1]["cut"] and [x["team"] for x in a[1]["legs"]] == ["DEN", "MIN"]
    assert a[2]["no"] and a[2]["legs"] == [{"gid": "1", "team": None}]
    assert r[2]["qty"] is None and r[2]["notes"]["none"]                            # the "Contracts" heading of a game page is not a bet


def test_build_a_parlay_looks_at_his_open_bets():
    """Rick 2026-12-31: a new combo finds "something different without all betting on the same teams"."""
    import json
    import subprocess
    js = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "app.js"), encoding="utf-8").read()
    cut = lambda a, b: js[js.index(a):js.index(b, js.index(a)) + len(b)]
    code = "let st=[];const bets=()=>st;" + cut("const betKey =", "\n") + cut("function heldTeams(", "\n}\n") + cut("const heldN =", "\n") + cut("const pbLegs =", "\n") + cut("function spreadTickets(", "\n}\n") + """
      const L=[..."ABCDEFGH"].map((t,i)=>({gameId:"g"+i,team:t,est:85-3*i,edge:85-3*i,agree:true,lock:i<2,rank:85-3*i})),parLegs=()=>L;
      const go=(sizes,mine=true)=>{const P={week:"thisWeek",mine};return spreadTickets(pbLegs(P),sizes,mine?heldTeams():{}).map(t=>t.map(l=>l.team).sort().join(""))};
      const none=[go([3]),go([3,4,5])],l=(t,i)=>({team:t,gameId:"g"+i});
      st=[{result:"open",legs:[l("A",0),l("B",1)]},{result:"open",...l("x",2)},{result:"win",...l("D",3)},{result:"open",legs:[l("A",0),l("E",4)]},{result:"open",team:"A to win it all"}];
      console.log(JSON.stringify([none,go([3]),go([5]),go([7]),go([3],false),go([3,3,4])]));"""
    none, three, five, seven, any_team, many = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert none[0] == ["ABC"] and len(none[1]) == 3
    assert three == ["DFG"]                     # D was last week's finished bet; A, B, E are his, and C is the other side of his bet on x
    assert five == ["BDFGH"]             # new teams run out: a team he has once comes back before A, which he has twice
    assert seven == ["ABDEFGH"]                   # C never comes in against his own bet
    assert any_team == ["ABC"]
    assert len(many) == 3 and max("".join(many).count(t) for t in "ABDEFGH") == 2 and many[0] == "DFG"      # still no team in more than 2 tickets


def test_saved_bets_grade_themselves_and_alert_once(tmp_path, monkeypatch):
    import json
    from datetime import datetime, timezone
    from engine import mybets as MB, myalerts as MA
    leg = lambda t, g, **k: {"team": t, "gameId": g, **k}
    bets = {"a": {"team": "KC", "gameId": "1", "price": 73, "qty": 10, "result": "open"},
            "b": {"kind": "combo", "team": "KC+BUF", "legs": [leg("KC", "1"), leg("BUF", "2")], "price": 40, "qty": 5, "result": "open"},
            "c": {"kind": "combo", "team": "LAC+BUF", "legs": [leg("LAC", "1"), leg("BUF", "2")], "price": 10, "qty": 5, "result": "open"},
            "d": {"team": "LAC +7.5", "gameId": "1", "legs": [leg("LAC", "1", pts=7.5)], "price": 50, "qty": 2, "result": "win", "auto": True},      # the phone graded it first
            "e": {"team": "KC", "gameId": "1", "price": 60, "qty": 1, "result": "loss"},      # set by hand
            "f": {"team": "PHI", "gameId": "0", "price": 60, "qty": 1, "result": "open"},     # last week's game
            "g": {"team": "Over 45.5", "price": 50, "qty": 1, "result": "open"}}
    p = tmp_path / "AB12CD34.json"; p.write_text(json.dumps({"bets": bets}))
    monkeypatch.setattr(MA, "owner_store", lambda: (str(p), json.loads(p.read_text())))
    game = lambda i, a, h, x, y, st="post": {"id": i, "away": a, "home": h, "state": st, "score": {"away": x, "home": y}, "kickoff": "2027-01-03T18:00Z"}
    board = {"games": [game("1", "KC", "LAC", 24, 17), game("2", "BUF", "MIA", 3, 0, "in")]}
    L = {"graded": {"2026-w16|0": {"final": "HOU 17 — PHI 13", "kickoff": "2026-12-27T18:00Z"}}}
    sent, rs, now = [], {}, datetime(2027, 1, 3, 21, 30, tzinfo=timezone.utc)
    snd = lambda t, b, **k: sent.append((t, b)) or True
    assert MB.run(board, L, rs, now, snd) == 3 and MB.run(board, L, rs, now, snd) == 0
    got = {k: v["result"] for k, v in json.loads(p.read_text())["bets"].items()}
    assert got == {"a": "win", "b": "open", "c": "loss", "d": "win", "e": "loss", "f": "loss", "g": "open"}
    assert sent[0][0] == "3 bets finished: +$3.20" and "Won KC +$2.70 · KC 24, LAC 17" in sent[0][1] and "PHI" not in sent[0][1]
    board["games"][1] = game("2", "BUF", "MIA", 30, 10)
    assert MB.run(board, L, rs, now, snd) == 1 and sent[1][0] == "Won: KC+BUF +$3.00"


def test_the_phone_grades_bets_the_same_way():
    import json
    import subprocess
    js = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "app.js"), encoding="utf-8").read()
    cut = lambda a, b: js[js.index(a):js.index(b, js.index(a)) + len(b)]
    code = "let st;const bets=()=>st,saveBets=b=>{st=b},S={L:{graded:[{key:'2026-w16|0',final:'HOU 17 — PHI 13'}]}},gameBy=()=>({1:{away:'KC',home:'LAC',state:'post',score:{away:24,home:17}},2:{away:'BUF',home:'MIA',state:'in',score:{away:3,home:0}}});" \
        + cut("function finals() {", "\n}\n") + cut("function settleBets() {", "\n}\n") + cut("function legResult(", "\n}\n") + """
      const l=(team,gameId,pts)=>({team,gameId,pts}),b=x=>({result:"open",...x});
      st=[b(l("KC","1")),b({legs:[l("KC","1"),l("BUF","2")]}),b({legs:[l("LAC","1"),l("BUF","2")]}),b({gameId:"1",legs:[l("LAC","1",7.5)]}),b({gameId:"1",legs:[l("KC","1",-7.5)]}),b(l("PHI","0")),b({team:"Over 45.5"})];
      settleBets();console.log(JSON.stringify(st.map(x=>x.result)));"""
    assert json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout) == ["win", "open", "loss", "win", "loss", "loss", "open"]


def test_screenshots_never_leave_the_device():
    import re
    docs = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")
    js = open(os.path.join(docs, "shot.js"), encoding="utf-8").read()
    assert not re.search(r"https?://|fetch\(|XMLHttp|sendBeacon", js)
    for f in re.findall(r'"([\w.-]+\.(?:js|gz))"', js):
        assert os.path.exists(os.path.join(docs, "ocr", "v7", f)), f
    assert os.path.exists(os.path.join(docs, "ocr", "v7", "eng.traineddata.gz"))


def test_my_bets_say_how_each_ticket_is_doing():
    """Rick 2027-01-01: "tell me if a ticket lost, still has a chance, going to win, going to lose", with every game's status."""
    import json
    import subprocess
    js = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "app.js"), encoding="utf-8").read()
    cut = lambda a, b: js[js.index(a):js.index(b, js.index(a)) + len(b)]
    code = "const S={};" + cut("function legResult(", "\n}\n") + cut("function legNow(", "\n}\n") + cut("const betLegs =", "\n") + cut("function betNow(", "\n}\n") + """
      const g=(state,a,h,fair,live)=>({state,away:"A",home:"H",score:{away:a,home:h},teams:{away:{team:"A",fair,liveFair:live},home:{team:"H",fair:100-fair,liveFair:live==null?null:100-live}}});
      const G={won:g("post",24,10,60),lost:g("post",10,24,60),tie:g("post",20,20,60),up:g("in",21,14,50,80),down:g("in",3,24,50,5),even:g("in",7,7,50,50),pre:g("pre",0,0,70),blank:g("in",7,3,50,null)};
      const was=[],one=(ids,pts,team="A",result="open")=>{const n=betNow({result,legs:ids.split(" ").map(i=>({gameId:i,team,pts}))},G);if(n.p!=null)was.push(Math.round(n.was));return [n.t,n.p==null?null:Math.round(n.p),n.legs.map(x=>x.k).join(" ")]};
      const out=[one("pre pre"),one("won up"),one("won up pre"),one("won down"),one("down",0,"H"),one("blank pre"),one("gone pre"),one("lost won",0,"A","loss"),one("won",0,"A","win"),one("tie"),one("down",25),one("up",-9),one("won even pre pre pre")];
      S.stale=20;out.push(one("won up"),one("won won"),one("won lost pre"));console.log(JSON.stringify([out,was]));"""
    out, was = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert was == [49, 30, 21, 30, 50, 10]                            # the chance before kickoff stays put
    assert out == [
        ["Not started", 49, "pre pre"], ["Likely to win", 80, "win up"], ["Still has a chance", 56, "win up pre"],
        ["Likely to lose", 5, "win down"], ["Likely to win", 95, "up"],
        ["Still has a chance", None, "up pre"],                      # no live number: no % and no guess
        ["Not started", None, "none pre"], ["Lost", None, "loss win"], ["Won", None, "win"], ["Tie", None, "tie"],
        ["Still has a chance", None, "up"],                          # down 21 but +25 points: still covering
        ["Still has a chance", None, "down"], ["Long shot", 17, "win even pre pre pre"],
        ["Still has a chance", None, "win up"],                      # old data: the live % is left out
        ["Won", None, "win win"], ["Lost", None, "win loss pre"],    # a suggested combo settles itself
    ]


def test_combos_open_on_the_best_one():
    """Rick 2027-01-02: "why wouldn't we show the best payout with the best option?" The first combo on the page is the likeliest to
    win of them all, then the cheaper one, and never one that pays almost nothing. Parlays have no +7.5 choice any more."""
    import json
    import subprocess
    js = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "app.js"), encoding="utf-8").read()
    cut = lambda a, b: js[js.index(a):js.index(b, js.index(a)) + len(b)]
    code = "const S={B:{}};" + cut("const comboRank =", "\n") + cut("const BEST_MAX =", "\n") + cut("const teamKey =", "\n") + cut("function bestCombos(", "\n}\n") + """
      const c=(t,hit,cost)=>({hit,cost,legs:[...t].map(x=>({gameId:x,team:x}))}),go=(x,p)=>{S.B.parlays={thisWeek:p};return bestCombos("thisWeek",x).map(c=>c.legs.map(l=>l.team).join(""))};
      const val=[c("EF",45,42),c("AB",71,65),c("AC",71,63)],cheap=[c("ABCDEFG",11,9.9)];
      console.log(JSON.stringify([go({value:val,cheap}),go({value:val},{top:{cards:[c("XYZ",75,74)]},mix:{cards:[c("CA",71,63)]}}),
        go({value:val},{top:{cards:[c("XY",84,85)]}}),go({value:[c("XY",84,85)]}),go({cheap}),go({})]));"""
    plain, parlay, tiny, only, late, none = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert plain == ["AC", "AB", "EF"]
    assert parlay == ["XYZ", "AC", "AB", "EF"]
    assert tiny == plain and only == ["XY"] and late == ["ABCDEFG"] and none == []
    top = cut("function topCombosView(", "\n}\n")
    assert top.index("best combos") < top.index("playingNow()") < top.index("ready-made parlays") < top.index("3 under")
    assert "pbPts" not in js and "Type of bet" not in js
