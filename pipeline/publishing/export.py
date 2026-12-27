"""Export the lightweight JSON the website reads (web/public/data/*.json) and append
predictions to the permanent log (data/predictions/predictions.csv).

Requires: snapshots.parquet (with current-season daily landmarks) and production
artifacts (models/artifacts). Run after `production fit`.
"""
from __future__ import annotations

import csv
import json
import os
import pickle
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.collectors.http import gl, rows, RAW
from pipeline.features.status import REGIME
from pipeline.models import train as T
from pipeline.models.production import ART, CAL, CURRENT, predict_current

ROOT = Path(__file__).resolve().parents[2]
PROC = ROOT / "data" / "processed"
WEB = ROOT / "web" / "public" / "data"
PRED = Path(os.environ["LEE_WATCH_PRED_DIR"]) if os.environ.get("LEE_WATCH_PRED_DIR") else ROOT / "data" / "predictions"
LEE = 1631253
# a prediction is "live" only when produced by the publishing workflow (GitHub Actions);
# anything computed for dates before the first published run is "reconstructed".
IS_PUBLISHING = os.environ.get("GITHUB_ACTIONS") == "true" or os.environ.get("LEE_WATCH_PUBLISH") == "1"
GL_HEADSHOT = "https://ak-static.cms.nba.com/wp-content/uploads/headshots/gleague/1040x760/{}.png"
NBA_HEADSHOT = "https://cdn.nba.com/headshots/nba/latest/260x190/{}.png"

GROUPS = {
    "recent": ["l5_pts36", "l5_ts", "l5_mpg", "trend_pts36", "trend_ts", "trend_mpg"],
    "season": ["pts36", "reb36", "oreb36", "dreb36", "ast36", "stl36", "blk36", "tov36", "pf36",
               "fg3a36", "fta36", "plus_minus36", "ts", "efg", "usg", "orb_pct", "drb_pct",
               "ast_pct", "ast_to", "fg3_rate", "pts_sd", "win_pct"],
    "shooting_sample": ["fg3_eb", "ft_eb"],
    "minutes": ["GP", "MIN", "mpg", "days_since_last_game"],
    "market": ["open_slots"],
    "calendar": ["days_since_start", "days_to_deadline", "days_to_end"],
}
GROUP_LABEL = {
    "recent": ("최근 경기력", "Recent form"),
    "season": ("시즌 누적 경기력", "Season-to-date performance"),
    "shooting_sample": ("슈팅 표본 확대", "Shooting sample"),
    "minutes": ("출전 시간·경기 수", "Minutes & games"),
    "market": ("NBA 계약시장(투웨이 공석)", "Contract market (open two-way slots)"),
    "calendar": ("계약 마감까지 남은 기간", "Time left before deadline"),
    "interaction": ("복합 효과(상호작용)", "Interaction terms"),
    "profile": ("경력·신체 조건", "Profile"),
}


TARGET_KEYS = {
    "twS": {"twS", "twS_lo", "twS_hi", "tw_pre", "tw_post", "d_tw", "contrib", "lo", "hi", "rank_tw", "prev_twS", "rank", "last_pub", "value"},
    "anyS": {"anyS", "anyS_lo", "anyS_hi", "any_pre", "any_post", "d_any", "any_lo", "any_hi", "rank_any"},
    "debutS": {"debutS"}, "tw30": {"tw30"}, "tw7": {"tw7"}, "any30": {"any30"}, "any7": {"any7"},
}
PROB_KEYS = {"twS", "twS_lo", "twS_hi", "anyS", "anyS_lo", "anyS_hi", "debutS", "tw7", "tw30", "any7", "any30",
             "tw_pre", "tw_post", "any_pre", "any_post", "d_tw", "d_any", "contrib", "lo", "hi", "any_lo", "any_hi",
             "rank_tw", "rank_any", "prev_twS", "rank", "last_pub", "value"}
GATE = {"passed": set()}


def strip_probs(o, keys=None):
    """A target's probabilities leave the pipeline only if that target passed the one-shot final
    test (changelog 2026-11-29: per-target gate)."""
    keys = PROB_KEYS if keys is None else keys
    if isinstance(o, dict):
        return {k: (None if k in keys else strip_probs(v, keys)) for k, v in o.items()}
    if isinstance(o, list):
        return [strip_probs(x, keys) for x in o]
    return o


def jdump(name, obj):
    WEB.mkdir(parents=True, exist_ok=True)
    if name not in ("model-report.json", "photos.json", "comparable-players.json", "nba-rosters.json"):
        blocked = set().union(*[TARGET_KEYS[t] for t in TARGET_KEYS if t not in GATE["passed"]]) if GATE["passed"] != "all" else set()
        if blocked:
            obj = strip_probs(obj, blocked)
        if name == "lee-probability.json" and "twS" not in GATE["passed"]:
            obj["history"] = []
    (WEB / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=_d), encoding="utf-8")


def _d(o):
    if isinstance(o, (pd.Timestamp, datetime)):
        return o.strftime("%Y-%m-%d")
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return None if np.isnan(o) else round(float(o), 6)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if pd.isna(o):
        return None
    return str(o)


def r(x, n=4):
    try:
        if x is None or pd.isna(x):
            return None
        return round(float(x), n)
    except Exception:
        return None


# ----------------------------------------------------------------- contributions (M2)
def m2_contrib(spec, pre: pd.DataFrame, post: pd.DataFrame):
    """Exact additive decomposition of the logit change for the linear model."""
    m = spec[1]
    Xa, _ = T.design(pre, m["med"]); Xb, _ = T.design(post, m["med"])
    w = m["m"].coef_[0] / m["sc"].scale_
    d = (Xb.values[0] - Xa.values[0]) * w
    cols = list(Xa.columns)
    out = {}
    for c, v in zip(cols, d):
        g = "interaction" if "*" in c else next((k for k, vs in GROUPS.items() if c in vs), "profile")
        out[g] = out.get(g, 0.0) + float(v)
    return out


def headline(g, prev_games, d_tw, first):
    """Factual headline from the box score only (the probability change is shown as a number,
    never attributed to the game in the headline: it also moves with time and the contract market)."""
    pts, reb, ast = int(g["PTS"]), int(g["REB"]), int(g["AST"])
    m3, a3 = int(g["FG3M"]), int(g["FG3A"])
    prev_pts = [x["pts"] for x in prev_games]
    dd = sum(v >= 10 for v in (pts, reb, ast)) >= 2
    prev_dd = any(sum(v >= 10 for v in (x["pts"], x["reb"], x["ast"])) >= 2 for x in prev_games)
    streak = 1
    for x in reversed(prev_games):
        if x["pts"] >= 10 and pts >= 10:
            streak += 1
        else:
            break
    if first:
        return (f"시즌 첫 경기 {pts}득점·3점슛 {m3}/{a3}", f"Season opener: {pts} pts, {m3}/{a3} from three")
    if prev_pts and pts > max(prev_pts) and pts >= 15:
        if m3 >= 4:
            return (f"{pts}득점·3점슛 {m3}개…시즌 최고", f"Season-high {pts} pts with {m3} threes")
        return (f"{pts}득점, 시즌 최고 기록", f"Season-high {pts} points")
    if dd:
        k = f"{pts}득점 {reb}리바운드" if reb >= 10 else f"{pts}득점 {ast}어시스트"
        ke = f"{pts} pts, {reb} reb" if reb >= 10 else f"{pts} pts, {ast} ast"
        return ((f"첫 더블더블, {k}" if not prev_dd else f"더블더블, {k}"), (f"First double-double: {ke}" if not prev_dd else f"Double-double: {ke}"))
    if m3 >= 5:
        return (f"3점슛 {m3}/{a3}, {pts}득점", f"{m3}-of-{a3} from three, {pts} pts")
    if streak >= 3:
        return (f"{streak}경기 연속 두 자릿수 득점({pts}득점)", f"{streak} straight double-digit games ({pts} pts)")
    if pts <= 5:
        return (f"{pts}득점에 그친 날", f"Held to {pts} points")
    if a3 >= 4 and m3 <= 1:
        return (f"3점슛 {m3}/{a3}, 막힌 외곽", f"{m3}-of-{a3} from three")
    if reb >= 10:
        return (f"리바운드 {reb}개, {pts}득점", f"{reb} rebounds, {pts} pts")
    return (f"{pts}득점 {reb}리바운드 {ast}어시스트", f"{pts} pts, {reb} reb, {ast} ast")


WINTER_SHOWCASE_ARENA = "Orange County Convention Center"  # neutral site, Orlando; games count as regular season


def winter_showcase_ids(schedule):
    """Game IDs played at the Winter Showcase. The league logs them as ordinary regular-season games
    with nominal home/away teams, so the venue in the official schedule identifies them."""
    return {g["gameId"] for d in schedule["leagueSchedule"]["gameDates"] for g in d["games"]
            if g.get("arenaName") == WINTER_SHOWCASE_ARENA and g["gameDateTimeUTC"][5:7] == "12"}


def upcoming(sched, now):
    """Games that have not started yet, soonest first. The official schedule leaves some finished games at
    gameStatus 1 ("scheduled"), so the start time decides (2026-12-27: a Nov 21 game was shown as next)."""
    return sorted((g for g in sched if pd.Timestamp(g["date"]) > pd.Timestamp(now)), key=lambda g: g["date"])


def main():
    now = datetime.now(timezone.utc)
    S = pd.read_parquet(PROC / "snapshots.parquet")
    cur = S[S.season == CURRENT].copy()
    meta = json.loads((ART / "meta.json").read_text())
    sel = json.loads((CAL / "selection.json").read_text())
    final = json.loads((CAL / "final_test.json").read_text()) if (CAL / "final_test.json").exists() else None
    passed = {t for t, v in (final or {}).get("targets", {}).items() if v.get("passes")}
    GATE["passed"] = passed
    validated = "twS" in passed
    preds, viol = predict_current()
    preds["landmark"] = pd.to_datetime(preds.landmark)
    today = preds.landmark.max()

    # -------------------------------------------------------------- prediction log (append-only)
    PRED.mkdir(parents=True, exist_ok=True)
    logp = PRED / "predictions.csv"
    cols = ["generated_at", "data_date", "player_id", "model_version", "pred_type", "twS", "twS_lo", "twS_hi",
            "anyS", "anyS_lo", "anyS_hi", "debutS", "tw7", "tw30", "any7", "any30", "rank_tw", "n_pool",
            "features_hash"]
    existing = pd.read_csv(logp) if logp.exists() else pd.DataFrame(columns=cols)
    last_val = {}
    if len(existing):
        e2 = existing.sort_values("generated_at")
        for rr in e2.itertuples():
            last_val[(str(rr.data_date), int(rr.player_id))] = (rr.pred_type, rr.twS, rr.anyS)
    live_dates = set(existing[existing.pred_type == "live"].data_date.astype(str)) if len(existing) else set()
    first_live = min(live_dates) if live_dates else None
    preds["rank_tw"] = preds.groupby("landmark").twS.rank(ascending=False, method="min")
    preds["n_pool"] = preds.groupby("landmark").twS.transform(lambda s: s.notna().sum())
    new_rows = []
    for rr in preds.itertuples():
        dd = rr.landmark.strftime("%Y-%m-%d")
        is_today = rr.landmark == today
        ptype = "live" if (IS_PUBLISHING and is_today) else "reconstructed"
        prev = last_val.get((dd, int(rr.PLAYER_ID)))
        if prev is not None:
            same = (prev[0] == ptype and np.isclose(prev[1] if prev[1] == prev[1] else -1, round(rr.twS, 6) if rr.twS == rr.twS else -1, atol=2e-6)
                    and np.isclose(prev[2] if prev[2] == prev[2] else -1, round(rr.anyS, 6) if rr.anyS == rr.anyS else -1, atol=2e-6))
            if same or (prev[0] == "live" and ptype == "reconstructed") or (not is_today and ptype == "reconstructed"):
                continue
        new_rows.append(dict(generated_at=now.isoformat(), data_date=dd, player_id=int(rr.PLAYER_ID),
                             model_version=rr.model_version, pred_type=ptype,
                             **{k: r(getattr(rr, k, None), 6) for k in ["twS", "twS_lo", "twS_hi", "anyS", "anyS_lo", "anyS_hi", "debutS", "tw7", "tw30", "any7", "any30"]},
                             rank_tw=r(rr.rank_tw, 0), n_pool=int(rr.n_pool), features_hash=rr.features_hash))
    if new_rows:
        with open(logp, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            if not len(existing):
                w.writeheader()
            w.writerows(new_rows)
    log = pd.read_csv(logp)
    # public series: per (date, player) the latest live value if any, else the reconstructed value;
    # every row stays in the CSV (append-only)
    log["_live"] = (log.pred_type == "live").astype(int)
    log = log.sort_values(["_live", "generated_at"]).drop_duplicates(["data_date", "player_id"], keep="last")
    LAUNCH = pd.Timestamp(log[log.pred_type == "live"].data_date.min()) if (log.pred_type == "live").any() else None

    # -------------------------------------------------------------- Lee
    lee_p = preds[preds.PLAYER_ID == LEE].sort_values("landmark")
    lee_log = log[log.player_id == LEE].sort_values("data_date")
    gl_games = pd.read_parquet(PROC / "gl_games.parquet")
    lg = gl_games[(gl_games.PLAYER_ID == LEE)].sort_values("GAME_DATE")
    lg_cur = lg[lg.season == CURRENT]
    art = pickle.load(open(ART / "twS.pkl", "rb"))
    cur_lee = cur[cur.PLAYER_ID == LEE].sort_values("landmark").copy()
    for p in "GFC":
        cur_lee["pos_" + p] = cur_lee.POSITION.fillna("").str.contains(p).astype(int)

    # values shown for past dates come from the permanent log, never from a fresh recomputation
    pub = {(str(rr.data_date), int(rr.player_id)): rr for rr in log.itertuples()}

    class _V:
        def __init__(self, rr):
            self.twS = rr.twS; self.anyS = rr.anyS

    def p_at(date):
        rr = pub.get((pd.Timestamp(date).strftime("%Y-%m-%d"), LEE))
        return _V(rr) if rr is not None else None

    tg = gl_games[gl_games.season == CURRENT]
    team_names = dict(zip(tg.TEAM_ABBREVIATION, tg.TEAM_NAME))
    games = []
    for i, g in enumerate(lg_cur.to_dict("records")):
        d = pd.Timestamp(g["GAME_DATE"])
        pre, post = p_at(d), p_at(d + pd.Timedelta(days=1))
        d_tw = (post.twS - pre.twS) if (pre is not None and post is not None and pd.notna(pre.twS) and pd.notna(post.twS)) else None
        contrib = None
        if art["code"] == "M2" and pre is not None and post is not None:
            a = cur_lee[cur_lee.landmark == d]; b = cur_lee[cur_lee.landmark == d + pd.Timedelta(days=1)]
            if len(a) and len(b):
                c = m2_contrib(art["spec"], a, b)
                tot = sum(c.values())
                contrib = [dict(key=k, ko=GROUP_LABEL[k][0], en=GROUP_LABEL[k][1], logit=round(v, 4),
                                pp=round(100 * d_tw * v / tot, 2) if tot and d_tw is not None else None)
                           for k, v in sorted(c.items(), key=lambda kv: -abs(kv[1])) if abs(v) > 1e-4]
        h = headline(g, games, d_tw if validated else None, i == 0)
        fga, fta = g["FGA"], g["FTA"]
        games.append(dict(n=i + 1, date=d, game_id=g["GAME_ID"], opp=g["OPP_TEAM_ABBREVIATION"],
                          opp_name=team_names.get(g["OPP_TEAM_ABBREVIATION"], g["OPP_TEAM_ABBREVIATION"]),
                          home=bool(g["home"]), wl=g["WL"], team_pts=g["T_PTS"], opp_pts=g["OPP_PTS"],
                          game_type=g["game_type"], min=g["MIN"], pts=g["PTS"], reb=g["REB"], oreb=g["OREB"],
                          dreb=g["DREB"], ast=g["AST"], stl=g["STL"], blk=g["BLK"], tov=g["TOV"], pf=g["PF"],
                          fgm=g["FGM"], fga=fga, fg3m=g["FG3M"], fg3a=g["FG3A"], ftm=g["FTM"], fta=fta,
                          pm=g["PLUS_MINUS"], ts=r(g["PTS"] / (2 * (fga + 0.44 * fta)) if (fga + fta) else None),
                          tw_pre=r(pre.twS) if pre is not None else None, tw_post=r(post.twS) if post is not None else None,
                          any_pre=r(pre.anyS) if pre is not None else None, any_post=r(post.anyS) if post is not None else None,
                          d_tw=r(d_tw), headline_ko=h[0], headline_en=h[1], contrib=contrib,
                          pred_type="live" if (LAUNCH is not None and d + pd.Timedelta(days=1) >= LAUNCH) else "reconstructed"))
    for g in games:
        g.pop("d_tw_internal", None)

    # shot chart (official coordinates only)
    shots = []
    for st in ("Showcase", "Regular Season"):
        try:
            sd = gl("shotchartdetail", {"LeagueID": "20", "PlayerID": LEE, "Season": CURRENT, "SeasonType": st,
                                        "TeamID": 0, "GameID": "", "ContextMeasure": "FGA", "LastNGames": 0,
                                        "Month": 0, "OpponentTeamID": 0, "Period": 0, "DateFrom": "", "DateTo": "",
                                        "Outcome": "", "Location": "", "SeasonSegment": "", "VsConference": "",
                                        "VsDivision": "", "PlayerPosition": "", "RookieYear": "", "GameSegment": ""},
                    "shots", f"lee_{CURRENT}_{st.replace(' ', '')}", refresh=True)
            for s in rows(sd):
                shots.append(dict(g=s["GAME_ID"], x=s["LOC_X"], y=s["LOC_Y"], m=s["SHOT_MADE_FLAG"],
                                  t=s["SHOT_TYPE"][:1], z=s["SHOT_ZONE_BASIC"], d=s["SHOT_DISTANCE"]))
        except Exception as e:
            print("shots", st, e)
    for g in games:
        g["shots"] = [s for s in shots if s["g"] == g["game_id"]]
    try:
        ws = winter_showcase_ids(gl("scheduleleaguev2", {"LeagueID": "20", "Season": CURRENT}, "schedule", f"gl_{CURRENT}", refresh=True))
    except Exception as e:  # keep the labels already published
        print("winter showcase labels", e)
        old = WEB / "lee-games.json"
        ws = {x["game_id"] for x in json.loads(old.read_text(encoding="utf-8"))["games"] if x.get("event") == "winter_showcase"} if old.exists() else set()
    for g in games:
        g["event"] = "winter_showcase" if g["game_id"] in ws else None
    jdump("lee-games.json", dict(season=CURRENT, games=games))

    # probability history
    hist = []
    for rr in lee_log.itertuples():
        hist.append(dict(date=rr.data_date, type=rr.pred_type, version=rr.model_version, twS=r(rr.twS),
                         lo=r(rr.twS_lo), hi=r(rr.twS_hi), anyS=r(rr.anyS), any_lo=r(rr.anyS_lo), any_hi=r(rr.anyS_hi),
                         rank=r(rr.rank_tw, 0), pool=int(rr.n_pool)))
    cal = pd.read_parquet(PROC / "calendar.parquet").set_index("season")
    events = [dict(date=lg_cur.GAME_DATE.min(), ko="시즌 첫 경기", en="Season opener")] if len(lg_cur) else []
    if len(lg_cur):
        best = lg_cur.sort_values(["PTS", "GAME_DATE"], ascending=[False, True]).iloc[0]
        events.append(dict(date=best.GAME_DATE, ko=f"시즌 최고 {int(best.PTS)}득점", en=f"Season-high {int(best.PTS)} pts"))
        b3 = lg_cur.sort_values(["FG3M", "GAME_DATE"], ascending=[False, True]).iloc[0]
        events.append(dict(date=b3.GAME_DATE, ko=f"시즌 최다 3점 {int(b3.FG3M)}개", en=f"Season-high {int(b3.FG3M)} threes"))
    mv = pd.read_parquet(PROC / "movement.parquet")
    por = mv[(mv.TEAM_SLUG == "blazers") & (mv.date >= pd.Timestamp("2026-07-01"))]
    for e in por[por.event.isin(["sign_two_way", "convert", "waive"])].itertuples():
        if e.date >= pd.Timestamp(f"{CURRENT[:4]}-11-01"):
            events.append(dict(date=e.date, ko="포틀랜드 계약 변동", en="Portland roster move", detail=e.TRANSACTION_DESCRIPTION))
    key_dates = [dict(date=pd.Timestamp(REGIME[CURRENT]["deadline"]), ko="투웨이 계약 마감(3월 4일)", en="Two-way signing deadline (Mar 4)")]
    jdump("lee-probability.json", dict(history=hist, events=events, key_dates=key_dates,
                                       launch=LAUNCH, note_types={"reconstructed": "출시 전 과거 데이터 기반 재현값",
                                                                  "live": "공개 당시 예측값"}))

    # -------------------------------------------------------------- league pool & board
    latest = preds[preds.landmark == today].copy()
    d7 = (today - pd.Timedelta(days=7)).strftime("%Y-%m-%d")
    prev7 = log[log.data_date.astype(str) == d7][["player_id", "twS", "anyS"]].rename(columns={"player_id": "PLAYER_ID", "twS": "tw_prev", "anyS": "any_prev"})
    latest = latest.merge(prev7, on="PLAYER_ID", how="left")
    snap_t = cur[cur.landmark == today].set_index("PLAYER_ID")
    board = []
    for rr in latest.sort_values("anyS", ascending=False).itertuples():
        s = snap_t.loc[rr.PLAYER_ID] if rr.PLAYER_ID in snap_t.index else None
        board.append(dict(id=int(rr.PLAYER_ID), name=rr.name, team=rr.team,
                          age=r(s.age, 1) if s is not None else None, pos=(s.POSITION if s is not None else None),
                          ht=r(s.height_in, 0) if s is not None else None, gp=int(rr.GP),
                          pts36=r(s.pts36, 1) if s is not None else None, ts=r(s.ts, 3) if s is not None else None,
                          fg3=r(s.fg3_raw, 3) if s is not None else None, fg3a36=r(s.fg3a36, 1) if s is not None else None,
                          drafted=int(s.drafted) if s is not None and pd.notna(s.drafted) else None,
                          nba_g=int(rr.nba_games_prior), tw_eligible=int(rr.twoway_eligible_approx),
                          twS=r(rr.twS), twS_lo=r(getattr(rr, "twS_lo", None)), twS_hi=r(getattr(rr, "twS_hi", None)),
                          anyS=r(rr.anyS), debutS=r(rr.debutS), tw30=r(rr.tw30), any30=r(rr.any30),
                          d_tw=r(rr.twS - rr.tw_prev) if pd.notna(rr.tw_prev) and pd.notna(rr.twS) else None,
                          d_any=r(rr.anyS - rr.any_prev) if pd.notna(rr.any_prev) else None))
    tw_rank = latest.twS.rank(ascending=False, method="min")
    any_rank = latest.anyS.rank(ascending=False, method="min")
    latest["tw_rank"] = tw_rank; latest["any_rank"] = any_rank
    # signed this season (G League players who got a new NBA contract)
    sig = pd.read_parquet(PROC / "signing_events.parquet")
    glc = set(gl_games[gl_games.season == CURRENT].PLAYER_ID)
    sg = sig[sig.new & (sig.season == CURRENT) & sig.PLAYER_ID.isin(glc) & (sig.date >= cal.loc[CURRENT, "gl_first"])]
    names = gl_games.drop_duplicates("PLAYER_ID").set_index("PLAYER_ID").PLAYER_NAME
    # what happened after the signing (movement rows dated after it), and whether he played in the G League before it
    mvt = pd.read_parquet(PROC / "movement.parquet")
    trk_ids = set(pd.read_parquet(PROC / "contract_spells.parquet").query("kind == 'tracker_two_way'").PLAYER_ID)
    on_board = set(latest[latest.anyS.notna()].PLAYER_ID)
    def after_status(e):
        later = mvt[(mvt.PLAYER_ID == e.PLAYER_ID) & (mvt.date > e.date)].sort_values("date")
        waived = later[later.event == "waive"]
        if e.PLAYER_ID in on_board:
            return "waived_back_in_gl" if len(waived) else "unsigned_in_gl"
        if len(waived):
            return "waived"
        if e.PLAYER_ID in trk_ids:
            return "two_way_active"
        if e.event == "sign_ten_day" and (today - e.date).days > 10:
            return "ten_day_expired_unknown"
        return "active_no_later_record"
    gl_first_game = gl_games[gl_games.season == CURRENT].groupby("PLAYER_ID").GAME_DATE.min()
    signed = [dict(id=int(e.PLAYER_ID), name=names.get(e.PLAYER_ID, e.PLAYER_SLUG), date=e.date, type=e.event,
                   desc=e.TRANSACTION_DESCRIPTION, status=after_status(e),
                   gl_before=bool(e.PLAYER_ID in gl_first_game.index and gl_first_game[e.PLAYER_ID] < e.date),
                   last_pub=r(log[(log.player_id == e.PLAYER_ID) & (log.data_date < e.date.strftime("%Y-%m-%d"))].sort_values("data_date").twS.iloc[-1])
                   if len(log[(log.player_id == e.PLAYER_ID) & (log.data_date < e.date.strftime("%Y-%m-%d"))]) else None)
              for e in sg.sort_values("date", ascending=False).itertuples()]
    jdump("callup-board.json", dict(date=today, players=board, signed=signed,
                                    n_pool=int(latest.anyS.notna().sum()), n_tw_pool=int(latest.twS.notna().sum())))

    # -------------------------------------------------------------- Lee competitiveness (percentiles)
    allp = cur[(cur.landmark == today)].copy()
    lee_s = allp[allp.PLAYER_ID == LEE].iloc[0]
    metrics_def = [("pts36", "36분당 득점", "Points per 36", False, "MIN", 60), ("fg3_raw", "3점슛 성공률", "3P%", False, "FG3A", 15),
                   ("fg3a36", "36분당 3점 시도", "3PA per 36", False, "MIN", 60), ("ts", "TS%", "TS%", False, "MIN", 60),
                   ("usg", "USG%", "USG%", False, "MIN", 60), ("reb36", "36분당 리바운드", "Rebounds per 36", False, "MIN", 60),
                   ("ast36", "36분당 어시스트", "Assists per 36", False, "MIN", 60), ("tov36", "36분당 턴오버(낮을수록 좋음)", "Turnovers per 36 (lower is better)", True, "MIN", 60),
                   ("stl36", "36분당 스틸", "Steals per 36", False, "MIN", 60), ("blk36", "36분당 블록", "Blocks per 36", False, "MIN", 60),
                   ("plus_minus36", "36분당 득실 마진", "Plus-minus per 36", False, "MIN", 60)]
    pos_key = str(lee_s.POSITION or "").split("-")[0]
    comp = []
    for k, ko, en, inv, basis, thr in metrics_def:
        pool = allp[(allp[basis] >= thr) & allp[k].notna()]
        posp = pool[pool.POSITION.fillna("").str.contains(pos_key)] if pos_key else pool
        def pct(p):
            if not len(p) or pd.isna(lee_s[k]):
                return None
            v = (p[k] < lee_s[k]).mean() + 0.5 * (p[k] == lee_s[k]).mean()
            return round(100 * ((1 - v) if inv else v), 1)
        comp.append(dict(key=k, ko=ko, en=en, value=r(lee_s[k], 3), pct_all=pct(pool), n_all=int(len(pool)),
                         pct_pos=pct(posp), n_pos=int(len(posp)), min_basis=basis, min_value=thr,
                         qualified=bool(lee_s[basis] >= thr)))
    # THE EDGE: real distributions (qualified players only) and the 3PT scatter
    is_g = lambda pos: bool(pos) and ("G" in str(pos))
    edge_def = [("fg3_raw", "3점슛 성공률", "3P%", False, "FG3A", 15, "pct"), ("fg3a36", "3점슛 시도(36분당)", "3PA per 36", False, "MIN", 60, "n1"),
                ("ts", "슈팅 효율 TS%", "True shooting", False, "MIN", 60, "pct"), ("pts36", "득점(36분당)", "Points per 36", False, "MIN", 60, "n1"),
                ("reb36", "리바운드(36분당)", "Rebounds per 36", False, "MIN", 60, "n1"), ("ast36", "어시스트(36분당)", "Assists per 36", False, "MIN", 60, "n1"),
                ("tov36", "턴오버(36분당, 적을수록 좋음)", "Turnovers per 36 (fewer is better)", True, "MIN", 60, "n1"),
                ("mpg", "출전 시간(경기당 분)", "Minutes per game", False, "MIN", 60, "n1")]
    edge = []
    for k, ko, en, inv, basis, thr, fmt in edge_def:
        pool = allp[(allp[basis] >= thr) & allp[k].notna()]
        edge.append(dict(key=k, ko=ko, en=en, lower_better=inv, fmt=fmt, min_basis=basis, min_value=thr,
                         lee=r(lee_s[k], 4), qualified=bool(lee_s[basis] >= thr),
                         values=[r(v, 4) for v in pool[k]], guard=[int(is_g(x)) for x in pool.POSITION]))
    sc = allp[(allp.FG3A >= 15) & (allp.MIN >= 60)]
    scatter = [dict(id=int(x.PLAYER_ID), name=x.name, team=x.team, x=r(x.fg3a36, 2), y=r(x.fg3_raw, 3), m=int(x.FG3M), a=int(x.FG3A),
                    gp=int(x.GP), pts36=r(x.pts36, 1), g=int(is_g(x.POSITION))) for x in sc.itertuples()]
    edge_meta = dict(date=today, lee_position=str(lee_s.POSITION), guard_rule="position in the official G League player index contains G (G, Guard, G-F, F-G)",
                     scatter_min="FG3A >= 15 and MIN >= 60", n_scatter=len(scatter))
    lee_now = latest[latest.PLAYER_ID == LEE]
    # -------------------------------------------------------------- comparables
    hist_rows = S[(S.at_risk == 1) & (S.observed == 1) & (S.GP >= 3)].copy()
    dss = int(lee_s.days_since_start)
    hist_rows["dd"] = (hist_rows.days_since_start - dss).abs()
    hist_rows = hist_rows.sort_values("dd").groupby(["PLAYER_ID", "season"]).head(1)
    hist_rows = hist_rows[hist_rows.dd <= 10]
    feats = ["age", "height_in", "mpg", "pts36", "fg3_eb", "fg3a36", "ts", "usg", "reb36", "ast36", "stl36", "blk36",
             "nba_games_prior", "gl_seasons_prior"]
    Z = hist_rows[feats].astype(float)
    mu, sd = Z.mean(), Z.std().replace(0, 1)
    zl = ((lee_s[feats].astype(float) - mu) / sd).fillna(0)
    zz = ((Z - mu) / sd).fillna(0)
    hist_rows["dist"] = np.sqrt(((zz - zl) ** 2).sum(1))
    top = hist_rows.sort_values("dist").head(50)
    nba = pd.read_parquet(PROC / "nba_games.parquet")
    nba = nba[nba.game_type == "regular"]
    comps = []
    for c in top.itertuples():
        after = nba[(nba.PLAYER_ID == c.PLAYER_ID) & (nba.GAME_DATE >= c.landmark)]
        comps.append(dict(id=int(c.PLAYER_ID), name=c.name, season=c.season, team=c.team, age=r(c.age, 1),
                          ht=r(c.height_in, 0), pos=c.POSITION, gp=int(c.GP), pts36=r(c.pts36, 1), fg3=r(c.fg3_raw, 3),
                          fg3a36=r(c.fg3a36, 1), ts=r(c.ts, 3), usg=r(c.usg, 3), dist=r(c.dist, 3),
                          twS=int(c.twS), anyS=int(c.anyS),
                          days_to_contract=int((c.any_date - c.landmark).days) if pd.notna(c.any_date) else None,
                          nba_games_after=int(len(after)), nba_seasons_after=int(after.season.nunique()),
                          settled=bool(len(after) >= 82)))
    jdump("comparable-players.json", dict(as_of_days=dss, method="표준화 유클리드 거리(14개 변수), 같은 시즌 경과일 ±10일",
                                          features=feats, players=comps,
                                          pool=int(len(hist_rows))))
    # -------------------------------------------------------------- NBA two-way market
    tw = pd.read_csv(PROC / "twoway_tracker.csv")
    from pipeline.cleaners.build_db import norm_name
    # two-way signings and conversions TO a two-way contract (Exhibit 10 -> two-way): both start a two-way deal
    mvn = mv[(mv.event == "sign_two_way") | ((mv.event == "convert") & mv.TRANSACTION_DESCRIPTION.str.contains("to a Two-Way", case=False, na=False))].sort_values("date").copy()
    mvn["nk"] = mvn.PLAYER_SLUG.fillna("").str.replace("-", " ").map(norm_name)
    lastsign = mvn.groupby("nk").tail(1).set_index("nk")
    teams = {}
    for t in tw.itertuples():
        nk = norm_name(t.name)
        ls = lastsign.loc[nk] if nk in lastsign.index else None
        teams.setdefault(t.nba_team, dict(team=t.nba_team, gl_team=t.gl_team, players=[]))
        teams[t.nba_team]["players"].append(dict(name=t.name, id=int(ls.PLAYER_ID) if ls is not None else None,
                                                 signed=ls.date if ls is not None else None))
    recent = mv[(mv.date >= today - pd.Timedelta(days=30)) & mv.event.isin(["sign_two_way", "convert", "waive", "sign_ten_day", "sign_standard", "sign_rest_of_season"])]
    slug2team = {}
    for e in mv.dropna(subset=["TEAM_SLUG"]).itertuples():
        pass
    out_teams = []
    for tname, tv in sorted(teams.items()):
        slug = tname.split()[-1].lower()
        rec = recent[recent.TEAM_SLUG.fillna("").str.contains(slug[:5])]
        cnt = len(tv["players"])
        for p in tv["players"]:
            p["status"] = "new" if p["signed"] is not None and pd.Timestamp(p["signed"]) >= today - pd.Timedelta(days=30) else "active"
        out_teams.append(dict(team=tname, gl_team=tv["gl_team"], players=tv["players"],
                              open=max(0, REGIME[CURRENT]["slots"] - cnt), slots=REGIME[CURRENT]["slots"],
                              recent=[dict(date=e.date, desc=e.TRANSACTION_DESCRIPTION, event=e.event) for e in rec.sort_values("date", ascending=False).itertuples()][:6],
                              highlight="Portland" in tname))
    jdump("nba-rosters.json", dict(date=today, slots_per_team=REGIME[CURRENT]["slots"], total_slots=30 * REGIME[CURRENT]["slots"],
                                   filled=int(len(tw)), teams=out_teams,
                                   source="https://gleague.nba.com/twowayplayers"))
    # -------------------------------------------------------------- latest / profile / model report / status
    sched = []
    try:
        sd = gl("scheduleleaguev2", {"LeagueID": "20", "Season": CURRENT}, "schedule", f"gl_{CURRENT}", refresh=True)
        for x in sd["leagueSchedule"]["gameDates"]:
            for g in x["games"]:
                if "RCR" in (g["homeTeam"]["teamTricode"], g["awayTeam"]["teamTricode"]) and g["gameStatus"] == 1:
                    sched.append(dict(date=g["gameDateTimeUTC"], home=g["homeTeam"]["teamTricode"], away=g["awayTeam"]["teamTricode"],
                                      home_name=f'{g["homeTeam"]["teamCity"]} {g["homeTeam"]["teamName"]}',
                                      away_name=f'{g["awayTeam"]["teamCity"]} {g["awayTeam"]["teamName"]}'))
    except Exception as e:
        print("schedule", e)
    sched = upcoming(sched, now)
    lp = lee_now.iloc[0] if len(lee_now) else None
    prev_pub = lee_log[lee_log.data_date < today.strftime("%Y-%m-%d")]
    latest_json = dict(updated_at=now.isoformat(), data_date=today, last_game=games[-1]["date"] if games else None,
                       model=dict(version=meta["version"], status="validated" if validated else "validating",
                                  fitted_at=meta["fitted_at"], train_seasons=meta["train_seasons"], selection=sel),
                       lee=None if lp is None else dict(
                           twS=r(lp.twS), twS_lo=r(lp.get("twS_lo")), twS_hi=r(lp.get("twS_hi")), anyS=r(lp.anyS),
                           anyS_lo=r(lp.get("anyS_lo")), anyS_hi=r(lp.get("anyS_hi")), debutS=r(lp.debutS),
                           tw7=r(lp.tw7), tw30=r(lp.tw30), any7=r(lp.any7), any30=r(lp.any30),
                           rank_tw=int(lp.tw_rank) if pd.notna(lp.tw_rank) else None, n_tw=int(latest.twS.notna().sum()),
                           rank_any=int(lp.any_rank), n_any=int(latest.anyS.notna().sum()),
                           prev_twS=r(prev_pub.twS.iloc[-1]) if len(prev_pub) else None,
                           prev_date=prev_pub.data_date.iloc[-1] if len(prev_pub) else None,
                           days_to_deadline=int((pd.Timestamp(REGIME[CURRENT]["deadline"]) - today).days)),
                       next_games=sched[:5], consistency_violations=viol, phase="THE CHASE")
    jdump("latest.json", latest_json)
    # Explain the exact frozen M2 prediction, not a heuristic score or a historical base rate.
    # The reference is the fitted intercept (all standardized design columns = 0).
    # Any monotonic post-processing is displayed separately.
    explanation = dict(data_date=today, model_version=meta["version"], status="unavailable")
    row = cur_lee[cur_lee.landmark == today]
    if validated and art["code"] == "M2" and len(row) == 1 and lp is not None and pd.notna(lp.twS):
        m = art["spec"][1]
        X, _ = T.design(row, m["med"])
        Z = m["sc"].transform(X)[0]
        weights = m["m"].coef_[0]
        intercept = float(m["m"].intercept_[0])
        columns = list(X.columns)
        if columns != m["cols"]:
            raise ValueError("Explanation feature order differs from frozen model")
        terms = Z * weights
        logit = intercept + float(terms.sum())
        raw_p = float(m["m"].predict_proba(Z.reshape(1, -1))[0, 1])
        reconstructed_p = float(1 / (1 + np.exp(-np.clip(logit, -700, 700))))
        if not np.isclose(raw_p, reconstructed_p, rtol=0, atol=1e-10):
            raise ValueError("Explanation does not reproduce the frozen model")
        grouped = {k: 0.0 for k in GROUP_LABEL}
        details = []
        for i, col in enumerate(columns):
            group = "interaction" if "*" in col else next((k for k, names in GROUPS.items() if col in names), "profile")
            grouped[group] += float(terms[i])
            raw = row.iloc[0].get(col)
            details.append(dict(feature=col, group=group, raw=r(raw, 10), prepared=r(X.iloc[0, i], 10),
                                training_mean=float(m["sc"].mean_[i]), training_scale=float(m["sc"].scale_[i]),
                                standardized=float(Z[i]), coefficient=float(weights[i]), logit_contribution=float(terms[i])))
        explanation.update(status="available", model="L2 logistic regression", player_id=LEE,
                           intercept=intercept, reference_probability=float(1 / (1 + np.exp(-intercept))),
                           logit=logit, raw_probability=raw_p, published_probability=float(lp.twS),
                           consistency_adjustment=float(lp.twS)-raw_p, features_hash=str(lp.features_hash),
                           groups=[dict(key=k, ko=GROUP_LABEL[k][0], en=GROUP_LABEL[k][1], logit=float(v))
                                   for k, v in sorted(grouped.items(), key=lambda kv: -abs(kv[1]))],
                           features=details)
    jdump("why-probability.json", explanation)
    season_tbl = []
    for (season, team), g in lg.groupby(["season", "TEAM_ABBREVIATION"]):
        season_tbl.append(dict(season=season, team=team, team_name=g.TEAM_NAME.iloc[0], gp=int(len(g)), min=r(g.MIN.mean(), 1),
                               pts=r(g.PTS.mean(), 1), reb=r(g.REB.mean(), 1), ast=r(g.AST.mean(), 1),
                               fg=r(g.FGM.sum() / g.FGA.sum(), 3), fg3=r(g.FG3M.sum() / max(g.FG3A.sum(), 1), 3),
                               fg3a=r(g.FG3A.mean(), 1), ft=r(g.FTM.sum() / max(g.FTA.sum(), 1), 3),
                               ts=r(g.PTS.sum() / (2 * (g.FGA.sum() + 0.44 * g.FTA.sum())), 3)))
    timeline = json.loads((ROOT / "data" / "reference" / "lee_timeline.json").read_text(encoding="utf-8"))
    jdump("lee-profile.json", dict(id=LEE, name_ko="이현중", name_en="Hyunjung Lee", birthdate="2000-10-23",
                                   height="6-7 (201cm)", weight="210 lb (95kg)", position="G/F", college="Davidson",
                                   country="South Korea", draft="2022 미지명", team="Rip City Remix",
                                   status=dict(ko="NBA 계약 없음 — G리그 계약 선수는 30개 NBA 구단 누구와도 계약 가능",
                                               en="No NBA contract — any of the 30 NBA teams can sign a G League player",
                                               source="cbaguide.com: G League Contracts ... contain no exclusivity and any NBA Team can sign"),
                                   seasons=season_tbl, competitiveness=comp, pos_group=pos_key, timeline=timeline,
                                   edge=edge, scatter=scatter, edge_meta=edge_meta))
    rep = dict(dev=pd.read_csv(CAL / "dev_summary.csv").to_dict("records"), selection=sel, final=final,
               research=json.loads((PROC / "research.json").read_text(encoding="utf-8")),
               population=json.loads((PROC / "population.json").read_text(encoding="utf-8")) if (PROC / "population.json").exists() else None,
               coefficients=coef_table(art) if art["code"] == "M2" else None, version=meta["version"])
    jdump("model-report.json", rep)
    status = dict(updated_at=now.isoformat(), data_date=today,
                  sources=[dict(name="NBA G League Stats (stats.gleague.nba.com)", use="경기 기록·팀 기록·선수 신상·슈팅 좌표·일정"),
                           dict(name="NBA 공식 선수 이동 기록 (NBA_Player_Movement.json)", use="계약·방출·전환 사건"),
                           dict(name="NBA G League 시즌별 콜업 목록 (gleague.nba.com)", use="계약 사건 대조"),
                           dict(name="NBA G League Two-Way Tracker", use="현재 투웨이 계약 현황"),
                           dict(name="대한민국농구협회 갤러리 · Wikimedia Commons · NBA G League 헤드샷", use="사진")])
    jdump("data-status.json", status)
    # DataBrew card — same shape as databrew/now/activity.json project items (+ live fields)
    jdump("databrew-card.json", dict(
        id="lee-watch", name="이현중 WATCH", description="이현중은 NBA에 얼마나 가까워졌을까?", series="watch",
        category="SPORTS", project_url="https://raspos.github.io/lee_watch/", url="https://raspos.github.io/lee_watch/",
        thumbnail="https://raspos.github.io/lee_watch/og.png", paused=False,
        story=("이현중의 NBA 도전을 매 경기 기록합니다. 2017-18시즌 이후 G리그에서 NBA 계약이 없던 선수 전원의 "
               "계약 성공·실패 기록으로 학습한 모형이 투웨이 계약 확률을 매일 계산합니다."),
        headline_ko=games[-1]["headline_ko"] if games else None,
        value=None if lp is None or not validated else r(lp.twS, 3), value_label="투웨이 계약 확률",
        status="validated" if validated else "validating", updated=today,
        stories_meta=dict(tags=["NBA", "G리그", "이현중", "스포츠 데이터"], lang=["ko", "en"])))
    print("exported", today.date(), "lee twS", None if lp is None else r(lp.twS), "viol", viol)


def coef_table(art):
    m = art["spec"][1]
    w = m["m"].coef_[0]
    cols = m["cols"]
    t = sorted(zip(cols, w), key=lambda kv: -abs(kv[1]))
    return [dict(feature=c, coef_std=round(float(v), 4)) for c, v in t]


if __name__ == "__main__":
    main()
