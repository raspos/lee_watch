"""Point-in-time landmark snapshots (player x season x landmark date).

Every feature uses only games with GAME_DATE < landmark. Outcomes look forward
from the landmark. See docs/model-protocol.md.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.features.status import (PROC, NEW_CONTRACT_KINDS, REGIME, contracted_on)

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
STEP = 7
CURRENT = "2026-27"
COUNT = ["MIN", "FGM", "FGA", "FG3M", "FG3A", "FTM", "FTA", "OREB", "DREB", "REB", "AST",
         "STL", "BLK", "TOV", "PF", "PTS", "PLUS_MINUS", "TEAM_MIN", "T_FGA", "T_FTA", "T_TOV",
         "T_OREB", "T_DREB", "OPP_OREB", "OPP_DREB", "T_FGM", "WIN"]
# empirical-Bayes priors, estimated once from 2017-18..2020-21 (always training data)
PRIOR_SEASONS = ["2017-18", "2018-19", "2019-20", "2020-21"]


def beta_prior(made: pd.Series, att: pd.Series, min_att: int):
    """Method-of-moments Beta prior for a success rate across players."""
    ok = att >= min_att
    p = made[ok] / att[ok]
    mu = (made[ok].sum() / att[ok].sum())
    var_obs = p.var()
    var_bin = (mu * (1 - mu) / att[ok]).mean()
    var_true = max(var_obs - var_bin, 1e-5)
    k = mu * (1 - mu) / var_true - 1
    return float(mu), float(max(k, 1.0))


HIST = ROOT / "data" / "historical"


def load_bio():
    """Player index + season ages. Uses frozen copies in data/historical when raw files are absent
    (GitHub Actions), and raw API files for the current season."""
    if (HIST / "bio_index.parquet").exists() and not (RAW / "index").exists():
        idx = pd.read_parquet(HIST / "bio_index.parquet")
        cur_idx = RAW / "index_current" / "gl_playerindex.json"
        if cur_idx.exists():
            rs = json.loads(cur_idx.read_text(encoding="utf-8"))["resultSets"][0]
            ci = pd.DataFrame(rs["rowSet"], columns=rs["headers"]).rename(columns={"PERSON_ID": "PLAYER_ID"})
            idx = pd.concat([idx, ci[~ci.PLAYER_ID.isin(idx.PLAYER_ID)][[c for c in idx.columns if c in ci.columns]]], ignore_index=True)
        ages = pd.read_parquet(HIST / "season_ages.parquet")
        for f in sorted((RAW / "biostats").glob("*.json")) if (RAW / "biostats").exists() else []:
            if f.name.endswith(".meta.json"):
                continue
            d = json.loads(f.read_text(encoding="utf-8")); rs = d["resultSets"][0]
            df = pd.DataFrame(rs["rowSet"], columns=rs["headers"])
            if len(df):
                df["season"] = f.stem.split("_")[0]
                ages = pd.concat([df[["PLAYER_ID", "season", "AGE", "PLAYER_HEIGHT_INCHES", "PLAYER_WEIGHT"]], ages])
        ages = ages.drop_duplicates(["PLAYER_ID", "season"])
        return _finish_bio(idx, ages)
    return _load_bio_raw()


def _load_bio_raw():
    def jl(p):
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        rs = d["resultSets"][0]
        return pd.DataFrame(rs["rowSet"], columns=rs["headers"])
    idx = jl(RAW / "index" / "gl_playerindex_hist.json")
    nidx = jl(RAW / "index" / "nba_playerindex_hist.json")
    idx = pd.concat([idx, nidx[~nidx.PERSON_ID.isin(idx.PERSON_ID)]], ignore_index=True)
    idx = idx.rename(columns={"PERSON_ID": "PLAYER_ID"})
    ages = []
    for f in sorted((RAW / "biostats").glob("*.json")):
        if f.name.endswith(".meta.json"):
            continue
        df = jl(f)
        if len(df):
            df["season"] = f.stem.split("_")[0]
            ages.append(df[["PLAYER_ID", "season", "AGE", "PLAYER_HEIGHT_INCHES", "PLAYER_WEIGHT"]])
    ages = pd.concat(ages).drop_duplicates(["PLAYER_ID", "season"])
    HIST.mkdir(parents=True, exist_ok=True)
    idx[["PLAYER_ID", "PLAYER_FIRST_NAME", "PLAYER_LAST_NAME", "HEIGHT", "WEIGHT", "POSITION", "DRAFT_NUMBER",
         "COUNTRY", "COLLEGE", "DRAFT_YEAR"]].drop_duplicates("PLAYER_ID").to_parquet(HIST / "bio_index.parquet", index=False)
    ages.to_parquet(HIST / "season_ages.parquet", index=False)
    return _finish_bio(idx, ages)


def _finish_bio(idx, ages):
    def inches(h):
        try:
            f, i = str(h).split("-"); return int(f) * 12 + int(i)
        except Exception:
            return np.nan
    idx["height_in"] = idx["HEIGHT"].map(inches)
    idx["weight_lb"] = pd.to_numeric(idx["WEIGHT"], errors="coerce")
    idx["pos"] = idx["POSITION"].fillna("").str[0].replace("", np.nan)
    idx["draft_pick"] = pd.to_numeric(idx["DRAFT_NUMBER"], errors="coerce")
    idx["drafted"] = idx["draft_pick"].notna().astype(int)
    idx["intl"] = (~idx["COUNTRY"].fillna("USA").isin(["USA", "United States"])).astype(int)
    bio = idx[["PLAYER_ID", "PLAYER_FIRST_NAME", "PLAYER_LAST_NAME", "height_in", "weight_lb",
               "pos", "POSITION", "draft_pick", "drafted", "intl", "COUNTRY", "COLLEGE",
               "DRAFT_YEAR"]].drop_duplicates("PLAYER_ID")
    births = None
    bp = PROC / "bios.parquet" if (PROC / "bios.parquet").exists() else HIST / "bios.parquet"
    if bp.exists():
        b = pd.read_parquet(bp)
        b = b.rename(columns={"PERSON_ID": "PLAYER_ID"})
        births = b[["PLAYER_ID", "BIRTHDATE"]].dropna()
        if "POSITION" in b:
            pos = b.dropna(subset=["POSITION"]).drop_duplicates("PLAYER_ID").set_index("PLAYER_ID").POSITION
            pos = pos[pos.astype(str).str.len() > 0]
            miss = bio.POSITION.isna() | (bio.POSITION.astype(str) == "")
            bio.loc[miss, "POSITION"] = bio.loc[miss, "PLAYER_ID"].map(pos)
            bio["pos"] = bio["POSITION"].fillna("").str[0].replace("", np.nan)
    return bio, ages, births


def load_inputs():
    gl = pd.read_parquet(PROC / "gl_games.parquet")
    gl = gl[gl.game_type != "playoffs"].copy()
    gl["WIN"] = (gl.WL == "W").astype(int)
    nba = pd.read_parquet(PROC / "nba_games.parquet")
    nba = nba[nba.game_type == "regular"]
    m = pd.read_parquet(PROC / "movement.parquet")
    sp = pd.read_parquet(PROC / "contract_spells.parquet")
    cal = pd.read_parquet(PROC / "calendar.parquet").set_index("season")
    return gl, nba, m, sp, cal, load_bio()


def build():
    gl, nba, m, sp, cal, bios = load_inputs()
    S, priors = compute(gl, nba, m, sp, cal, bios)
    S.to_parquet(PROC / "snapshots.parquet", index=False)
    (PROC / "priors.json").write_text(json.dumps(priors, indent=1))
    print("snapshots", S.shape, "at-risk", S.at_risk.sum(), priors)


def compute(gl, nba, m, sp, cal, bios, landmarks=None, outcome_inputs=None, calendar_override=None, quiet=False, priors_override=None):
    """Snapshot rows. landmarks: optional {season: [Timestamp]} restricting the landmark set
    (point-in-time audit). outcome_inputs: optional (m, sp, nba, gl) used only for outcomes, so a
    date-truncated feature build can still be scored on what actually happened later.
    calendar_override: optional {season: dict(deadline=..., contract_end=...)} for features."""
    bio, ages, births = bios
    spp = {p: g for p, g in sp.groupby("PLAYER_ID")}

    # season-level aggregates for priors and previous-season features
    sea = gl.groupby(["PLAYER_ID", "season"])[COUNT].sum().reset_index()
    pr = sea[sea.season.isin(PRIOR_SEASONS)]
    if priors_override is not None:
        mu3, k3 = priors_override["fg3"]["mu"], priors_override["fg3"]["k"]
        muft, kft = priors_override["ft"]["mu"], priors_override["ft"]["k"]
    else:
        mu3, k3 = beta_prior(pr.FG3M, pr.FG3A, 50)
        muft, kft = beta_prior(pr.FTM, pr.FTA, 30)
    priors = dict(fg3=dict(mu=mu3, k=k3), ft=dict(mu=muft, k=kft))
    sea["prev_ts"] = sea.PTS / (2 * (sea.FGA + 0.44 * sea.FTA)).replace(0, np.nan)
    sea["prev_pts36"] = 36 * sea.PTS / sea.MIN.replace(0, np.nan)
    sea["prev_min"] = sea.MIN
    seasons_sorted = sorted(cal.index)
    nxt = {s: seasons_sorted[i + 1] for i, s in enumerate(seasons_sorted[:-1])}
    prev = sea[["PLAYER_ID", "season", "prev_ts", "prev_pts36", "prev_min"]].copy()
    prev["season"] = prev.season.map(nxt)
    prev = prev.dropna(subset=["season"])

    # NBA career before date: cumulative NBA regular-season games
    nba_dates = {p: np.sort(g.GAME_DATE.values) for p, g in nba.groupby("PLAYER_ID")}
    nba_seasons = nba.groupby("PLAYER_ID").season.apply(lambda s: sorted(set(s))).to_dict()
    gl_seasons = gl.groupby("PLAYER_ID").season.apply(lambda s: sorted(set(s))).to_dict()

    # new-contract events (signing by a player not under contract the day before)
    om, osp, onba, ogl = outcome_inputs if outcome_inputs is not None else (m, sp, nba, gl)
    ospp = spp if outcome_inputs is None else {p: g for p, g in osp.groupby("PLAYER_ID")}
    sig = om[om.event.isin(NEW_CONTRACT_KINDS) & ~om.resign].copy()
    sig = sig.sort_values("date")
    sig["pre"] = [contracted_on(ospp, int(p), d - pd.Timedelta(days=1)) for p, d in zip(sig.PLAYER_ID, sig.date)]
    sig["new"] = sig["pre"].isna() | sig["pre"].eq("sign_ten_day") & sig.event.ne("sign_ten_day")
    if outcome_inputs is None and landmarks is None:
        sig.to_parquet(PROC / "signing_events.parquet", index=False)
    ev_tw = {p: np.sort(g.date.values) for p, g in sig[sig.new & (sig.event == "sign_two_way")].groupby("PLAYER_ID")}
    ev_any = {p: np.sort(g.date.values) for p, g in sig[sig.new].groupby("PLAYER_ID")}

    out = []
    for season in seasons_sorted:
        c = cal.loc[season]
        g = gl[gl.season == season].sort_values(["PLAYER_ID", "GAME_DATE"])
        start = c.gl_first
        contract_end = c.nba_last if season != "2019-20" else pd.Timestamp("2020-03-11")
        if season == "2026-27":
            contract_end = pd.Timestamp("2027-04-11")  # provisional; outcome not yet observed
        deadline = c.twoway_deadline if season != "2026-27" else pd.Timestamp(REGIME[season]["deadline"])
        last_data = g.GAME_DATE.max()
        lms = list(pd.date_range(start + pd.Timedelta(days=STEP), min(contract_end, last_data + pd.Timedelta(days=1)), freq=f"{STEP}D"))
        if season == CURRENT:
            # live season: one landmark per day so every game gets a before/after value
            today = pd.Timestamp(os.environ.get("LEE_WATCH_TODAY") or pd.Timestamp.now(tz="America/New_York").date())
            lms = list(pd.date_range(start + pd.Timedelta(days=1), max(today, last_data + pd.Timedelta(days=1)), freq="D"))
        feat_deadline, feat_end = deadline, contract_end
        if calendar_override and season in calendar_override:
            feat_deadline = calendar_override[season].get("deadline", deadline)
            feat_end = calendar_override[season].get("contract_end", contract_end)
        if landmarks is not None:
            lms = [L for L in landmarks.get(season, [])]
            if not lms:
                continue
        # league-wide active two-way contracts by date
        tw_sp = sp[sp.kind.str.startswith("sign_two_way") & ~sp.kind.str.contains("converted")]
        csum = g.copy()
        for col in COUNT:
            csum["c_" + col] = csum.groupby("PLAYER_ID")[col].cumsum()
        csum["c_GP"] = csum.groupby("PLAYER_ID").cumcount() + 1
        csum["c_PTS2"] = csum.groupby("PLAYER_ID")["PTS"].transform(lambda s: (s ** 2).cumsum())
        csum["c_MIN2"] = csum.groupby("PLAYER_ID")["MIN"].transform(lambda s: (s ** 2).cumsum())
        for L in sorted(set(lms)):
            past = csum[csum.GAME_DATE < L]
            if past.empty:
                continue
            last = past.groupby("PLAYER_ID").tail(1).set_index("PLAYER_ID")
            last5 = past.groupby("PLAYER_ID").tail(5).groupby("PLAYER_ID")[COUNT].sum()
            agg = pd.DataFrame({k: last["c_" + k] for k in COUNT})
            agg["GP"] = last["c_GP"]; agg["PTS2"] = last["c_PTS2"]
            agg["last_game"] = last["GAME_DATE"]; agg["team"] = last["TEAM_ABBREVIATION"]
            agg["team_id"] = last["TEAM_ID"]; agg["name"] = last["PLAYER_NAME"]
            agg = agg.join(last5.add_prefix("l5_"))
            agg["season"] = season; agg["landmark"] = L
            active_tw = ((tw_sp.start <= L) & (tw_sp.end >= L)).sum()
            n_teams = 30
            agg["open_slots"] = n_teams * REGIME[season]["slots"] - active_tw
            agg["days_since_start"] = (L - start).days
            agg["days_to_deadline"] = (feat_deadline - L).days
            agg["days_to_end"] = (feat_end - L).days
            agg["contract_status"] = [contracted_on(spp, int(p), L) for p in agg.index]
            out.append(agg.reset_index())
        if not quiet:
            print(season, len(out), flush=True)
    S = pd.concat(out, ignore_index=True)

    # derived rates
    mn = S.MIN.replace(0, np.nan)
    for k in ["PTS", "REB", "OREB", "DREB", "AST", "STL", "BLK", "TOV", "PF", "FG3A", "FTA", "PLUS_MINUS"]:
        S[k.lower() + "36"] = 36 * S[k] / mn
    S["mpg"] = S.MIN / S.GP
    S["ts"] = S.PTS / (2 * (S.FGA + 0.44 * S.FTA)).replace(0, np.nan)
    S["efg"] = (S.FGM + 0.5 * S.FG3M) / S.FGA.replace(0, np.nan)
    S["usg"] = ((S.FGA + 0.44 * S.FTA + S.TOV) * (S.TEAM_MIN / 5)) / (mn * (S.T_FGA + 0.44 * S.T_FTA + S.T_TOV)).replace(0, np.nan)
    S["orb_pct"] = S.OREB * (S.TEAM_MIN / 5) / (mn * (S.T_OREB + S.OPP_DREB)).replace(0, np.nan)
    S["drb_pct"] = S.DREB * (S.TEAM_MIN / 5) / (mn * (S.T_DREB + S.OPP_OREB)).replace(0, np.nan)
    S["ast_pct"] = S.AST / ((S.MIN / (S.TEAM_MIN / 5)) * S.T_FGM - S.FGM).replace(0, np.nan)
    S["ast_to"] = S.AST / S.TOV.replace(0, np.nan)
    S["fg3_rate"] = S.FG3A / S.FGA.replace(0, np.nan)
    S["fg3_eb"] = (S.FG3M + mu3 * k3) / (S.FG3A + k3)
    S["ft_eb"] = (S.FTM + muft * kft) / (S.FTA + kft)
    S["fg3_raw"] = S.FG3M / S.FG3A.replace(0, np.nan)
    S["pts_sd"] = np.sqrt(np.maximum(S.PTS2 / S.GP - (S.PTS / S.GP) ** 2, 0))
    S["win_pct"] = S.WIN / S.GP
    l5m = S.l5_MIN.replace(0, np.nan)
    S["l5_pts36"] = 36 * S.l5_PTS / l5m
    S["l5_ts"] = S.l5_PTS / (2 * (S.l5_FGA + 0.44 * S.l5_FTA)).replace(0, np.nan)
    S["l5_mpg"] = S.l5_MIN / np.minimum(S.GP, 5)
    S["trend_pts36"] = S.l5_pts36 - S.pts36
    S["trend_ts"] = S.l5_ts - S.ts
    S["trend_mpg"] = S.l5_mpg - S.mpg
    S["days_since_last_game"] = (S.landmark - S.last_game).dt.days

    # bio
    S = S.merge(bio, on="PLAYER_ID", how="left")
    S = S.merge(ages, on=["PLAYER_ID", "season"], how="left")
    feb1 = pd.to_datetime(S.season.str[:4].astype(int).add(1).astype(str) + "-02-01")
    S["age"] = S.AGE + (S.landmark - feb1).dt.days / 365.25
    S["age_basis"] = np.where(S.AGE.notna(), "season_age", "missing")
    if births is not None and len(births):
        S = S.merge(births, on="PLAYER_ID", how="left")
        has = S.BIRTHDATE.notna()
        S.loc[has, "age"] = (S.loc[has, "landmark"] - S.loc[has, "BIRTHDATE"]).dt.days / 365.25
        S.loc[has, "age_basis"] = "birthdate"
    S["height_in"] = S.height_in.fillna(S.PLAYER_HEIGHT_INCHES)
    S["draft_pick"] = S.draft_pick.fillna(61)
    S = S.merge(prev, on=["PLAYER_ID", "season"], how="left")
    S["has_prev_gl"] = S.prev_min.notna().astype(int)

    nba_g, nba_s, gl_s, debuted = [], [], [], []
    for p, L, season in zip(S.PLAYER_ID, S.landmark, S.season):
        d = nba_dates.get(p)
        nba_g.append(int(np.searchsorted(d, np.datetime64(L))) if d is not None else 0)
        nba_s.append(sum(1 for s in nba_seasons.get(p, []) if s < season))
        gl_s.append(sum(1 for s in gl_seasons.get(p, []) if s < season))
    S["nba_games_prior"] = nba_g
    S["nba_seasons_prior"] = nba_s
    S["gl_seasons_prior"] = gl_s
    S["twoway_eligible_approx"] = (S.nba_seasons_prior <= 3).astype(int)
    S["slots3"] = (S.season >= "2023-24").astype(int)
    S["covid_hardship"] = (S.season == "2021-22").astype(int)
    S["bubble"] = (S.season == "2020-21").astype(int)

    # outcomes
    def first_after(arr, L, end):
        if arr is None:
            return pd.NaT
        a = arr[(arr >= np.datetime64(L)) & (arr <= np.datetime64(end))]
        return pd.Timestamp(a[0]) if len(a) else pd.NaT
    cal2 = cal.copy()
    cal2.loc["2019-20", "nba_last"] = pd.Timestamp("2020-03-11")
    o_nba_dates = nba_dates if outcome_inputs is None else {p: np.sort(g.GAME_DATE.values) for p, g in onba.groupby("PLAYER_ID")}
    tw_d, any_d, deb_d = [], [], []
    for p, L, season in zip(S.PLAYER_ID, S.landmark, S.season):
        ce = cal2.loc[season, "nba_last"] if season != "2026-27" else pd.Timestamp("2027-04-11")
        dl = cal2.loc[season, "twoway_deadline"] if season != "2026-27" else pd.Timestamp("2027-03-04")
        tw_d.append(first_after(ev_tw.get(p), L, dl))
        any_d.append(first_after(ev_any.get(p), L, ce))
        deb_d.append(first_after(o_nba_dates.get(p), L, ce))
    S["tw_date"] = tw_d; S["any_date"] = any_d; S["nba_game_date"] = deb_d
    for h in (7, 30):
        S[f"tw{h}"] = ((S.tw_date - S.landmark).dt.days < h).astype(int)
        S[f"any{h}"] = ((S.any_date - S.landmark).dt.days < h).astype(int)
    S["twS"] = S.tw_date.notna().astype(int)
    S["anyS"] = S.any_date.notna().astype(int)
    S["debutS"] = np.where(S.nba_games_prior == 0, S.nba_game_date.notna().astype(int), np.nan)
    S["playS"] = S.nba_game_date.notna().astype(int)
    # G League exit without contract (for competing risks): no G League game within 21 days after L
    nxt_gl = {p: np.sort(g.GAME_DATE.values) for p, g in ogl.groupby("PLAYER_ID")}
    left = []
    for p, L, ad in zip(S.PLAYER_ID, S.landmark, S.any_date):
        a = nxt_gl.get(p)
        later = a[a >= np.datetime64(L)] if a is not None else []
        nx = pd.Timestamp(later[0]) if len(later) else pd.NaT
        left.append(int((pd.isna(nx) or (nx - L).days > 21) and pd.isna(ad)))
    S["left_gl"] = left
    S["observed"] = (S.season != "2026-27").astype(int)
    S["at_risk"] = S.contract_status.isna().astype(int)
    return S, priors


if __name__ == "__main__":
    build()
