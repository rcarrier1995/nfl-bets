"""Builds the board: every game, both teams, pregame calls, live calls, combos, Top 3."""
import os
from datetime import datetime, timedelta, timezone

from . import config as C
from zoneinfo import ZoneInfo
CT_TZ = ZoneInfo("America/Chicago")
from . import combos as CB
from . import model as M
from . import signals as SG
from . import profiles as PF
from .fetch import (soft_fail, LAST_WEEK, week_label, espn_scoreboard, current_scoreboard, espn_injuries, espn_summary, kalshi_events, kalshi_day_range, weather_batch, load_json,
                    save_json, iso, now_utc, HEALTH)
from .stats import abbrev, load_tables, starter_of, stat_key

LIVE_FILE = os.path.join(C.STATE, "live.json")
SNAP_FILE = os.path.join(C.STATE, "snapshots.json")      # pregame snapshots + Thursday baseline
PREV_BOARD = os.path.join(C.DOCS_DATA, "board.json")
FIXED_DOMES = {"ATL", "DET", "LV", "LAC", "LAR", "MIN", "NO"}


def parse_dt(s):
    if not s:
        return None
    s = s.replace("Z", "+00:00")
    if len(s) == 22 and s[-6] == "+" and s.count(":") == 2:   # 2026-11-22T21:25+00:00
        s = s[:16] + ":00" + s[16:]
    try:
        return datetime.fromisoformat(s)
    except Exception:
        return None


# ---------------- Kalshi ----------------
def kalshi_index(events):
    """frozenset(teams) -> list of {occ, prices{team: {...}}}. Price = yes ask (buy price)."""
    idx = {}
    for ev in events or []:
        prices = {}
        occ = None
        for m in ev.get("markets", []):
            code = m.get("ticker", "").rsplit("-", 1)[-1]
            team = C.KALSHI_TO_ESPN.get(code, code)
            ask = _cents(m.get("yes_ask_dollars"))
            bid = _cents(m.get("yes_bid_dollars"))
            last = _cents(m.get("last_price_dollars"))
            step = 1.0
            try:
                step = float(m.get("price_ranges", [{}])[0].get("step", "0.01")) * 100
            except Exception:
                pass
            prices[team] = {"ask": ask if ask and ask > 0 else None, "bid": bid, "last": last, "ticker": m.get("ticker"),
                            "tick": step, "status": m.get("status"), "result": m.get("result"),
                            "vol24": _num(m.get("volume_24h_fp", m.get("volume_24h"))),
                            "vol": _num(m.get("volume_fp", m.get("volume")))}
            occ = occ or parse_dt(m.get("occurrence_datetime") or m.get("expected_expiration_time"))
        if len(prices) == 2:
            idx.setdefault(frozenset(prices), []).append({"occ": occ, "prices": prices})
    return idx


def _num(v):
    try:
        return float(v)
    except Exception:
        return None


# thin market (idea 10, 2026-11-25): few trades today or a wide buy/sell gap -> the price can jump
THIN_SPREAD = 4      # cents between buy (ask) and sell (bid)
THIN_VOL = 10000     # contracts traded in the last 24 h


def thin_note(ask, bid, vol24):
    if ask is None:
        return None
    if bid is not None and ask - bid >= THIN_SPREAD:
        return f"Thin market: buy {ask:.0f}¢ but sell only {bid:.0f}¢ — price can jump"
    if vol24 is not None and vol24 < THIN_VOL:
        return f"Thin market: only {vol24:,.0f} traded today — price can jump"
    return None


def _cents(v):
    try:
        return round(float(v) * 100, 2)
    except Exception:
        return None


def match_kalshi(idx, a, h, kickoff):
    cands = idx.get(frozenset((a, h))) or []
    if not cands:
        return None
    if kickoff:
        cands = sorted(cands, key=lambda c: abs((c["occ"] - kickoff).total_seconds()) if c["occ"] else 9e9)
        if cands[0]["occ"] and abs((cands[0]["occ"] - kickoff).total_seconds()) > 4 * 86400:
            return None
    return cands[0]["prices"]


# ---------------- Weather ----------------
def game_point(home, venue):
    city = ((venue or {}).get("address") or {}).get("city", "")
    name = (venue or {}).get("fullName", "")
    for k, v in C.VENUE_OVERRIDES.items():
        if k in city or k in name:
            return v
    return C.STADIUMS.get(home)


def weather_window(wx, kickoff):
    """Hourly kickoff-1h to +5h: temp, sustained wind, gusts, precip."""
    if not wx or not kickoff or "hourly" not in wx:
        return None
    h = wx["hourly"]
    rows = []
    for i, t in enumerate(h.get("time", [])):
        dt = datetime.fromisoformat(t).replace(tzinfo=timezone.utc)
        if kickoff - timedelta(hours=1) <= dt <= kickoff + timedelta(hours=5):
            rows.append({"t": t[11:16], "rel": round((dt - kickoff).total_seconds() / 3600), "temp": _v(h, "temperature_2m", i),
                         "wind": _v(h, "wind_speed_10m", i), "gust": _v(h, "wind_gusts_10m", i),
                         "precip": _v(h, "precipitation", i), "code": _v(h, "weather_code", i)})
    if not rows:
        return None
    vals = lambda k: [r[k] for r in rows if r[k] is not None]  # noqa
    return {"hours": rows, "tempMin": min(vals("temp"), default=None), "tempMax": max(vals("temp"), default=None),
            "windMax": max(vals("wind"), default=None), "gustMax": max(vals("gust"), default=None),
            "precip": round(sum(vals("precip")), 2) if vals("precip") else None}


def _v(h, k, i):
    try:
        v = h[k][i]
        return None if v is None else round(float(v), 1)
    except Exception:
        return None


def wx_line(w, indoor):
    if indoor:
        return "Indoors"
    if not w:
        return None
    bits = []
    if w.get("tempMin") is not None:
        bits.append(f"{w['tempMin']:.0f}°F")
    if w.get("windMax") is not None:
        bits.append(f"wind {w['windMax']:.0f}")
    if w.get("gustMax") is not None:
        bits.append(f"gusts {w['gustMax']:.0f} mph")
    if w.get("precip"):
        bits.append(f"rain {w['precip']:.2f}\"")
    return " · ".join(bits)


# ---------------- Injuries (current only) ----------------
INJ_DAYS = 8    # an older entry on the league list is not about this week's game
SCRATCH = "Coach's Decision"
SCRATCH_HOURS = 24      # a healthy scratch is for one game: the list comes out about 90 minutes before kickoff


def old_scratch(row, kickoff, now=None):
    """A healthy scratch left over from the team's last game. ESPN keeps him "Out" until his next update (seen 2026-12-28:
    ten healthy starters counted as out for the next week's games), but he isn't hurt."""
    ko = parse_dt(kickoff) if isinstance(kickoff, str) else kickoff
    if not ko or (row.get("details") or {}).get("type") != SCRATCH:
        return False
    at = parse_dt(row.get("date")) or now
    return bool(at and ko - at > timedelta(hours=SCRATCH_HOURS))


def current_injuries(summary, team, tables, league=None, now=None, kickoff=None):
    """Out / Doubtful / Questionable players of one team: the league-wide list, plus anyone only on the game's own list
    (which stops at 5 a team)."""
    out, rows, seen = [], [], set()
    for i in (league or {}).get(team) or []:
        d = parse_dt(i.get("date"))
        if d and now and now - d > timedelta(days=INJ_DAYS):
            continue
        rows.append(i); seen.add((i.get("athlete") or {}).get("displayName"))
    for blk in (summary or {}).get("injuries") or []:
        if C.espn_abbr((blk.get("team") or {}).get("abbreviation")) == team:
            rows += [i for i in blk.get("injuries", []) if (i.get("athlete") or {}).get("displayName") not in seen]
    for inj in rows:
        status = inj.get("status") or ""
        if status not in ("Out", "Doubtful", "Questionable", "Injured Reserve"):
            continue
        if status == "Injured Reserve":
            continue   # long-term, already priced; not a "current bet" injury
        if old_scratch(inj, kickoff, now):
            continue
        a = inj.get("athlete") or {}
        full = a.get("displayName") or a.get("fullName") or ""
        ab = abbrev(full)
        pos_raw = ((a.get("position") or {}).get("abbreviation") or "")
        pos = C.POS_GROUP.get(pos_raw, pos_raw)
        key = stat_key(tables, team, full, ab)
        starter = starter_of(tables, team, full, ab) is not None
        prior = (tables.get("player_prior") or {}).get(key, {})
        out.append({"team": team, "player": full, "short": ab, "pos": pos, "status": status,
                    "starter": starter, "detail": ((inj.get("details") or {}).get("type") or ""),
                    "top10": prior.get("top10"), "grade": prior.get("grade")})
    return out


# ---------------- Team-level matchup bars ----------------
def matchup(team, tables):
    t = (tables.get("teams") or {}).get(team)
    if not t:
        return None   # UI shows "Rankings unavailable"
    return {k: t.get(k) for k in ("passOff", "runOff", "passDef", "runDef")} | {"runShare": t.get("runShare"),
            "players": None}       # filled by stats.players_today once the starters are known


# ---------------- Build ----------------
def build(now=None, extra_shrink=1.0, calib=None, sb_override=None):
    now = now or now_utc()
    tables = load_tables()
    sb, sb_stale = (sb_override, False) if sb_override else current_scoreboard()
    if not sb:
        return None
    kev, k_stale = kalshi_events()
    kidx = kalshi_index(kev)
    live_state = load_json(LIVE_FILE, {}) or {}
    snaps = load_json(SNAP_FILE, {}) or {}
    prev = load_json(PREV_BOARD, {}) or {}
    prev_calls = {c["key"]: c for c in prev.get("calls", [])}

    events = sb.get("events", [])
    season = (sb.get("season") or {}).get("year")
    week = (sb.get("week") or {}).get("number")

    # weather for open-air games not yet final (one batched call)
    pts, pt_idx = [], {}
    for ev in events:
        comp = ev["competitions"][0]
        home = _side(comp, "home")
        st = ev["status"]["type"]["state"]
        if st == "post" or _indoor(comp, home):
            continue
        p = game_point(home, comp.get("venue"))
        if p:
            pt_idx[ev["id"]] = len(pts)
            pts.append(p)
    wx_all, wx_stale = weather_batch(pts) if pts else ([], False)

    from .odds import refresh as odds_refresh
    sched = [(parse_dt(ev.get("date")), ev["status"]["type"]["state"]) for ev in events]   # quota.py windows
    cons = odds_refresh(sched, now)
    # extra free feeds (info only, never change a call): Polymarket, ESPN news, practice reports
    from . import feeds as FD
    team_ids = {}
    for ev in events:
        for t in ev["competitions"][0]["competitors"]:
            team_ids[str(t["team"].get("id"))] = C.espn_abbr(t["team"]["abbreviation"])
    nick = {}
    for ev in events:
        for t in ev["competitions"][0]["competitors"]:
            nick[C.espn_abbr(t["team"]["abbreviation"])] = t["team"].get("name") or t["team"].get("shortDisplayName")
    from . import books as BK
    league_inj = _safe(espn_injuries, None)
    extra = {"books": _safe(lambda: BK.refresh(nick, sched, now), {}),
             "poly": _safe(FD.poly_index, {}), "news": _safe(lambda: FD.news_feed(team_ids), {}),
             "practice": _safe(lambda: FD.practice_update(season, week, now), None)}
    games, calls, alerts = [], [], []
    for ev in events:
        g = build_game(ev, tables, kidx, wx_all, pt_idx, live_state, snaps, prev_calls, now, extra_shrink, calib, cons, extra, league_inj)
        games.append(g)
        for side in ("away", "home"):
            c = g["teams"][side]
            calls.append(c)
        alerts += g.get("alerts", [])

    # never act on an old price: if the price feed failed and the last good copy is > 12 min old,
    # live calls drop to Pass, dip alerts are dropped, and run.py sends no price pushes.
    if k_stale:
        kat = (load_json(os.path.join(C.CACHE, "kalshi_events.json"), {}) or {}).get("at")
        age = (now - parse_dt(kat)).total_seconds() / 60 if kat else 999
        if age > 12:
            alerts = []
            for c in calls:
                c["priceStale"] = round(age)
                c["sell"] = None
                if c.get("state") == "in" and c.get("liveCall") in ("Value", "Wait"):
                    c["liveCall"] = "Pass"
                    c.setdefault("liveLines", []).insert(0, {"text": f"⏸ Price feed delayed {age:.0f} min — no live calls until it's back", "kind": "pause"})
    games.sort(key=lambda g: (g["kickoff"] or ""))
    # Combos: live + scheduled (never final), both sides, all calls incl. Pass
    pool = []
    for g in games:
        if g["state"] == "post":
            continue
        a, h = g["teams"]["away"], g["teams"]["home"]
        fa, fh = _combo_fair(a), _combo_fair(h)
        if None in (fa, fh) or not a.get("price") or not h.get("price"):
            continue
        pool.append((_leg(g, a, fa), _leg(g, h, fh)))
    std = CB.search(pool)
    combined_legs = [l for pair in pool for l in pair
                     if (l.get("fair") or 0) >= C.SHOE_IN or l.get("lopsided") or l.get("tdDip")]
    comb = CB.search_legs(combined_legs)
    safer = CB.search_safe(pool)

    # next week: early prices as soon as Kalshi lists them (no pushes, no combos, flagged early)
    next_games = []
    if week and int(week) < LAST_WEEK:
        try:
            sb2, _ = espn_scoreboard(week=int(week) + 1, season=season)
            for ev in (sb2 or {}).get("events", []):
                if ev["status"]["type"]["state"] == "pre":
                    next_games.append(build_game(ev, tables, kidx, [], {}, live_state, snaps, prev_calls, now,
                                                 extra_shrink, calib, None, league_inj=league_inj))
        except Exception as e:  # noqa
            HEALTH.fail("espn-next", e)
    next_games.sort(key=lambda g: (g["kickoff"] or ""))
    early = early_track(next_games, games, snaps, now)

    from .lag import record_and_detect
    from .timing import best_time
    record_and_detect({"games": games}, now)
    for c in calls:
        c["bestTime"] = best_time(c)
    top3 = top_three([c for c in calls if c.get("state") == "pre"])
    save_json(LIVE_FILE, live_state, compact=True)
    save_json(SNAP_FILE, snaps, compact=True)
    feeds_stale = {"espn": sb_stale, "kalshi": k_stale, "weather": wx_stale,
                   "polymarket": not extra["poly"], "practice": extra["practice"] is None}
    HEALTH.save()
    return {
        "leagueInj": league_inj,      # for the starter check; run.py takes it out before saving
        "generatedAt": iso(now), "season": season, "week": week, "weekLabel": week_label(week),
        "games": games, "calls": calls, "top3": top3,
        "combos": {"standard": std, "combined": comb, "safer": safer, "pool": [l for pair in pool for l in pair],
                   "poolGames": len(pool)},
        "alerts": alerts, "feedsStale": feeds_stale, "tablesBuiltAt": tables.get("builtAt"),
        "nextWeek": next_games, "earlyStudy": early,
    }


EARLY_FILE = os.path.join(C.STATE, "early_prices.json")


def early_track(next_games, games, snaps, now):
    """Remember the first price we saw for each next-week team; once that game kicks off, compare it with
    the last pregame price. Answers: does buying early beat waiting for kickoff?"""
    st = load_json(EARLY_FILE, {}) or {}
    first, done = st.setdefault("first", {}), st.setdefault("done", {})
    for g in next_games:
        for side in ("away", "home"):
            c = g["teams"][side]
            if c.get("price") is not None and c["key"] not in first:
                first[c["key"]] = {"price": c["price"], "fair": c.get("fair"), "at": iso(now)}
    for g in games:
        if g.get("state") == "pre":
            continue
        for side in ("away", "home"):
            c = g["teams"][side]
            f, kick = first.get(c["key"]), c.get("pregamePrice")
            if f and kick is not None and c["key"] not in done:
                done[c["key"]] = {"early": f["price"], "kickoff": kick, "team": c["team"]}
    d = list(done.values())
    save_json(EARLY_FILE, st, compact=True)
    if not d:
        return {"n": 0}
    diffs = [x["kickoff"] - x["early"] for x in d]   # + means early was cheaper
    return {"n": len(d), "avg": round(sum(diffs) / len(d), 1),
            "cheaper": sum(1 for x in diffs if x > 0), "dearer": sum(1 for x in diffs if x < 0)}


def _combo_fair(c):
    return c.get("liveFair") if c.get("state") == "in" else c.get("fair")


def _leg(g, c, fair):
    leg = {"gameId": g["id"], "team": c["team"], "opp": c["opp"], "fair": fair, "price": c["price"],
           "call": c.get("liveCall") if c.get("state") == "in" else c.get("call"),
           "label": g["short"], "state": g["state"], "lopsided": abs(g.get("spreadPts") or 0) >= C.LOPSIDED_SPREAD
           and (c.get("spreadMargin") or 0) > 0, "tdDip": bool(c.get("justScoredTD"))}
    leg["tags"] = CB.leg_label(leg)
    return leg


def _side(comp, ha):
    for t in comp["competitors"]:
        if t["homeAway"] == ha:
            return C.espn_abbr(t["team"]["abbreviation"])
    return None


def _indoor(comp, home):
    v = comp.get("venue") or {}
    if v.get("indoor"):
        return True
    return home in FIXED_DOMES and not comp.get("neutralSite")


def espn_ml(odds):
    """The ESPN feed's moneyline per side, American odds, while it still means something. {} if missing or out of date.
    Books take the moneyline down ("OFF") while a line is moving and only the opening one is left. That one is used only
    while the spread is still at its opening number (2026-12-27: SF was favored by 16.5 and priced as a coin flip
    from a weeks-old opening moneyline). Without a usable one the current spread sets the price."""
    ml = (odds or {}).get("moneyline") or {}

    def at(k):
        out = {}
        for side in ("home", "away"):
            v = _num_line(((ml.get(side) or {}).get(k) or {}).get("odds"))
            if v is not None and abs(v) >= 100:
                out[side] = int(round(v))
        return out if len(out) == 2 else {}
    for k in ("close", "current"):
        if at(k):
            return at(k)
    now = _num_line((odds or {}).get("spread"))
    first = _num_line((((((odds or {}).get("pointSpread") or {}).get("home") or {}).get("open")) or {}).get("line"))
    return at("open") if now is None or (first is not None and abs(now - first) < 0.5) else {}


def _num_line(v):
    try:
        return float(str(v).replace("\u2212", "-").replace("+", ""))
    except (TypeError, ValueError):
        return None


def espn_ml_p(odds):
    """Devigged home win chance from that moneyline. None if there is none to trust."""
    ml = espn_ml(odds)
    if not ml:
        return None
    ph, pa = ((100 / (v + 100) if v > 0 else -v / (-v + 100)) for v in (ml["home"], ml["away"]))
    return round(ph / (ph + pa), 4)


def _safe(fn, default):
    """A broken extra feed must never break the board: its slot just stays empty."""
    try:
        return fn()
    except Exception as e:  # noqa
        HEALTH.fail("extra-feed", e)
        print("extra feed failed:", e)
        return default


def build_game(ev, tables, kidx, wx_all, pt_idx, live_state, snaps, prev_calls, now, extra_shrink, calib, cons=None,
               extra=None, league_inj=None):
    comp = ev["competitions"][0]
    st = ev["status"]
    state = st["type"]["state"]           # pre / in / post
    kickoff = parse_dt(ev.get("date"))
    away, home = _side(comp, "away"), _side(comp, "home")
    comps = {t["homeAway"]: t for t in comp["competitors"]}
    indoor = _indoor(comp, home)
    neutral = bool(comp.get("neutralSite"))
    gid = ev["id"]
    gkey = f"{season_key(ev)}|{gid}"
    summary = None
    need_summary = state == "in" or (state == "pre" and kickoff and kickoff - now < timedelta(days=8)) or \
        (state == "post" and gid in live_state and not live_state[gid].get("summaryFinal"))
    if need_summary:
        summary, _ = espn_summary(gid)
    # odds: scoreboard first, else summary pickcenter
    odds = (comp.get("odds") or [None])[0] or ((summary or {}).get("pickcenter") or [None])[0]
    spread_home = None
    total = None
    book = None
    if odds and odds.get("spread") is not None:
        try:
            spread_home = float(odds["spread"])
            total = odds.get("overUnder")
            book = (odds.get("provider") or {}).get("name")
        except Exception:
            spread_home = None
    espn_spread = spread_home
    cs = (cons or {}).get(f"{away}@{home}") if state == "pre" else None
    ml_home = espn_ml_p(odds) if state == "pre" else None
    ml_raw = espn_ml(odds) if state == "pre" else {}
    espn_book = (odds or {}).get("provider", {}).get("name") if odds else None
    if cs:   # sharper: many-book consensus moneyline, as an equivalent spread
        from .odds import spread_from_p
        spread_home = spread_from_p(cs["pHome"])
        book = f"Consensus of {cs['books']} books" + (" incl. Pinnacle" if cs.get("pinnacle") else "")
    elif ml_home is not None:   # review 2026-11-23: the book's own moneyline is ~1.2c from Kalshi vs 2.7c for the spread formula
        from .odds import spread_from_p
        spread_home = spread_from_p(ml_home)
        book = f"{book or 'ESPN'} moneyline"
    snap = snaps.get(gkey, {})
    if spread_home is None and snap.get("spreadHome") is not None:
        spread_home, total, book = snap["spreadHome"], snap.get("total"), snap.get("book")
    wx = None
    if not indoor and gid in pt_idx and pt_idx[gid] < len(wx_all or []):
        wx = weather_window(wx_all[pt_idx[gid]], kickoff)
    if wx is None and snap.get("wx"):
        wx = snap["wx"]
    prices = match_kalshi(kidx, away, home, kickoff) or {}
    lg = league_inj if state != "post" else None
    inj = {t: current_injuries(summary, t, tables, lg, now, kickoff) for t in (away, home)}
    if summary is None and not lg and snap.get("inj"):
        inj = snap["inj"]

    g = {"id": gid, "key": gkey, "away": away, "home": home, "short": f"{away} @ {home}",
         "kickoff": ev.get("date"), "state": state, "detail": st["type"].get("shortDetail"),
         "period": st.get("period"), "clock": st.get("displayClock"),
         "score": {"away": _int(comps["away"].get("score")), "home": _int(comps["home"].get("score"))},
         "linescores": {s: [_int(x.get("displayValue")) for x in (comps[s].get("linescores") or [])] for s in ("away", "home")},
         "venue": (comp.get("venue") or {}).get("fullName"), "indoor": indoor, "neutral": neutral,
         "situation": SG.tags(g_season(ev), away, home) + SG.venue_tags(away, home, indoor, neutral, wx),
         "logos": {away: comps["away"]["team"].get("logo"), home: comps["home"]["team"].get("logo")},
         "colors": {away: "#" + (comps["away"]["team"].get("color") or "334155"),
                    home: "#" + (comps["home"]["team"].get("color") or "334155")},
         "spreadHome": spread_home, "total": total, "book": book, "espnSpread": espn_spread,
         "spreadPts": None if spread_home is None else abs(spread_home),
         "weather": wx, "weatherLine": wx_line(wx, indoor),
         "injuries": inj[away] + inj[home],
         "keyInjuries": len([i for i in inj[away] + inj[home] if i["starter"] and i["status"] in ("Out", "Doubtful")]),
         "matchup": {away: matchup(away, tables), home: matchup(home, tables)},
         "matchupLines": PF.matchup_lines(away, home),
         "grades": {away: PF.scores(away), home: PF.scores(home)}}
    # line move since we first saw the game, and how far the books disagree (context only)
    first = snap.get("open") if snap.get("open") is not None else espn_spread
    g["openSpread"] = first
    if first is not None and espn_spread is not None and abs(espn_spread - first) >= 0.5:
        fav = home if espn_spread - first < 0 else away
        g["lineMoveLine"] = f"Line moved {abs(espn_spread - first):.1f} pts toward {fav} since it opened here ({first:+.1f} → {espn_spread:+.1f} {home})"
    if cs and cs.get("pMin") is not None and cs.get("books", 0) >= 3:
        lo, hi = round(cs["pMin"] * 100), round(cs["pMax"] * 100)
        g["bookRangeLine"] = (f"Books agree: {home} {lo}–{hi}%" if hi - lo <= 3 else
                              f"Books disagree: {home} {lo}–{hi}% across {cs['books']} books")
    if neutral and spread_home is not None:
        pass  # spread already neutral-site; HFA dropped in EPA margin

    # ----- pregame calls (frozen at kickoff from the snapshot) -----
    teams = {}
    pre_fair = {}
    margin_home = None if spread_home is None else -spread_home
    for side, team, opp, is_home in (("away", away, home, False), ("home", home, away, True)):
        teams[side] = {"team": team, "opp": opp, "side": side, "gameId": gid, "key": f"{gkey}|{team}",
                       "name": C.TEAM_NAMES.get(team, team), "state": state}
    if margin_home is not None:
        adj_h, adj_detail = M.epa_adjustment(home, away, True, neutral, margin_home, tables.get("teams", {}))
        w_h, w_why_h = M.weather_pts(home, away, wx, tables.get("teams", {}), indoor)
        w_a, w_why_a = M.weather_pts(away, home, wx, tables.get("teams", {}), indoor)
        th = snap.get("thursday") or {}
        b_inj = th.get("inj") if th else None
        move = None
        if th and th.get("spreadHome") is not None and (espn_spread if espn_spread is not None else spread_home) is not None:
            move = (espn_spread if espn_spread is not None else spread_home) - th["spreadHome"]
        i_h, n_h = M.injury_pts(inj[home], b_inj, move)
        i_a, n_a = M.injury_pts(inj[away], b_inj, move)
        g_h, g_why = PF.adjust_pts(away, home)    # only grades that beat the line in the weekly study
        ng_h, n_why = 0.0, None
        from . import qbstart as QB
        qbs = QB.known(gid, away, home, inj[away] + inj[home], tables, now) if state == "pre" else {}
        g["priceQB"] = {t: q["qb"] for t, q in qbs.items()}      # the starter check compares it with the Edge's QB
        if state == "pre":
            try:   # NFL Next Gen Stats QB nudge (Rick 2026-12-13), capped at 2 pts
                ng_h, n_why = M.ngs_pts(g_season(ev), g_week(ev), home, away, inj[away] + inj[home], qbs)
            except Exception as e:
                soft_fail("QB Next Gen Stats", e)
        pts_home = margin_home + adj_h + (w_h - w_a) + (i_h - i_a) + g_h + ng_h
        f_h, f_a, shrink = M.fair_pair(pts_home, extra_shrink)
        eq, boost = None, 0
        if state == "pre":
            try:   # Elite QB weak D (Rick 2026-11-26): small fair boost, see watch.EQWD_BOOST
                from . import watch as WT
                eq = WT.eqwd_team(g_season(ev), g_week(ev), away, home, inj[away] + inj[home], qbs)
                boost = WT.EQWD_BOOST if eq else 0
            except Exception as e:
                soft_fail("Elite QB weak D", e)
        if eq == home:
            f_h, f_a = round(min(99.0, f_h + boost), 1), round(max(1.0, f_a - boost), 1)
        elif eq == away:
            f_h, f_a = round(max(1.0, f_h - boost), 1), round(min(99.0, f_a + boost), 1)
        pre_fair = {home: f_h, away: f_a}
        parts = {home: {"spread": margin_home, "epa": adj_h, "epaDetail": adj_detail, "weather": w_h - w_a,
                        "weatherWhy": w_why_h or w_why_a, "inj": i_h - i_a, "injNotes": n_h, "oppInjNotes": n_a,
                        "grades": g_h, "gradesWhy": g_why, "ngs": ng_h, "ngsWhy": n_why, "pts": round(pts_home, 2), "shrink": shrink,
                        "eqwd": boost if eq == home else -boost if eq else 0},
                 away: {"spread": -margin_home, "epa": -adj_h, "epaDetail": adj_detail, "weather": w_a - w_h,
                        "weatherWhy": w_why_a or w_why_h, "inj": i_a - i_h, "injNotes": n_a, "oppInjNotes": n_h,
                        "grades": -g_h, "gradesWhy": g_why, "ngs": -ng_h, "ngsWhy": n_why, "pts": round(-pts_home, 2), "shrink": shrink,
                        "eqwd": boost if eq == away else -boost if eq else 0}}
    else:
        parts = {}
    for side in ("away", "home"):
        c = teams[side]
        team = c["team"]
        pr = prices.get(team) or {}
        price = pr.get("ask")
        c["price"] = price
        c["bid"] = pr.get("bid")
        c["ticker"] = pr.get("ticker")
        c["sell"] = None
        c["tick"] = pr.get("tick", 1.0)
        c["thin"] = thin_note(price, c["bid"], pr.get("vol24")) if state != "post" else None
        # sportsbook consensus vs Kalshi (idea 9): only when the Odds API key is on and 3+ books agree on a price
        c["bookP"] = c["bookGap"] = None
        if cs and cs.get("books", 0) >= 3:
            bp = cs["pHome"] * 100 if side == "home" else (1 - cs["pHome"]) * 100
            c["bookP"] = round(bp, 1)
            c["bookGap"] = None if price is None else round(bp - price, 1)
        c["fair"] = pre_fair.get(team)
        p = parts.get(team, {})
        c["spreadMargin"] = p.get("spread")
        c["parts"] = {k: v for k, v in p.items() if k not in ("injNotes", "oppInjNotes")}
        c["injNotes"], c["oppInjNotes"] = p.get("injNotes", []), p.get("oppInjNotes", [])
        c["weatherWhy"] = None
        if p.get("weather"):
            c["weatherWhy"] = p["weatherWhy"] if p["weather"] > 0 else f"{p['weatherWhy']} favors {c['opp']} run game"
        # Sports Book mode: real sportsbook moneyline (best across books with the Odds API key, else ESPN's book)
        if state == "pre":
            best = ((cs or {}).get("best") or {}).get(team)
            if best:
                c["sbOdds"], c["sbBook"] = best["odds"], best["book"]
            elif side in ml_raw:
                c["sbOdds"], c["sbBook"] = ml_raw[side], espn_book or "ESPN"
            else:
                c["sbOdds"] = c["sbBook"] = None
            c["sb"] = M.sb_classify(c["fair"], c["sbOdds"])
        else:
            s0 = (snap.get("teams") or {}).get(team, {})
            c["sbOdds"], c["sbBook"], c["sb"] = s0.get("sbOdds"), s0.get("sbBook"), s0.get("sb")
        if state == "pre":
            cl = M.classify(c["fair"], price)
            c.update(cl)
            if cl["call"] == "Pass":
                c["sell"] = M.sell_check(c["fair"], c["bid"])
        else:
            # pregame call is frozen at kickoff: use the last pregame snapshot
            s = (snap.get("teams") or {}).get(team, {})
            for k in ("fair", "call", "edge", "buyAt", "fee", "confidence", "why"):
                if k in s:
                    c[k] = s[k]
            c.setdefault("call", "Pass")
            c.setdefault("fee", M.fee_cents(price))
            c["pregamePrice"] = s.get("price")
        completeness = sum([price is not None, c["fair"] is not None, bool(teams_ok(tables, team)),
                            summary is not None or bool(snap.get("inj")), indoor or wx is not None]) / 5.0
        if "confidence" not in c or state == "pre":
            c["confidence"] = M.confidence(c["fair"], c.get("edge"), completeness, calib)
        if "why" not in c or state == "pre":
            c["why"] = M.why_line(c)
        c["profit"] = None if price is None else round(100 - price, 2)
        c["reasons"] = reasons(c, g, tables)
        # price move vs last board
        pc = prev_calls.get(c["key"], {})
        c["prevPrice"] = pc.get("price") if pc.get("price") != price else pc.get("prevPrice")
        c["priceAt"] = iso(now)
        c["priceChangedAt"] = iso(now) if pc.get("price") != price else pc.get("priceChangedAt", iso(now))
        # today's low / high price (Central day), from our own checks
        day = now.astimezone(CT_TZ).strftime("%Y-%m-%d")
        c["dayDate"], c["dayLo"], c["dayHi"] = day, price, price
        if pc.get("dayDate") == day:
            vals = [v for v in (pc.get("dayLo"), pc.get("dayHi"), price) if v is not None]
            if vals:
                c["dayLo"], c["dayHi"] = min(vals), max(vals)
        # on game day (and during the game) use Kalshi's own traded low / high since midnight CT
        kick = parse_dt(ev.get("date"))
        if pr.get("ticker") and kick and state != "post" and (state == "in" or kick.astimezone(CT_TZ).strftime("%Y-%m-%d") == day):
            mid = kick.astimezone(CT_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
            rg = kalshi_day_range(pr["ticker"], mid.timestamp(), now.timestamp())
            if rg:
                vals = [v for v in (c["dayLo"], c["dayHi"], rg[0], rg[1]) if v is not None]
                c["dayLo"], c["dayHi"] = min(vals), max(vals)
    g["teams"] = teams
    if extra is not None:
        from . import feeds as FD
        from . import books as BK
        for step in (lambda: FD.poly_attach(g, extra["poly"], kickoff, now), lambda: FD.fpi_attach(g, summary),
                     lambda: FD.news_attach(g, extra["news"], tables),
                     lambda: FD.practice_attach(g, extra["practice"], tables),
                     lambda: FD.volume_attach(g, prices, now),
                     lambda: BK.attach(g, extra["books"])):
            _safe(step, None)
        from .odds import live_attach
        for step in (lambda: live_attach(g, cons, kickoff, now),):
            _safe(step, None)

    # snapshot every pregame fair/price/call before kickoff
    if state == "pre":
        snaps[gkey] = {"spreadHome": spread_home, "total": total, "book": book, "wx": wx, "inj": inj,
                       "kickoff": ev.get("date"), "away": away, "home": home, "week": g_week(ev),
                       "season": g_season(ev), "at": iso(now), "qbs": qbs if margin_home is not None else {},
                       "teams": {teams[s]["team"]: {k: teams[s].get(k) for k in
                                 ("fair", "price", "call", "edge", "buyAt", "fee", "confidence", "why",
                                  "sbOdds", "sbBook", "sb")}
                                 for s in ("away", "home")},
                       "thursday": snap.get("thursday"),
                       "open": snap.get("open") if snap.get("open") is not None else espn_spread}
    # live
    if state in ("in", "post") and summary is not None or state == "in":
        from .live import live_update
        live_update(g, summary, ev, tables, live_state, snaps.get(gkey, {}), now)
        if state == "in":
            from .odds import live_sb
            _safe(lambda: live_sb(g, cons, kickoff, now), None)
    elif gid in live_state:
        g["quarters"] = live_state[gid].get("quarters", [])
        g["injLive"] = live_state[gid].get("injLive", [])
    if state == "post":
        g["result"] = result(g, snaps.get(gkey, {}))
        if gid in live_state and summary is not None:
            live_state[gid]["summaryFinal"] = True
    g["changes"] = changes_since_thursday(g, snaps.get(gkey, {}))
    return g


def teams_ok(tables, team):
    return (tables.get("teams") or {}).get(team)


def season_key(ev):
    return f"{g_season(ev)}-w{g_week(ev)}"


def g_season(ev):
    return (ev.get("season") or {}).get("year")


def g_week(ev):
    return (ev.get("week") or {}).get("number")


def _int(x):
    try:
        return int(float(x))
    except Exception:
        return None


def reasons(c, g, tables):
    """Short labels only, for the Full breakdown."""
    r = []
    p = c.get("parts") or {}
    if p.get("spread") is not None:
        r.append(f"Line {c['team']} {-p['spread']:+.1f}" if p["spread"] else f"Line {c['team']} PK")
    if p.get("epa"):
        r.append(f"EPA adj {p['epa']:+.1f} pts")
    if p.get("weather"):
        r.append(f"Weather {p['weather']:+.1f} pts")
    if p.get("inj"):
        r.append(f"Injuries {p['inj']:+.1f} pts")
    return r


def result(g, snap):
    a, h = g["score"]["away"], g["score"]["home"]
    if a is None or h is None:
        return None
    winner = g["away"] if a > h else g["home"] if h > a else None
    t = snap.get("teams") or {}
    fa = (t.get(g["away"]) or {}).get("fair")
    fh = (t.get(g["home"]) or {}).get("fair")
    pick = None if fa is None or fh is None else (g["home"] if fh >= fa else g["away"])
    return {"winner": winner, "tie": a == h, "final": f"{g['away']} {a} — {g['home']} {h}", "pick": pick,
            "right": None if pick is None else (pick == winner)}


def changes_since_thursday(g, snap):
    th = snap.get("thursday")
    if not th:
        return []
    out = []
    for side in ("away", "home"):
        c = g["teams"][side]
        b = (th.get("teams") or {}).get(c["team"], {})
        if b.get("price") is not None and c.get("price") is not None and abs(b["price"] - c["price"]) >= 1:
            out.append(f"{c['team']} price {b['price']:.0f}¢ → {c['price']:.0f}¢")
        if b.get("call") and b.get("call") != c.get("call"):
            out.append(f"{c['team']} call {b['call']} → {c['call']}")
        if b.get("fair") is not None and c.get("fair") is not None and abs(b["fair"] - c["fair"]) >= 1:
            out.append(f"{c['team']} fair {b['fair']:.0f}¢ → {c['fair']:.0f}¢")
    old = {(i["team"], i["player"], i["status"]) for i in th.get("inj", [])}
    for i in g.get("injuries", []):
        if i["starter"] and (i["team"], i["player"], i["status"]) not in old:
            out.append(f"{i['team']} {i['pos']} {i['short']} now {i['status']}")
    if th.get("wxLine") and g.get("weatherLine") and th["wxLine"] != g["weatherLine"] and not g["indoor"]:
        out.append(f"Weather {th['wxLine']} → {g['weatherLine']}")
    return out


def top_three(calls):
    """Value first, then biggest edge, then confidence. Fewer when fewer qualify."""
    q = [c for c in calls if c.get("call") in ("Value", "Wait") and c.get("price") is not None]
    q.sort(key=lambda c: (c["call"] != "Value", -(c.get("edge") or 0), -c["confidence"]["score"]))
    return [c["key"] for c in q[:3]]


def set_thursday_baseline(board):
    snaps = load_json(SNAP_FILE, {}) or {}
    for g in board["games"]:
        if g["state"] != "pre" or g["key"] not in snaps:
            continue
        s = snaps[g["key"]]
        s["thursday"] = {"at": board["generatedAt"], "inj": [i for i in g["injuries"] if i["starter"]],
                         "spreadHome": g.get("espnSpread") if g.get("espnSpread") is not None else g.get("spreadHome"),
                         "wxLine": g.get("weatherLine"),
                         "teams": {g["teams"][x]["team"]: {k: g["teams"][x].get(k) for k in ("fair", "price", "call")}
                                   for x in ("away", "home")}}
    save_json(SNAP_FILE, snaps, compact=True)
