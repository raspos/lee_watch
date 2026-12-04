"""DATA LAB exports: exact explanation of the published number, model parameters, simulator
context and backtest/calibration tables. Rules: docs/datalab-protocol.md (registered before results).

Reads frozen v1.0 artifacts and the current snapshot; never refits or alters v1.0.
  python -m pipeline.publishing.datalab
Writes web/public/data/lab/*.json and web/public/data/downloads/*.
"""
from __future__ import annotations

import json
import math
import pickle
import shutil
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.models import train as T

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web" / "public" / "data"
LAB = WEB / "lab"
DL = WEB / "downloads"
ART = ROOT / "models" / "artifacts"
CAL = ROOT / "models" / "calibration"
PROC = ROOT / "data" / "processed"
LEE = 1631253
CURRENT = "2026-27"
M2_TARGETS = ["twS", "tw30", "anyS", "any30", "any7", "debutS"]

# 13 reader-facing factor groups + other (docs/datalab-protocol.md §3)
FACTORS = [
    ("scoring", "득점력", "Scoring", ["pts36", "pts_sd"]),
    ("accuracy", "슈팅 정확도", "Shooting accuracy", ["fg3_eb", "ft_eb", "efg", "ts"]),
    ("volume", "슈팅 시도량", "Shot volume", ["fg3a36", "fta36", "fg3_rate"]),
    ("offense", "공격 효율·역할", "Offensive role & efficiency", ["usg", "ast36", "ast_pct", "ast_to", "tov36", "plus_minus36", "win_pct"]),
    ("rebounding", "리바운드", "Rebounding", ["reb36", "oreb36", "dreb36", "orb_pct", "drb_pct"]),
    ("defense", "수비 관련 지표", "Defensive stats", ["stl36", "blk36", "pf36"]),
    ("minutes", "출전 시간", "Playing time", ["GP", "MIN", "mpg", "days_since_last_game"]),
    ("recent", "최근 경기력", "Recent form", ["l5_pts36", "l5_ts", "l5_mpg", "trend_pts36", "trend_ts", "trend_mpg"]),
    ("age", "나이", "Age", ["age"]),
    ("size", "신장·체중", "Height & weight", ["height_in", "weight_lb"]),
    ("career", "NBA·G리그 경력", "NBA & G League career", ["nba_games_prior", "nba_seasons_prior", "gl_seasons_prior",
                                                            "prev_ts", "prev_pts36", "has_prev_gl", "draft_pick", "drafted"]),
    ("market", "계약시장 상황", "Contract market", ["open_slots", "slots3"]),
    ("calendar", "마감까지 남은 기간", "Time left in the season", ["days_to_deadline", "days_to_end", "days_since_start"]),
    ("other", "기타(국적·포지션·시즌 구분)", "Other (nationality, position, season flags)", ["intl", "covid_hardship", "bubble", "pos_G", "pos_F", "pos_C"]),
]
FEAT_GROUP = {f: k for k, _, _, fs in FACTORS for f in fs}
assert set(FEAT_GROUP) == set(T.NUM), set(T.NUM) ^ set(FEAT_GROUP)


def sig(z):
    return 1.0 / (1.0 + np.exp(-z))


def r(x, n=6):
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) or pd.isna(x) else round(float(x), n)


def jdump(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8")


def load_art(t):
    with open(ART / f"{t}.pkl", "rb") as f:
        return pickle.load(f)


# ------------------------------------------------------------------ model parameters
def params(t):
    a = load_art(t)
    m = a["spec"][1]
    prm = m["med"]
    return dict(target=t, model="L2 logistic regression", C=float(m["C"]), features=list(T.NUM),
                interactions=[f"{x}*{y}" for x, y in T.INTERACTIONS], columns=list(m["cols"]),
                median={k: float(prm["med"][k]) for k in T.NUM}, clip_low={k: float(prm["lo"][k]) for k in T.NUM},
                clip_high={k: float(prm["hi"][k]) for k in T.NUM},
                scaler_mean=[float(v) for v in m["sc"].mean_], scaler_scale=[float(v) for v in m["sc"].scale_],
                coef=[float(v) for v in m["m"].coef_[0]], intercept=float(m["m"].intercept_[0]))


def numpy_predict(P, row: dict):
    """Exact v1.0 M2 inference without sklearn: clip -> impute -> interactions -> standardize -> logit."""
    x = {}
    for k in P["features"]:
        v = row.get(k)
        v = np.nan if v is None else float(v)
        if not np.isnan(v):
            v = min(max(v, P["clip_low"][k]), P["clip_high"][k])
        x[k] = P["median"][k] if np.isnan(v) else v
    for c in P["interactions"]:
        a, b = c.split("*"); x[c] = x[a] * x[b]
    X = np.array([x[c] for c in P["columns"]])
    Z = (X - np.array(P["scaler_mean"])) / np.array(P["scaler_scale"])
    terms = Z * np.array(P["coef"])
    z = P["intercept"] + terms.sum()
    return dict(prepared=X, standardized=Z, terms=terms, logit=float(z), p=float(sig(z)))


# ------------------------------------------------------------------ exact group Shapley
def shapley(P, terms):
    cols = P["columns"]
    keys = [k for k, *_ in FACTORS]
    gi = {k: i for i, k in enumerate(keys)}
    pm = []
    for c in cols:
        parents = c.split("*")
        mask = 0
        for p in parents:
            mask |= 1 << gi[FEAT_GROUP[p]]
        pm.append(mask)
    pm = np.array(pm)
    n = len(keys)
    masks = np.arange(1 << n)
    inc = ((masks[:, None] & pm[None, :]) == pm[None, :]).astype(float)
    logits = P["intercept"] + inc @ terms
    probs = sig(logits)
    size = np.array([bin(m).count("1") for m in masks])
    fact = [math.factorial(i) for i in range(n + 1)]
    w = np.array([fact[s] * fact[n - s - 1] / fact[n] if s < n else 0.0 for s in size])
    out = {}
    for k, i in gi.items():
        without = masks[(masks >> i) & 1 == 0]
        with_ = without | (1 << i)
        out[k] = dict(logit=float((w[without] * (logits[with_] - logits[without])).sum()),
                      prob=float((w[without] * (probs[with_] - probs[without])).sum()))
    full = logits[-1]
    assert abs(sum(v["logit"] for v in out.values()) - (full - P["intercept"])) < 1e-9
    assert abs(sum(v["prob"] for v in out.values()) - (sig(full) - sig(P["intercept"]))) < 1e-9
    return out


def wilson(k, n, z=1.96):
    if n == 0:
        return None, None
    p = k / n; d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def snap_row_dict(row):
    d = row.to_dict()
    for p in "GFC":
        d["pos_" + p] = int(p in str(row.get("POSITION") or ""))
    return d


# ------------------------------------------------------------------ main explanation
def why(S, latest, P_all):
    lee = S[(S.PLAYER_ID == LEE) & (S.season == CURRENT)].sort_values("landmark")
    lee = lee[lee.landmark <= pd.Timestamp(latest["data_date"])]
    row = lee.iloc[-1]
    if str(row.landmark.date()) != latest["data_date"]:
        raise SystemExit(f"snapshot {row.landmark.date()} does not match published data date {latest['data_date']}")
    L = row.landmark
    d = snap_row_dict(row)
    P = P_all["twS"]
    pr = numpy_predict(P, d)
    # sklearn reference (production path)
    a = load_art("twS")
    frame = lee.tail(1).copy()
    for p in "GFC":
        frame["pos_" + p] = frame.POSITION.fillna("").str.contains(p).astype(int)
    sk = float(T.m2_pred(a["spec"][1], frame)[0])
    tw30 = numpy_predict(P_all["tw30"], d)["p"]
    lj = latest.get("lee") or {}
    published = lj.get("twS")
    tw7_pub = lj.get("tw7")
    chain = max(pr["p"], tw30, tw7_pub or 0.0)
    shp = shapley(P, pr["terms"])
    feats = []
    for i, c in enumerate(P["columns"]):
        raw = d.get(c) if "*" not in c else None
        feats.append(dict(feature=c, group=FEAT_GROUP.get(c.split("*")[0]) if "*" not in c else "interaction",
                          parents=c.split("*") if "*" in c else None,
                          raw=r(raw, 8) if raw is not None and not (isinstance(raw, float) and np.isnan(raw)) else None,
                          missing=bool(raw is None or (isinstance(raw, float) and np.isnan(raw))) if "*" not in c else False,
                          clipped=bool("*" not in c and raw is not None and not pd.isna(raw) and (raw < P["clip_low"][c] or raw > P["clip_high"][c])),
                          prepared=r(pr["prepared"][i], 8), mean=r(P["scaler_mean"][i], 8), scale=r(P["scaler_scale"][i], 8),
                          z=r(pr["standardized"][i], 8), coef=r(P["coef"][i], 8), term=r(pr["terms"][i], 10)))
    pri = json.loads((PROC / "priors.json").read_text())
    eb = []
    for key, made, att, col, rawcol in (("fg3", "FG3M", "FG3A", "fg3_eb", "fg3_raw"), ("ft", "FTM", "FTA", "ft_eb", None)):
        mu, k = pri[key]["mu"], pri[key]["k"]
        m_, a_ = float(row[made]), float(row[att])
        val = (m_ + mu * k) / (a_ + k)
        assert abs(val - float(row[col])) < 1e-12
        eb.append(dict(stat=key, made=int(m_), attempts=int(a_), raw=r(m_ / a_ if a_ else None, 6), league_mean=r(mu, 6),
                       prior_strength=r(k, 3), adjusted=r(val, 6), difference=r(val - m_ / a_ if a_ else None, 6),
                       weight_on_own=r(a_ / (a_ + k), 4)))
    # lay step 1: historical observed rate at the same point of season (protocol §3)
    H = S[(S.season < CURRENT) & (S.observed == 1) & (S.at_risk == 1) & (S.twoway_eligible_approx == 1) & (S.days_to_deadline >= 0) & (S.days_to_end >= 0)]
    win = H[(H.days_since_start - row.days_since_start).abs() <= 7].sort_values("landmark").drop_duplicates(["PLAYER_ID", "season"])
    k_, n_ = int(win.twS.sum()), int(len(win))
    lo, hi = wilson(k_, n_)
    comp = []
    for f, ko, en in (("pts36", "36분당 득점", "Points per 36"), ("ts", "슈팅 효율(TS%)", "True shooting"),
                      ("fg3_eb", "3점 성공률(보정)", "3P% (adjusted)"), ("fg3a36", "36분당 3점 시도", "3PA per 36"),
                      ("reb36", "36분당 리바운드", "Rebounds per 36"), ("mpg", "경기당 출전 시간", "Minutes per game"),
                      ("age", "나이", "Age"), ("height_in", "신장(인치)", "Height (in)")):
        v = float(row[f]); s = win[f].dropna()
        comp.append(dict(feature=f, ko=ko, en=en, lee=r(v, 4), median=r(s.median(), 4), percentile=r((s < v).mean() * 100 + (s == v).mean() * 50, 1), n=int(len(s))))
    res = dict(generated_at=datetime.now(timezone.utc).isoformat(), data_date=str(L.date()), model_version=load_meta()["version"],
               features_hash=None, published_twS=published,
               reproduction=dict(numpy_raw=pr["p"], sklearn_raw=sk, abs_diff=abs(pr["p"] - sk),
                                 published=published, chain_value=chain, published_matches=(published is not None and abs(chain - published) < 5e-5),
                                 tw30_raw=tw30, tw7_published=tw7_pub,
                                 post_processing="published twS = max(twS, tw30, tw7) (monotone chain tw7 ≤ tw30 ≤ twS); "
                                                 "here twS is the binding value" if chain == pr["p"] else "a shorter-horizon value binds"),
               intercept=P["intercept"], reference_probability=float(sig(P["intercept"])), logit=pr["logit"], raw_probability=pr["p"],
               interval=dict(lo=lj.get("twS_lo"), hi=lj.get("twS_hi"), method="100 player-season bootstrap refits, 5th-95th percentile"),
               factors=[dict(key=k, ko=ko, en=en, features=fs, logit_shapley=shp[k]["logit"], prob_shapley=shp[k]["prob"],
                             logit_main=float(sum(pr["terms"][i] for i, c in enumerate(P["columns"]) if "*" not in c and FEAT_GROUP[c] == k)))
                        for k, ko, en, fs in FACTORS],
               shapley_check=dict(sum_logit=sum(v["logit"] for v in shp.values()), expected_logit=pr["logit"] - P["intercept"],
                                  sum_prob=sum(v["prob"] for v in shp.values()), expected_prob=pr["p"] - float(sig(P["intercept"]))),
               features=feats, shooting_adjustment=eb,
               lay=dict(historical=dict(rate=k_ / n_ if n_ else None, lo=lo, hi=hi, signed=k_, player_seasons=n_,
                                        window_days=[int(row.days_since_start) - 7, int(row.days_since_start) + 7],
                                        definition="eligible unsigned player-seasons at the same point of past seasons; share signing a two-way later that season"),
                        comparison=comp, model=dict(p=pr["p"], lo=lj.get("twS_lo"), hi=lj.get("twS_hi"))))
    return res, lee, P


def load_meta():
    return json.loads((ART / "meta.json").read_text())


# ------------------------------------------------------------------ simulator context
SIM_COUNT = ["MIN", "FGM", "FGA", "FG3M", "FG3A", "FTM", "FTA", "OREB", "DREB", "REB", "AST", "STL", "BLK", "TOV", "PF",
             "PTS", "PLUS_MINUS", "TEAM_MIN", "T_FGA", "T_FTA", "T_TOV", "T_OREB", "T_DREB", "OPP_OREB", "OPP_DREB", "T_FGM", "WIN"]
STATIC = ["height_in", "weight_lb", "draft_pick", "drafted", "intl", "prev_ts", "prev_pts36", "has_prev_gl", "nba_games_prior",
          "nba_seasons_prior", "gl_seasons_prior", "open_slots", "slots3", "covid_hardship", "bubble", "pos_G", "pos_F", "pos_C"]


def sim_context(S, lee, P_all):
    gl = pd.read_parquet(PROC / "gl_games.parquet")
    g = gl[(gl.PLAYER_ID == LEE) & (gl.season == CURRENT) & (gl.game_type != "playoffs")].sort_values("GAME_DATE").copy()
    g["WIN"] = (g.WL == "W").astype(int)
    cal = pd.read_parquet(PROC / "calendar.parquet").set_index("season").loc[CURRENT]
    from pipeline.features.status import REGIME
    bios = pd.read_parquet(PROC / "bios.parquet") if (PROC / "bios.parquet").exists() else None
    bd = None
    if bios is not None:
        b = bios.rename(columns={"PERSON_ID": "PLAYER_ID"})
        b = b[b.PLAYER_ID == LEE]
        if len(b):
            bd = str(pd.Timestamp(b.BIRTHDATE.iloc[0]).date())
    last = lee.iloc[-1]
    checks = []
    for _, rw in lee.iterrows():
        d = snap_row_dict(rw)
        checks.append(dict(landmark=str(rw.landmark.date()), twS=numpy_predict(P_all["twS"], d)["p"], tw30=numpy_predict(P_all["tw30"], d)["p"],
                           features={k: r(d.get(k), 10) for k in T.NUM}))
    team = g[["TEAM_MIN", "T_FGA", "T_FTA", "T_TOV", "T_OREB", "T_DREB", "OPP_OREB", "OPP_DREB", "T_FGM"]].mean()
    sched = json.loads((WEB / "latest.json").read_text(encoding="utf-8")).get("next_games") or []
    return dict(model_version=load_meta()["version"], season=CURRENT, season_start=str(pd.Timestamp(cal.gl_first).date()),
                deadline=REGIME[CURRENT]["deadline"], contract_end="2027-04-11", birthdate=bd, priors=json.loads((PROC / "priors.json").read_text()),
                games=[{k: (int(v) if k not in ("GAME_DATE",) else str(pd.Timestamp(v).date())) for k, v in rw.items()}
                       for rw in g[["GAME_DATE"] + SIM_COUNT].to_dict("records")],
                static={k: r(snap_row_dict(last).get(k), 10) for k in STATIC},
                latest_landmark=str(last.landmark.date()),
                team_assumption={k: r(v, 4) for k, v in team.items()},
                team_win_pct=r(g.WIN.mean(), 4),
                next_game=sched[0] if sched else None,
                params={t: P_all[t] for t in ("twS", "tw30")},
                checks=checks,
                assumptions=["Team and opponent totals for the hypothetical game = Rip City Remix's average in its games this season so far (Lee's team).",
                             "Open two-way slots, contract status and every non-box-score input stay as of the latest data date.",
                             "The hypothetical landmark is the day after the next scheduled game; age and days-to-deadline advance accordingly.",
                             "7-day probability (LightGBM) cannot be recomputed in the browser; the published value is the max of the 7-day, 30-day and season values."])


# ------------------------------------------------------------------ backtest / calibration
BINS = [0, .01, .02, .05, .10, .20, .30, .50, 1.0]


def oos_preds(target, code):
    d = pd.read_parquet(CAL / f"dev_preds_{target}.parquet")[["season", "PLAYER_ID", "landmark", "GP", "y", code]].rename(columns={code: "p"})
    d["split"] = "dev"
    f = pd.read_parquet(CAL / f"final_preds_{target}.parquet").assign(season="2025-26", split="final")
    return pd.concat([d, f[["season", "PLAYER_ID", "landmark", "GP", "y", "p", "split"]]], ignore_index=True)


def calib(df, B=1000, seed=7):
    df = df.copy()
    df["bin"] = pd.cut(df.p, BINS, include_lowest=True, labels=False)
    df["ps"] = df.PLAYER_ID.astype(str) + "_" + df.season
    rng = np.random.default_rng(seed)
    keys = df.ps.unique()
    idx = {k: i for i, k in enumerate(keys)}
    df["k"] = df.ps.map(idx)
    # cluster bootstrap: resample player-seasons, weight rows by multiplicity
    agg = df.groupby(["k", "bin"]).agg(n=("y", "size"), y=("y", "sum"), p=("p", "sum")).reset_index()
    nb = len(BINS) - 1
    Y = np.zeros((len(keys), nb)); N = np.zeros((len(keys), nb)); Pp = np.zeros((len(keys), nb))
    Y[agg.k, agg.bin] = agg.y; N[agg.k, agg.bin] = agg.n; Pp[agg.k, agg.bin] = agg.p
    boots = []
    for _ in range(B):
        w = np.bincount(rng.integers(0, len(keys), len(keys)), minlength=len(keys))
        n = w @ N; y = w @ Y
        boots.append(np.where(n > 0, y / np.maximum(n, 1), np.nan))
    boots = np.array(boots)
    out = []
    for b in range(nb):
        g = df[df.bin == b]
        if not len(g):
            continue
        out.append(dict(band=f"{int(BINS[b]*100)}–{int(BINS[b+1]*100)}%", lo_edge=BINS[b], hi_edge=BINS[b + 1], rows=int(len(g)),
                        players=int(g.PLAYER_ID.nunique()), player_seasons=int(g.ps.nunique()), events_rows=int(g.y.sum()),
                        player_seasons_signed=int(g[g.y == 1].ps.nunique()),
                        pred=float(g.p.mean()), obs=float(g.y.mean()),
                        obs_lo=float(np.nanpercentile(boots[:, b], 2.5)), obs_hi=float(np.nanpercentile(boots[:, b], 97.5))))
    return out


def metrics_simple(y, p, base):
    y = np.asarray(y, float); p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)
    from sklearn.metrics import roc_auc_score
    br = float(np.mean((p - y) ** 2)); bb = float(np.mean((base - y) ** 2))
    return dict(brier=br, bss=1 - br / bb, auc=float(roc_auc_score(y, p)) if 0 < y.sum() < len(y) else None, mean_pred=float(p.mean()), obs=float(y.mean()), rows=int(len(y)))


def backtest(published_twS):
    sel = json.loads((CAL / "selection.json").read_text())
    res = {}
    for t in ("twS", "anyS"):
        d = oos_preds(t, sel[t])
        d0 = oos_preds(t, "M0") if t == "twS" else None
        res[t] = dict(calibration=calib(d), by_split={s: dict(rows=int(len(g)), player_seasons=int((g.PLAYER_ID.astype(str) + g.season).nunique()),
                                                             players=int(g.PLAYER_ID.nunique()), mean_pred=float(g.p.mean()), obs=float(g.y.mean()))
                                                     for s, g in d.groupby("split")})
    # post-processed (monotone chain) performance for two-way targets
    tw = {t: oos_preds(t, sel[t]) for t in ("tw7", "tw30", "twS")}
    k = ["season", "PLAYER_ID", "landmark"]
    m = tw["twS"].merge(tw["tw30"][k + ["p", "y"]].rename(columns={"p": "p30", "y": "y30"}), on=k).merge(
        tw["tw7"][k + ["p"]].rename(columns={"p": "p7"}), on=k)
    m["p30_pub"] = np.maximum(m.p30, m.p7)
    m["pS_pub"] = np.maximum(m.p, m.p30_pub)
    base = {}
    for t in ("twS",):
        b = pd.read_parquet(CAL / f"dev_preds_{t}.parquet")[k + ["M0"]]
        fin = json.loads((CAL / "final_test.json").read_text())["targets"][t]
        base = b
    mm = m.merge(base, on=k, how="left")
    rows = []
    fin_m0 = json.loads((CAL / "final_test.json").read_text())["targets"]["twS"]["M0"]["brier"]
    for split, g in mm.groupby("season"):
        gb = g.dropna(subset=["M0"])
        if len(gb):
            rows.append(dict(season=split, raw=metrics_simple(gb.y, gb.p, gb.M0), published=metrics_simple(gb.y, gb.pS_pub, gb.M0),
                             rows_changed=int((gb.pS_pub > gb.p + 1e-12).sum())))
        elif split == "2025-26":
            raw = metrics_simple(g.y, g.p, g.y.mean()); pub = metrics_simple(g.y, g.pS_pub, g.y.mean())
            for x in (raw, pub):
                x["bss"] = 1 - x["brier"] / fin_m0
            rows.append(dict(season="2025-26 (final)", raw=raw, published=pub, rows_changed=int((g.pS_pub > g.p + 1e-12).sum())))
    res["post_processing"] = dict(rule="published twS = max(twS, tw30, tw7)", rows=int(len(m)), rows_changed=int((m.pS_pub > m.p + 1e-12).sum()),
                                  max_change_pp=float(100 * (m.pS_pub - m.p).max()), by_season=rows,
                                  calibration_published=calib(m.assign(p=m.pS_pub)[["season", "PLAYER_ID", "landmark", "GP", "y", "p"]]))
    # similar-probability past players (protocol §3)
    d = oos_preds("twS", sel["twS"])
    band = d[(d.p - published_twS).abs() <= 0.05].sort_values("landmark").drop_duplicates(["PLAYER_ID", "season"])
    names = pd.read_parquet(PROC / "gl_games.parquet", columns=["PLAYER_ID", "PLAYER_NAME"]).drop_duplicates("PLAYER_ID").set_index("PLAYER_ID").PLAYER_NAME
    kk, nn = int(band.y.sum()), int(len(band))
    lo, hi = wilson(kk, nn)
    res["similar"] = dict(band=[published_twS - 0.05, published_twS + 0.05], player_seasons=nn, signed=kk, rate=kk / nn if nn else None, lo=lo, hi=hi,
                          mean_pred=float(band.p.mean()) if nn else None,
                          examples=[dict(name=names.get(x.PLAYER_ID), season=x.season, date=str(pd.Timestamp(x.landmark).date()), p=float(x.p), signed=int(x.y))
                                    for x in band.sort_values("p", ascending=False).head(40).itertuples()])
    fin = json.loads((CAL / "final_test.json").read_text())
    res["final_test"] = {t: v.get("model") for t, v in fin["targets"].items()}
    dev = pd.read_csv(CAL / "dev_summary.csv") if (CAL / "dev_summary.csv").exists() else None
    res["dev_summary"] = dev.to_dict("records") if dev is not None else None
    return res


# ------------------------------------------------------------------ downloads
def downloads(S, lee, P_all, why_res):
    DL.mkdir(parents=True, exist_ok=True)
    pop = json.loads((PROC / "population.json").read_text(encoding="utf-8"))
    pd.DataFrame(pop["by_season"]).to_csv(DL / "population_by_season.csv", index=False)
    ev = pd.read_parquet(PROC / "signing_events.parquet")
    ev = ev[ev.new][["PLAYER_ID", "date", "event", "season"] + [c for c in ("TEAM_ID",) if c in ev]]
    ev.to_csv(DL / "new_contract_events.csv", index=False)
    lee[["landmark"] + T.NUM[:-3] + ["POSITION"]].to_csv(DL / "lee_feature_snapshots.csv", index=False)
    rows = []
    for t, P in P_all.items():
        for i, c in enumerate(P["columns"]):
            base = c.split("*")[0]
            rows.append(dict(target=t, column=c, coef=P["coef"][i], scaler_mean=P["scaler_mean"][i], scaler_scale=P["scaler_scale"][i],
                             median=P["median"].get(c), clip_low=P["clip_low"].get(c), clip_high=P["clip_high"].get(c)))
        rows.append(dict(target=t, column="(intercept)", coef=P["intercept"]))
    pd.DataFrame(rows).to_csv(DL / "model_coefficients.csv", index=False)
    jdump(DL / "model_params.json", P_all)
    shutil.copy(ROOT / "data" / "predictions" / "predictions.csv", DL / "published_predictions.csv")
    for f in ("final_test.json", "dev_summary.csv", "selection.json"):
        if (CAL / f).exists():
            shutil.copy(CAL / f, DL / f)
    shutil.copy(ROOT / "pipeline" / "publishing" / "reproduce.py", DL / "reproduce.py")
    jdump(DL / "lee_latest_input.json", dict(data_date=why_res["data_date"], model_version=why_res["model_version"],
                                              published_twS=why_res["published_twS"],
                                              features={f["feature"]: f["raw"] for f in why_res["features"] if f["parents"] is None}))


def main():
    S = pd.read_parquet(PROC / "snapshots.parquet")
    latest = json.loads((WEB / "latest.json").read_text(encoding="utf-8"))
    P_all = {t: params(t) for t in M2_TARGETS}
    w, lee, P = why(S, latest, P_all)
    jdump(LAB / "why.json", w)
    jdump(LAB / "sim-context.json", sim_context(S, lee, P_all))
    jdump(LAB / "backtest.json", backtest(w["published_twS"] if w["published_twS"] is not None else w["raw_probability"]))
    downloads(S, lee, P_all, w)
    for f in ("independent-audit-results.json", "external-bbref-results.json", "external-bbref-gleague-results.json",
              "pit-ab-results.json", "pit-ab-results-B2.json", "v11-results.json", "sensitivity-results.json", "twoway-slots-audit.json", "v11-c6-open-slots.json"):
        p = ROOT / "docs" / f
        if p.exists():
            shutil.copy(p, LAB / f)
    print("datalab", w["data_date"], "numpy", round(w["raw_probability"], 6), "published", w["published_twS"],
          "match", w["reproduction"]["published_matches"], "sklearn diff", w["reproduction"]["abs_diff"])


if __name__ == "__main__":
    main()
