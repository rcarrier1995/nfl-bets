"""Version B pricing model — the one unified algorithm. Prices and fair values in cents."""
import math

from . import config as C


def phi(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def fee_cents(price):
    """Round-trip-safe fee estimate Rick pays on Robinhood, per contract, in cents.
    Commission k*P*(1-P) (k=10%, 5% with Gold) capped at 1c and rounded up per trade, plus an
    exchange fee up to 1c. Both round up to 1c for any price strictly between 0 and 100, so the
    app uses 2c unless the computed value is lower (it never is at a 1c tick)."""
    if price is None:
        return 2.0
    p = max(0.0, min(1.0, price / 100.0))
    if p <= 0 or p >= 1:
        return 0.0
    commission = min(1.0, math.ceil(100 * 0.10 * p * (1 - p) * 100) / 100)  # cents, cap 1c
    exchange = min(1.0, math.ceil(100 * 0.07 * p * (1 - p) * 100) / 100)    # cents, cap 1c
    # each rounds up to a whole cent per trade
    return float(math.ceil(commission) + math.ceil(exchange))


def epa_adjustment(team, opp, is_home, neutral, spread_margin, teams):
    """EPA-implied margin vs the sportsbook margin; take half the gap, cap +/-3 pts.
    Returns (adj_pts, detail) or (0, None) when EPA data is missing (never invented)."""
    a, b = teams.get(team), teams.get(opp)
    if not a or not b or a.get("defEpaPerPlay") is None or b.get("defEpaPerPlay") is None:
        return 0.0, None
    plays = ((a.get("playsPerGame") or 62) + (b.get("playsPerGame") or 62)) / 2
    net = 0.5 * ((a["offEpaPerPlay"] + b["defEpaPerPlay"]) - (b["offEpaPerPlay"] + a["defEpaPerPlay"]))
    hfa = 0.0 if neutral else (C.HOME_FIELD if is_home else -C.HOME_FIELD)
    epa_margin = net * plays + hfa
    raw = C.EPA_ADJ_WEIGHT * (epa_margin - spread_margin)
    adj = max(-C.EPA_ADJ_CAP, min(C.EPA_ADJ_CAP, raw))
    return round(adj, 2), {"epaMargin": round(epa_margin, 1), "raw": round(raw, 2), "capped": abs(raw) > C.EPA_ADJ_CAP}


def weather_pts(team, opp, wx, teams, indoor):
    """+1.0 to +1.5 pts to the run-heavy team if open-air wind >=15 mph or temp <=35F."""
    if indoor or not wx:
        return 0.0, None
    wind, temp, gust = wx.get("windMax"), wx.get("tempMin"), wx.get("gustMax")
    windy = wind is not None and wind >= C.WEATHER_WIND
    cold = temp is not None and temp <= C.WEATHER_TEMP
    if not (windy or cold):
        return 0.0, None
    a, b = teams.get(team, {}), teams.get(opp, {})
    ra, rb = a.get("runShare"), b.get("runShare")
    if ra is None or rb is None or ra <= rb:
        return 0.0, None
    pts = 1.5 if (windy and cold) or (wind or 0) >= 20 or (gust or 0) >= 30 else 1.0
    why = f"Wind {wind:.0f} mph" if windy else f"{temp:.0f}°F"
    return pts, why


def injury_pts(team_inj, baseline_inj=None, line_move=None):
    """Pregame: >=2 WR/CB Out -3 (C.WRCB_OUT_PTS). Current injuries only, starters only.
    QB Out is never added pregame (the price already has it; 2026-11-30 study). WR/CB points
    (2+ starters out, +3 to the opponent) are applied ONLY when the news is fresh: the player wasn't out at the Thursday baseline AND the line hasn't moved
    >= 2 pts since. Otherwise it's shown as 'priced in' (no double counting)."""
    pts, notes = 0.0, []
    base = {(i.get("team"), i.get("player")) for i in (baseline_inj or []) if i.get("status") == "Out"}
    moved = line_move is not None and abs(line_move) >= C.LINE_MOVE_PRICED

    def fresh(i):
        return baseline_inj is not None and (i.get("team"), i.get("player")) not in base and not moved
    qb = [i for i in team_inj if i["pos"] == "QB" and i["status"] == "Out" and i.get("starter")]
    if qb:
        # Pregame QB-out is always priced in (Rick OK'd 2026-11-30): 365 games 2009-26, the closing
        # price already had it, even when the line barely moved (+3.5 lost ~6c/bet). In-game QB injuries
        # (injuries.py / live.py) still use C.QB_OUT_PTS.
        notes.append(f"QB {qb[0]['short']} out (priced in)")
    wrcb = [i for i in team_inj if i["pos"] in ("WR", "CB") and i["status"] == "Out" and i.get("starter")]
    if len(wrcb) >= 2:
        if any(fresh(i) for i in wrcb):
            pts += C.WRCB_OUT_PTS
            notes.append(f"{len(wrcb)} WR/CB out")
        else:
            notes.append(f"{len(wrcb)} WR/CB out (priced in)")
    return pts, notes


_NGS = {}


def ngs_pts(season, week, home, away, injuries=(), starters=None):
    """Home points from the starting QBs' Next Gen Stats (time to throw, aggressiveness). Starters: the QB
    who really starts (starters = {team: {qb, id}}, engine/qbstart.py). Without one: nflverse games.csv, where a QB listed
    Out/Doubtful counts as league average. Returns (pts, why) or (0, None) when unknown."""
    import os
    from .fetch import load_json, soft_fail
    from . import edge as E
    try:   # the loop runs for an hour: reload when edge_state.json is rebuilt
        mt = os.path.getmtime(E.FILE)
    except OSError:
        mt = None
    key = (season, week, mt)
    if key not in _NGS:
        qb = {}
        try:
            import pandas as pd
            G = pd.read_csv(os.path.join(C.CACHE, "nflverse", "games.csv"), low_memory=False,
                            usecols=["season", "week", "home_team", "away_team", "home_qb_id", "away_qb_id", "home_qb_name", "away_qb_name"])
            for r in G[(G.season == season) & (G.week == week)].itertuples():
                qb[C.espn_abbr(r.home_team)] = (r.home_qb_id, r.home_qb_name)
                qb[C.espn_abbr(r.away_team)] = (r.away_qb_id, r.away_qb_name)
        except Exception as e:
            soft_fail("schedule starters", e)
        _NGS.clear()
        _NGS[key] = (qb, (load_json(E.FILE, {}) or {}).get("ngs") or {})
    qb, ng = _NGS[key]
    known = starters or {}
    if "_mu" not in ng or any(t not in qb and t not in known for t in (home, away)):
        return 0.0, None
    out = {i.get("team") for i in injuries or () if (i.get("pos") or "").upper() == "QB" and i.get("starter")
           and i.get("status") in ("Out", "Doubtful")}

    def v(t):
        if t in known:
            return ng.get(known[t].get("id"), ng["_mu"])
        q = qb[t][0]
        return ng["_mu"] if t in out or not isinstance(q, str) else ng.get(q, ng["_mu"])
    h, a = v(home), v(away)
    pts = C.NGS_PTS_TTT * (h[0] - a[0]) + C.NGS_PTS_AGGR * (h[1] - a[1])
    pts = round(max(-C.NGS_PTS_CAP, min(C.NGS_PTS_CAP, pts)), 2)
    return pts, "QB time to throw + tight-window throws (NFL Next Gen Stats)"


def fair_pair(pts_a, extra_shrink=1.0):
    """pts_a = team A's adjusted margin (pts). Returns fair cents for A and B (sum 100)."""
    s = C.SHRINK * extra_shrink
    p = phi(pts_a * s / C.SIGMA)
    if p > 0.65 or p < 0.35:
        s = C.SHRINK_FAV * extra_shrink
        p = phi(pts_a * s / C.SIGMA)
    fa = round(100 * p, 1)
    return fa, round(100 - fa, 1), s


def classify(fair, price, fee=None):
    """Value now (>=15c after fees) / Wait for a dip (8-15c) / Pass."""
    if fair is None or price is None:
        return {"call": "Pass", "edge": None, "buyAt": None, "fee": fee_cents(price)}
    fee = fee_cents(price) if fee is None else fee
    edge = round(fair - price - fee, 1)
    if edge >= C.VALUE_EDGE:
        return {"call": "Value", "edge": edge, "buyAt": int(math.floor(price)), "fee": fee}
    if edge >= C.WAIT_EDGE:
        return {"call": "Wait", "edge": edge, "buyAt": int(math.floor(fair - C.VALUE_EDGE - fee)), "fee": fee}
    return {"call": "Pass", "edge": edge, "buyAt": None, "fee": fee}


def american_imp(odds):
    """American odds -> implied win chance in % (the book's cut included). None if missing/invalid."""
    try:
        o = float(odds)
    except (TypeError, ValueError):
        return None
    if abs(o) < 100:
        return None
    return round(100 * (100 / (o + 100) if o > 0 else -o / (-o + 100)), 2)


def american_from_p(p):
    """Win chance in % -> the American odds that would imply it (rounded the way books quote)."""
    if p is None or not 0 < p < 100:
        return None
    q = p / 100
    o = -100 * q / (1 - q) if q >= 0.5 else 100 * (1 - q) / q
    o = int(math.ceil(o / 5 - 1e-9) * 5)     # rounded toward the bettor-safe side (a bit longer odds)
    return o if abs(o) >= 100 else 100


def sb_classify(fair, odds):
    """Sports Book mode (Rick 2026-11-25): same win chance, same bar, compared with the sportsbook's own odds.
    The implied chance includes the book's cut (vig, ~4-5% a game), so no fee is added. Edge in % points.
    Buy = 15+ points under our chance; Wait = 8-15 (bet only at betAt odds or better); else Pass."""
    imp = american_imp(odds)
    if fair is None or imp is None:
        return {"call": "Pass", "edge": None, "betAt": None, "imp": imp}
    edge = round(fair - imp, 1)
    if edge >= C.VALUE_EDGE:
        return {"call": "Value", "edge": edge, "betAt": int(odds), "imp": imp}
    if edge >= C.WAIT_EDGE:
        return {"call": "Wait", "edge": edge, "betAt": american_from_p(fair - C.VALUE_EDGE), "imp": imp}
    return {"call": "Pass", "edge": edge, "betAt": None, "imp": imp}


def sell_check(fair, bid, fee=None):
    """Sell (if you own it): the price you'd get now (bid) is >= 15c above fair after fees.
    Back-tested live 2024-26 (market win % vs our own model, first signal per team per game):
    +3.5c, +10.0c, +1.9c per contract vs holding to the end."""
    if fair is None or bid is None or bid <= 0:
        return None
    fee = fee_cents(bid) if fee is None else fee
    edge = round(bid - fair - fee, 1)
    return {"bid": bid, "edge": edge} if edge >= C.VALUE_EDGE else None


GRADE_CUTS = ((85, "A+"), (75, "A"), (60, "B"), (45, "C"))
GRADE_TESTED = {"A+": 92, "A": 80, "B": 67, "C": 54, "F": 32}      # backtest win % per grade, 1,521 games 2021-26
COMBO_CUTS = ((33, "A"), (15, "B"), (7, "C"))            # combo hit chance: 1 in 3, 1 in 7, 1 in 14


def grade(p, cuts=GRADE_CUTS):
    """Letter grade for a win chance in percent. Never invents: None -> None."""
    if p is None:
        return None
    for lo, g in cuts:
        if p >= lo:
            return g
    return "F"


def confidence(fair, edge=None, completeness=1.0, calib=None):
    """Win chance for this team, in plain levels. It is confidence the TEAM WINS, not that the bet is good
    (Buy / Wait / Pass says that). Letter grade (Rick 2026-11-23/24): A+ = 85%+ (won 92%), A = 75-85% (won 80%), B = 60-75%,
    C = 45-60%, F = under 45%. Checked on 1,521 games 2021-26 (both teams, ties dropped):
    A won 84%, B 67%, C 54%, F 32%."""
    if fair is None:
        return {"score": 0, "level": "F", "win": None, "drivers": [{"k": "Win chance", "v": 0}]}
    level = grade(fair)
    out = {"score": int(round(fair)), "level": level, "win": round(fair, 1),
           "drivers": [{"k": "Win chance", "v": round(fair)}], "max": {"Win chance": 100}}
    if completeness < 1:
        out["missing"] = True
    return out


def why_line(c):
    """Exactly one short why-it-matters line."""
    if c.get("fair") is None:
        return "No sportsbook line yet"
    if c.get("price") is None:
        return "Price unavailable"
    for n in c.get("injNotes", []):
        if n.startswith("QB") and "priced in" not in n:
            return f"{n} — {abs(C.QB_OUT_PTS):g} pts"
    for n in c.get("oppInjNotes", []):
        if n.startswith("QB") and "priced in" not in n:
            return f"Opp {n} — +{abs(C.QB_OUT_PTS):g} pts"
    for n in c.get("injNotes", []):
        if "WR/CB" in n and "priced in" not in n:
            return f"{n} — {abs(C.WRCB_OUT_PTS):g} pts"
    for n in c.get("oppInjNotes", []):
        if "WR/CB" in n and "priced in" not in n:
            return f"Opp {n} — +{abs(C.WRCB_OUT_PTS):g} pts"
    if c.get("weatherWhy"):
        return c["weatherWhy"] if "favors" in c["weatherWhy"] else f"{c['weatherWhy']} — run game edge"
    e, call = c.get("edge"), c.get("call")
    if e is None:
        return "No pregame snapshot"
    if call == "Value":
        return f"{e:.0f}¢ under fair after fees"
    if call == "Wait":
        return f"{e:.0f}¢ under fair — wait for {c['buyAt']}¢"
    over = c["price"] - c["fair"]
    if over > 0:
        return f"Priced {over:.0f}¢ above fair"
    return f"Only {e:.0f}¢ edge after fees"
