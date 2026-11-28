"""NBA CALL-UP MODEL 1.0 — candidate comparison (walk-forward) and final test.

Follows docs/model-protocol.md. Usage:
  python -m pipeline.models.train dev     # walk-forward 2021-22..2024-25, all candidates
  python -m pipeline.models.train final   # apply the selected spec to 2025-26 ONCE
"""
from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, brier_score_loss, log_loss,
                             roc_auc_score)
from sklearn.neighbors import NearestNeighbors
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[2]
PROC = ROOT / "data" / "processed"
OUT = ROOT / "models" / "calibration"
OUT.mkdir(parents=True, exist_ok=True)

DEV_TEST = ["2021-22", "2022-23", "2023-24", "2024-25"]
FINAL_TEST = "2025-26"

NUM = ["GP", "MIN", "mpg", "pts36", "reb36", "oreb36", "dreb36", "ast36", "stl36", "blk36",
       "tov36", "pf36", "fg3a36", "fta36", "plus_minus36", "fg3_eb", "ft_eb", "ts", "efg",
       "usg", "orb_pct", "drb_pct", "ast_pct", "ast_to", "fg3_rate", "pts_sd", "win_pct",
       "l5_pts36", "l5_ts", "l5_mpg", "trend_pts36", "trend_ts", "trend_mpg",
       "days_since_last_game", "age", "height_in", "weight_lb", "draft_pick", "drafted", "intl",
       "prev_ts", "prev_pts36", "has_prev_gl", "nba_games_prior", "nba_seasons_prior",
       "gl_seasons_prior", "open_slots", "days_since_start", "days_to_deadline", "days_to_end",
       "slots3", "covid_hardship", "bubble", "pos_G", "pos_F", "pos_C"]
KNN_FEATS = ["age", "height_in", "mpg", "pts36", "ts", "usg", "fg3_eb", "fg3a36", "reb36",
             "ast36", "stl36", "blk36", "nba_games_prior", "days_to_deadline"]
INTERACTIONS = [("age", "pts36"), ("height_in", "fg3_eb"), ("fg3_eb", "fg3a36"), ("usg", "ts"),
                ("pos_C", "reb36"), ("pos_G", "ast36"), ("nba_games_prior", "age"),
                ("open_slots", "pos_G"), ("days_to_deadline", "pts36")]

TARGETS = {
    "twS": dict(horizon="deadline", pop="tw"),
    "tw30": dict(horizon=30, pop="tw"),
    "tw7": dict(horizon=7, pop="tw"),
    "anyS": dict(horizon="end", pop="any"),
    "any30": dict(horizon=30, pop="any"),
    "any7": dict(horizon=7, pop="any"),
    "debutS": dict(horizon="end", pop="debut"),
}


# ----------------------------------------------------------------------------- data
def load(target_pop: str) -> pd.DataFrame:
    S = pd.read_parquet(PROC / "snapshots.parquet")
    S = S[(S.at_risk == 1)]
    for p in "GFC":
        S["pos_" + p] = S.POSITION.fillna("").str.contains(p).astype(int)
    if target_pop == "tw":
        S = S[(S.twoway_eligible_approx == 1) & (S.days_to_deadline >= 0)]
    elif target_pop == "debut":
        S = S[S.nba_games_prior == 0]
    S = S[S.days_to_end >= 0]
    # weekly exit indicator for competing risks: next G League game > 21 days away,
    # no contract inside the week
    S = S.copy()
    S["exit7"] = ((S.left_gl == 1)).astype(int)
    return S.reset_index(drop=True)


# rate features shrunk toward the training median by minutes played (K_MIN pseudo-minutes),
# then clipped to the training 1st-99th percentiles. Last-5 rates use last-5 minutes.
K_MIN = float(__import__("os").environ.get("LEE_WATCH_KMIN", 0))  # dev run 2: 0/150/400 compared, 0 best
RATE_SEASON = ["pts36", "reb36", "oreb36", "dreb36", "ast36", "stl36", "blk36", "tov36", "pf36", "fg3a36",
               "fta36", "plus_minus36", "ts", "efg", "usg", "orb_pct", "drb_pct", "ast_pct", "ast_to", "fg3_rate",
               "pts_sd"]
RATE_L5 = ["l5_pts36", "l5_ts"]


def prep(df: pd.DataFrame, prm: dict | None = None) -> tuple[pd.DataFrame, dict]:
    X = df[NUM].astype(float).copy()
    mins = df["MIN"].astype(float).fillna(0).values
    l5m = df["l5_MIN"].astype(float).fillna(0).values if "l5_MIN" in df else mins
    if prm is None:
        prm = {"med": X.median(), "lo": X.quantile(0.01), "hi": X.quantile(0.99)}
    med = prm["med"]
    if K_MIN > 0:
        for c in RATE_SEASON:
            X[c] = (X[c].fillna(med[c]) * mins + med[c] * K_MIN) / (mins + K_MIN)
        for c in RATE_L5:
            X[c] = (X[c].fillna(med[c]) * l5m + med[c] * K_MIN) / (l5m + K_MIN)
        X["trend_pts36"] = X["l5_pts36"] - X["pts36"]
        X["trend_ts"] = X["l5_ts"] - X["ts"]
    X = X.clip(prm["lo"], prm["hi"], axis=1)
    return X, prm


def design(df: pd.DataFrame, med=None, inter=True):
    X, prm = prep(df, med)
    X = X.fillna(prm["med"])
    if inter:
        for a, b in INTERACTIONS:
            X[f"{a}*{b}"] = X[a] * X[b]
    return X, prm


# ----------------------------------------------------------------------------- metrics
def cal_params(y, p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    lg = np.log(p / (1 - p)).reshape(-1, 1)
    if y.sum() == 0 or y.sum() == len(y):
        return np.nan, np.nan
    m = LogisticRegression(C=1e6).fit(lg, y)
    slope = float(m.coef_[0][0])
    # calibration-in-the-large: intercept with slope fixed at 1 (offset)
    from statsmodels.api import GLM, families
    try:
        r = GLM(y, np.ones((len(y), 1)), family=families.Binomial(), offset=lg.ravel()).fit()
        inter = float(r.params[0])
    except Exception:
        inter = np.nan
    return inter, slope


def precision_at(df, p, y, k):
    d = pd.DataFrame({"lm": df.landmark.values, "p": p, "y": y})
    prec, rec = [], []
    for _, g in d.groupby("lm"):
        if g.y.sum() == 0:
            continue
        top = g.nlargest(k, "p")
        prec.append(top.y.mean()); rec.append(top.y.sum() / g.y.sum())
    return float(np.mean(prec)) if prec else np.nan, float(np.mean(rec)) if rec else np.nan


def metrics(df, y, p, base=None):
    y = np.asarray(y).astype(int); p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)
    out = dict(n=int(len(y)), events=int(y.sum()), mean_p=float(p.mean()), rate=float(y.mean()),
               brier=float(brier_score_loss(y, p)), logloss=float(log_loss(y, p, labels=[0, 1])))
    out["auc"] = float(roc_auc_score(y, p)) if 0 < y.sum() < len(y) else np.nan
    out["prauc"] = float(average_precision_score(y, p)) if y.sum() else np.nan
    out["cal_intercept"], out["cal_slope"] = cal_params(y, p)
    out["p_at_10"], _ = precision_at(df, p, y, 10)
    out["p_at_20"], out["r_at_20"] = precision_at(df, p, y, 20)
    if base is not None:
        out["bss"] = 1 - out["brier"] / brier_score_loss(y, np.clip(base, 1e-6, 1 - 1e-6))
    return out


# ----------------------------------------------------------------------------- models
def m0_fit(tr, y):
    b = (tr.days_to_deadline // 14).clip(upper=12) if "days_to_deadline" in tr else None
    key = (tr.days_to_end // 14).clip(upper=14)
    tab = pd.DataFrame({"k": key, "y": y}).groupby("k").y.agg(["sum", "count"])
    prior = y.mean()
    rate = (tab["sum"] + prior * 20) / (tab["count"] + 20)
    return dict(rate=rate, prior=prior)


def m0_pred(model, te):
    key = (te.days_to_end // 14).clip(upper=14)
    return key.map(model["rate"]).fillna(model["prior"]).values


def m0_fit_tw(tr, y):
    key = (tr.days_to_deadline // 14).clip(upper=12)
    tab = pd.DataFrame({"k": key, "y": y}).groupby("k").y.agg(["sum", "count"])
    prior = y.mean()
    return dict(rate=(tab["sum"] + prior * 20) / (tab["count"] + 20), prior=prior)


def m0_pred_tw(model, te):
    key = (te.days_to_deadline // 14).clip(upper=12)
    return key.map(model["rate"]).fillna(model["prior"]).values


def m1_fit(tr, y, k=50):
    Xp, prm = prep(tr)
    X = Xp[KNN_FEATS]
    med = X.median(); X = X.fillna(med)
    sc = StandardScaler().fit(X)
    nn = NearestNeighbors(n_neighbors=k).fit(sc.transform(X))
    return dict(nn=nn, sc=sc, med=med, prm=prm, y=np.asarray(y), prior=float(np.mean(y)))


def m1_pred(model, te):
    X = model["sc"].transform(prep(te, model["prm"])[0][KNN_FEATS].fillna(model["med"]))
    _, idx = model["nn"].kneighbors(X)
    k = idx.shape[1]
    # light shrinkage to the base rate (k pseudo-observations = 5)
    return (model["y"][idx].sum(1) + 5 * model["prior"]) / (k + 5)


def inner_cv_C(tr, y, grid=(0.01, 0.03, 0.1, 0.3, 1.0)):
    seasons = sorted(tr.season.unique())
    if len(seasons) < 3:
        return 0.1
    best, bestC = 1e9, 0.1
    for C in grid:
        losses = []
        for s in seasons[-2:]:
            a, b = tr.season < s, tr.season == s
            if y[b].sum() == 0 or y[a].sum() == 0:
                continue
            Xa, med = design(tr[a]); Xb, _ = design(tr[b], med)
            sc = StandardScaler().fit(Xa)
            m = LogisticRegression(C=C, max_iter=3000).fit(sc.transform(Xa), y[a])
            losses.append(log_loss(y[b], m.predict_proba(sc.transform(Xb))[:, 1], labels=[0, 1]))
        if losses and np.mean(losses) < best:
            best, bestC = np.mean(losses), C
    return bestC


def m2_fit(tr, y):
    C = inner_cv_C(tr, y)
    X, med = design(tr)
    sc = StandardScaler().fit(X)
    m = LogisticRegression(C=C, max_iter=5000).fit(sc.transform(X), y)
    return dict(m=m, sc=sc, med=med, C=C, cols=list(X.columns))


def m2_pred(model, te):
    X, _ = design(te, model["med"])
    return model["m"].predict_proba(model["sc"].transform(X))[:, 1]


def m3_fit(tr, y):
    import lightgbm as lgb
    X, prm = prep(tr)
    m = lgb.LGBMClassifier(n_estimators=300, learning_rate=0.03, num_leaves=15, min_child_samples=100,
                           subsample=0.8, subsample_freq=1, colsample_bytree=0.7, reg_lambda=5.0,
                           verbose=-1, random_state=0)
    m.fit(X, y)
    return dict(m=m, prm=prm)


def m3_pred(model, te):
    return model["m"].predict_proba(prep(te, model["prm"])[0])[:, 1]


def m4_fit(tr, y):
    from catboost import CatBoostClassifier
    m = CatBoostClassifier(iterations=500, learning_rate=0.03, depth=4, l2_leaf_reg=10,
                           verbose=0, random_seed=0, thread_count=4)
    X, prm = prep(tr)
    m.fit(X, y)
    return dict(m=m, prm=prm)


def m4_pred(model, te):
    return model["m"].predict_proba(prep(te, model["prm"])[0])[:, 1]


def roll_forward(te, j):
    t = te.copy()
    t["days_to_deadline"] = t.days_to_deadline - 7 * j
    t["days_to_end"] = t.days_to_end - 7 * j
    t["days_since_start"] = t.days_since_start + 7 * j
    t["days_since_last_game"] = t.days_since_last_game + 0  # performance held at current values
    return t


def m5_fit(tr, y7):
    return m2_fit(tr, y7)


def m5_pred(model, te, horizon_col):
    """Season probability from weekly hazards; features held fixed except the calendar."""
    surv = np.ones(len(te)); n_weeks = int(np.ceil(te[horizon_col].max() / 7)) + 1
    remaining = te[horizon_col].values
    for j in range(n_weeks):
        alive = remaining - 7 * j >= 0
        if not alive.any():
            break
        h = m2_pred(model, roll_forward(te, j))
        surv = np.where(alive, surv * (1 - h), surv)
    return 1 - surv


def m6_fit(tr, y7, exit7):
    cls = np.where(y7 == 1, 1, np.where(exit7 == 1, 2, 0))
    X, med = design(tr)
    sc = StandardScaler().fit(X)
    C = 0.1
    m = LogisticRegression(C=C, max_iter=5000).fit(sc.transform(X), cls)
    return dict(m=m, sc=sc, med=med)


def m6_pred(model, te, horizon_col):
    surv = np.ones(len(te)); cum = np.zeros(len(te))
    remaining = te[horizon_col].values
    n_weeks = int(np.ceil(remaining.max() / 7)) + 1
    classes = list(model["m"].classes_)
    for j in range(n_weeks):
        alive = remaining - 7 * j >= 0
        if not alive.any():
            break
        X, _ = design(roll_forward(te, j), model["med"])
        pr = model["m"].predict_proba(model["sc"].transform(X))
        h1 = pr[:, classes.index(1)] if 1 in classes else 0
        h2 = pr[:, classes.index(2)] if 2 in classes else 0
        cum = np.where(alive, cum + surv * h1, cum)
        surv = np.where(alive, surv * (1 - h1 - h2), surv)
    return cum


# ----------------------------------------------------------------------------- runners
def fit_predict_all(tr, te, target):
    pop = TARGETS[target]["pop"]
    hz = TARGETS[target]["horizon"]
    y = tr[target].values.astype(int)
    preds = {}
    is_tw = target.startswith("tw")
    base = (m0_pred_tw(m0_fit_tw(tr, y), te) if is_tw else m0_pred(m0_fit(tr, y), te))
    preds["M0"] = base
    preds["M1"] = m1_pred(m1_fit(tr, y), te)
    m2 = m2_fit(tr, y); preds["M2"] = m2_pred(m2, te)
    preds["M3"] = m3_pred(m3_fit(tr, y), te)
    preds["M4"] = m4_pred(m4_fit(tr, y), te)
    if hz in ("deadline", "end"):
        wk = "tw7" if is_tw else "any7"
        if target == "debutS":
            wk = None
        if wk:
            hcol = "days_to_deadline" if is_tw else "days_to_end"
            m5 = m5_fit(tr, tr[wk].values.astype(int)); preds["M5"] = m5_pred(m5, te, hcol)
            m6 = m6_fit(tr, tr[wk].values.astype(int), tr["exit7"].values.astype(int))
            preds["M6"] = m6_pred(m6, te, hcol)
    return preds, m2


def dev(targets=("twS", "anyS", "debutS", "tw30", "tw7", "any30", "any7")):
    results, curves = [], {}
    for target in targets:
        D = load(TARGETS[target]["pop"])
        D = D[D.observed == 1]
        allp = []
        for s in DEV_TEST:
            tr = D[D.season < s]; te = D[D.season == s]
            preds, _ = fit_predict_all(tr, te, target)
            if target in ("twS", "anyS") and s >= "2024-25":
                # protocol §5: current regime (3 two-way slots) only vs all seasons
                trr = tr[tr.slots3 == 1]
                preds["M2_regime"] = m2_pred(m2_fit(trr, trr[target].values.astype(int)), te)
            ens = [k for k in ("M2", "M3", "M4", "M5") if k in preds]
            preds["M7"] = np.mean([preds[k] for k in ens], axis=0)
            for k, p in preds.items():
                r = metrics(te, te[target].values, p, base=preds["M0"])
                r.update(target=target, model=k, season=s)
                results.append(r)
            allp.append(pd.DataFrame({"season": s, "PLAYER_ID": te.PLAYER_ID.values, "landmark": te.landmark.values,
                                      "GP": te.GP.values, "age": te.age.values, "POSITION": te.POSITION.values,
                                      "nba_games_prior": te.nba_games_prior.values, "days_since_start": te.days_since_start.values,
                                      "y": te[target].values, **{k: v for k, v in preds.items()}}))
            print(target, s, {k: round(metrics(te, te[target].values, v)["brier"], 5) for k, v in preds.items()}, flush=True)
        curves[target] = pd.concat(allp)
        curves[target].to_parquet(OUT / f"dev_preds_{target}.parquet", index=False)
    R = pd.DataFrame(results)
    R.to_csv(OUT / "dev_results.csv", index=False)
    summ = R.groupby(["target", "model"]).agg(brier=("brier", "mean"), bss=("bss", "mean"),
                                               logloss=("logloss", "mean"), auc=("auc", "mean"),
                                               prauc=("prauc", "mean"), cal_int=("cal_intercept", "mean"),
                                               cal_slope=("cal_slope", "mean"), p10=("p_at_10", "mean"),
                                               p20=("p_at_20", "mean"), r20=("r_at_20", "mean")).round(5)
    summ.to_csv(OUT / "dev_summary.csv")
    print(summ.to_string())
    return summ


SIMPLICITY = ["M0", "M1", "M2", "M5", "M6", "M3", "M4", "M7"]
NOT_CANDIDATES = {"M2_regime"}  # reported, only one dev season -> not eligible for selection


def select(summ: pd.DataFrame, target: str):
    s = summ.loc[target].copy()
    s = s[~s.index.isin(NOT_CANDIDATES)]
    ok = s[(s.index != "M0") & (s.bss > 0) & (s.cal_slope.between(0.7, 1.3)) & (s.cal_int.abs() < 0.5)]
    if ok.empty:
        return None, s
    best = ok.brier.min()
    tied = ok[ok.brier <= best + 0.0005]
    for k in SIMPLICITY:
        if k in tied.index:
            return k, s
    return ok.brier.idxmin(), s


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "dev"
    if mode == "dev":
        summ = dev()
        sel = {}
        for t in TARGETS:
            if t in summ.index.get_level_values(0):
                k, _ = select(summ, t); sel[t] = k
        (OUT / "selection.json").write_text(json.dumps(sel, indent=1))
        print("selection", sel)
