"""Final test (2025-26, once), production fit, live predictions, bootstrap intervals.

  python -m pipeline.models.production final    # one-shot final test -> models/calibration/final_test.json
  python -m pipeline.models.production fit      # fit production models (<=2025-26) -> models/artifacts
  python -m pipeline.models.production predict  # predict current season with frozen artifacts
"""
from __future__ import annotations

import json
import pickle
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.models import train as T

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "models" / "artifacts"
CAL = ROOT / "models" / "calibration"
PRED = ROOT / "data" / "predictions"
MODEL_VERSION = "1.0.0"
CURRENT = "2026-27"
BOOT = 100


def fit_spec(code: str, tr: pd.DataFrame, target: str):
    y = tr[target].values.astype(int)
    is_tw = target.startswith("tw")
    wk = "tw7" if is_tw else "any7"
    hcol = "days_to_deadline" if is_tw else "days_to_end"
    if code == "M0":
        return ("M0", T.m0_fit_tw(tr, y) if is_tw else T.m0_fit(tr, y))
    if code == "M1":
        return ("M1", T.m1_fit(tr, y))
    if code == "M2":
        return ("M2", T.m2_fit(tr, y))
    if code == "M3":
        return ("M3", T.m3_fit(tr, y))
    if code == "M4":
        return ("M4", T.m4_fit(tr, y))
    if code == "M5":
        return ("M5", T.m5_fit(tr, tr[wk].values.astype(int)), hcol)
    if code == "M6":
        return ("M6", T.m6_fit(tr, tr[wk].values.astype(int), tr["exit7"].values.astype(int)), hcol)
    if code == "M7":
        parts = [fit_spec(c, tr, target) for c in ("M2", "M3", "M4") + (("M5",) if target in ("twS", "anyS") else ())]
        return ("M7", parts)
    raise ValueError(code)


def predict_spec(spec, te: pd.DataFrame, target: str):
    code = spec[0]
    if code == "M0":
        return T.m0_pred_tw(spec[1], te) if target.startswith("tw") else T.m0_pred(spec[1], te)
    if code == "M1":
        return T.m1_pred(spec[1], te)
    if code == "M2":
        return T.m2_pred(spec[1], te)
    if code == "M3":
        return T.m3_pred(spec[1], te)
    if code == "M4":
        return T.m4_pred(spec[1], te)
    if code == "M5":
        return T.m5_pred(spec[1], te, spec[2])
    if code == "M6":
        return T.m6_pred(spec[1], te, spec[2])
    if code == "M7":
        return np.mean([predict_spec(p, te, target) for p in spec[1]], axis=0)
    raise ValueError(code)


def selection():
    return json.loads((CAL / "selection.json").read_text())


def calib_bins(y, p, bins=(0, .01, .02, .05, .1, .2, .3, .5, 1.0)):
    d = pd.DataFrame({"y": y, "p": p})
    d["b"] = pd.cut(d.p, bins, include_lowest=True)
    g = d.groupby("b", observed=True).agg(n=("y", "size"), pred=("p", "mean"), obs=("y", "mean")).reset_index()
    g["b"] = g.b.astype(str)
    return g.to_dict("records")


def final_test():
    import os
    dry = os.environ.get("LEE_WATCH_FINAL_DRY")  # e.g. "2024-25" -> rehearsal written to a temp path
    test_season = dry or T.FINAL_TEST
    out_path = Path(os.environ["TEMP"] if "TEMP" in os.environ else "/tmp") / "final_dry.json" if dry else CAL / "final_test.json"
    if out_path.exists() and not dry:
        raise SystemExit("final test already run once; refusing to re-run (protocol §5)")
    sel = selection()
    res = {"run_at": datetime.now(timezone.utc).isoformat(), "test_season": test_season, "targets": {}}
    for target, code in sel.items():
        D = T.load(T.TARGETS[target]["pop"])
        D = D[D.observed == 1]
        tr = D[D.season < test_season]; te = D[D.season == test_season]
        base = predict_spec(fit_spec("M0", tr, target), te, target)
        r = {"selected": code, "M0": T.metrics(te, te[target].values, base)}
        if code:
            p = predict_spec(fit_spec(code, tr, target), te, target)
            r["model"] = T.metrics(te, te[target].values, p, base=base)
            r["calibration"] = calib_bins(te[target].values, p)
            r["passes"] = bool(r["model"]["bss"] > 0)
            te_ids = te[["PLAYER_ID", "landmark", "GP"]].assign(y=te[target].values, p=p)
            te_ids.to_parquet(out_path.parent / f"final_preds_{target}{'_dry' if dry else ''}.parquet", index=False)
        else:
            r["passes"] = False
        res["targets"][target] = r
        print(target, code, {k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.get("model", {}).items()})
    out_path.write_text(json.dumps(res, indent=1, default=float))
    print("written", out_path)


def fit_production():
    sel = selection()
    ART.mkdir(parents=True, exist_ok=True)
    meta = {"version": MODEL_VERSION, "fitted_at": datetime.now(timezone.utc).isoformat(),
            "train_seasons": [], "targets": {}}
    for target, code in sel.items():
        if not code:
            continue
        D = T.load(T.TARGETS[target]["pop"])
        tr = D[(D.observed == 1)]
        spec = fit_spec(code, tr, target)
        boots = []
        if target in ("twS", "anyS", "debutS") and code in ("M2",):
            keys = tr[["PLAYER_ID", "season"]].drop_duplicates().reset_index(drop=True)
            rng = np.random.default_rng(42)
            for b in range(BOOT):
                pick = keys.iloc[rng.integers(0, len(keys), len(keys))]
                bt = pick.merge(tr, on=["PLAYER_ID", "season"])
                if bt[target].sum() < 5:
                    continue
                X, med = T.design(bt)
                from sklearn.linear_model import LogisticRegression
                from sklearn.preprocessing import StandardScaler
                sc = StandardScaler().fit(X)
                m = LogisticRegression(C=spec[1]["C"], max_iter=5000).fit(sc.transform(X), bt[target].values.astype(int))
                boots.append(("M2", dict(m=m, sc=sc, med=med, C=spec[1]["C"])))
        with open(ART / f"{target}.pkl", "wb") as f:
            pickle.dump({"spec": spec, "boots": boots, "code": code}, f)
        meta["targets"][target] = {"code": code, "n_rows": int(len(tr)), "events": int(tr[target].sum()),
                                   "bootstraps": len(boots)}
        meta["train_seasons"] = sorted(tr.season.unique().tolist())
        print("fitted", target, code, len(boots))
    (ART / "meta.json").write_text(json.dumps(meta, indent=1))


def predict_current():
    meta = json.loads((ART / "meta.json").read_text())
    S = pd.read_parquet(T.PROC / "snapshots.parquet")
    S = S[(S.season == CURRENT) & (S.at_risk == 1)].copy()
    for p in "GFC":
        S["pos_" + p] = S.POSITION.fillna("").str.contains(p).astype(int)
    S["exit7"] = 0
    out = S[["PLAYER_ID", "name", "team", "landmark", "season", "GP", "twoway_eligible_approx",
             "nba_games_prior"]].copy()
    for target, info in meta["targets"].items():
        art = pickle.load(open(ART / f"{target}.pkl", "rb"))
        pop = T.TARGETS[target]["pop"]
        mask = np.ones(len(S), bool)
        if pop == "tw":
            mask = (S.twoway_eligible_approx == 1).values
        elif pop == "debut":
            mask = (S.nba_games_prior == 0).values
        p = np.full(len(S), np.nan)
        if mask.any():
            p[mask] = predict_spec(art["spec"], S[mask], target)
        out[target] = p
        if art["boots"]:
            bs = np.array([T.m2_pred(b[1], S[mask]) for b in art["boots"]])
            lo = np.full(len(S), np.nan); hi = np.full(len(S), np.nan)
            lo[mask] = np.percentile(bs, 5, axis=0); hi[mask] = np.percentile(bs, 95, axis=0)
            out[target + "_lo"] = lo; out[target + "_hi"] = hi
    # two-way contracts cannot be signed after the deadline
    past = (S["days_to_deadline"] < 0).values
    for k in ("twS", "twS_lo", "twS_hi", "tw30", "tw7"):
        if k in out:
            out.loc[past, k] = np.nan
    import hashlib
    feats = S[T.NUM].round(5).astype(str).agg("|".join, axis=1)
    out["features_hash"] = [hashlib.sha1(f.encode()).hexdigest()[:12] for f in feats]
    # logical consistency: 7d <= 30d <= season ; two-way <= any contract
    viol = {}
    for a, b in (("tw7", "tw30"), ("tw30", "twS"), ("any7", "any30"), ("any30", "anyS"), ("twS", "anyS"),
                 ("tw30", "any30"), ("tw7", "any7"), ("debutS", "anyS")):
        if a in out and b in out:
            bad = (out[a] > out[b] + 1e-12) & out[a].notna() & out[b].notna()
            viol[f"{a}<={b}"] = float(bad.mean())
            out.loc[bad, b] = out.loc[bad, a]
    out["model_version"] = meta["version"]
    out.attrs["violations"] = viol
    return out, viol


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "final":
        final_test()
    elif mode == "fit":
        fit_production()
    elif mode == "predict":
        o, v = predict_current(); print(o.tail(), v)
