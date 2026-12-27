"""Probability of a 10-day contract from January 5 (docs/ten-day-protocol.md, registered before fitting).

Result: the selected model lost to the base rate on 2025-26 (BSS -0.060), so it is not published and there is
no production fit. Kept so the check can be reproduced. v1.0 is untouched.
  python -m pipeline.models.ten_day dev <season>   # one walk-forward season
  python -m pipeline.models.ten_day select         # apply the registered selection rule
  python -m pipeline.models.ten_day final          # 2025-26, once
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.models import train as T

ROOT = Path(__file__).resolve().parents[2]
PROC = ROOT / "data" / "processed"
CAL = ROOT / "models" / "calibration" / "ten_day"
DEV = ["2021-22", "2022-23", "2023-24", "2024-25"]
TEST = "2025-26"


def window_start(season: str) -> pd.Timestamp:
    return pd.Timestamp(f"{int(season[:4]) + 1}-01-05")


def outcome(D: pd.DataFrame, movement: pd.DataFrame) -> np.ndarray:
    """1 if a 10-day signing falls in [max(landmark, Jan 5), regular-season end]."""
    t = movement[movement.event == "sign_ten_day"]
    by = {p: np.sort(g.date.values) for p, g in t.groupby("PLAYER_ID")}
    out = np.zeros(len(D), int)
    for i, (p, L, s, e) in enumerate(zip(D.PLAYER_ID, D.landmark, D.season, D.days_to_end)):
        d = by.get(p)
        if d is not None:
            lo, hi = max(L, window_start(s)), L + pd.Timedelta(days=int(e))
            out[i] = int(((d >= np.datetime64(lo)) & (d <= np.datetime64(hi))).any())
    return out


COLS = ["PLAYER_ID", "season", "landmark", "observed", "at_risk", "days_to_end", "POSITION", "l5_MIN", "left_gl"]


def data() -> pd.DataFrame:
    """Same cohort as train.load("any") for completed seasons, reading only the columns the models use."""
    num = [c for c in T.NUM if not c.startswith("pos_")]
    D = pd.read_parquet(PROC / "snapshots.parquet", columns=list(dict.fromkeys(COLS + num)),
                        filters=[("at_risk", "==", 1), ("observed", "==", 1), ("days_to_end", ">=", 0)]).reset_index(drop=True)
    for q in "GFC":
        D["pos_" + q] = D.POSITION.fillna("").str.contains(q).astype(int)
    D["ten10S"] = outcome(D, pd.read_parquet(PROC / "movement.parquet"))
    return D


FIT = {"M2": (T.m2_fit, T.m2_pred), "M3": (T.m3_fit, T.m3_pred)}


def run_season(D, season, codes):
    tr, te = D[D.season < season], D[D.season == season]
    y = tr.ten10S.values
    out = te[["season", "PLAYER_ID", "landmark", "ten10S"]].copy()
    out["M0"] = T.m0_pred(T.m0_fit(tr, y), te)
    for c in codes:
        out[c] = FIT[c][1](FIT[c][0](tr, y), te)
    return out


def with_cap(P, code, any_file, any_col):
    """Published rule: min(ten10S, anyS), using the out-of-sample v1.0 anyS prediction."""
    a = pd.read_parquet(ROOT / "models" / "calibration" / any_file)[["PLAYER_ID", "landmark", any_col]].rename(columns={any_col: "_any"})
    j = P.merge(a, on=["PLAYER_ID", "landmark"], how="left")
    return np.minimum(j[code].values, j._any.fillna(1).values), int(j._any.isna().sum())


def select():
    P = pd.concat([pd.read_parquet(CAL / f"dev_{s}.parquet") for s in DEV], ignore_index=True)
    res = {}
    for c in ("M0", "M2", "M3"):
        per = {s: T.metrics(g, g.ten10S.values, g[c].values, base=g.M0.values) for s, g in P.groupby("season")}
        res[c] = dict(by_season=per, mean={k: float(np.nanmean([v[k] for v in per.values()])) for k in next(iter(per.values()))})
    ok = [c for c in ("M2", "M3") if res[c]["mean"]["bss"] > 0 and .7 <= res[c]["mean"]["cal_slope"] <= 1.3 and abs(res[c]["mean"]["cal_intercept"]) < .5]
    best = min(ok, key=lambda c: res[c]["mean"]["brier"]) if ok else None
    if best == "M3" and "M2" in ok and res["M2"]["mean"]["brier"] - res["M3"]["mean"]["brier"] < 0.0005:
        best = "M2"
    out = dict(selected=best, eligible=ok, dev=res)
    if best:
        cap, miss = with_cap(P, best, "dev_preds_anyS.parquet", "M2")
        out["dev_published_rule"] = dict(metrics=T.metrics(P, P.ten10S.values, cap, base=P.M0.values), any_missing=miss)
        e = P[[L < window_start(s) for L, s in zip(P.landmark, P.season)]]
        out["dev_before_jan5"] = T.metrics(e, e.ten10S.values, e[best].values, base=e.M0.values)
    (CAL / "selection.json").write_text(json.dumps(out, indent=1, default=float))
    print(json.dumps({c: {k: round(v, 5) for k, v in res[c]["mean"].items()} for c in res}, indent=1)); print("selected", best)


def final():
    p = CAL / "final_test.json"
    if p.exists():
        raise SystemExit("final check already run once")
    code = json.loads((CAL / "selection.json").read_text())["selected"]
    if not code:
        raise SystemExit("no candidate passed the registered rule")
    te = run_season(data(), TEST, [code])
    te.to_parquet(CAL / "final_preds.parquet", index=False)
    y, b = te.ten10S.values, te.M0.values
    cap, miss = with_cap(te, code, "final_preds_anyS.parquet", "p")
    e = (te.landmark < window_start(TEST)).values
    r = dict(run_at=datetime.now(timezone.utc).isoformat(), season=TEST, model=code, metrics=T.metrics(te, y, te[code].values, base=b),
             published_rule=T.metrics(te, y, cap, base=b), any_missing=miss,
             before_jan5=T.metrics(te[e], y[e], te[code].values[e], base=b[e]))
    dev = json.loads((CAL / "selection.json").read_text())["dev"][code]["mean"]
    r["passes"] = bool(dev["bss"] > 0 and r["metrics"]["bss"] > 0)
    r["indicative"] = not (.7 <= r["metrics"]["cal_slope"] <= 1.3)
    p.write_text(json.dumps(r, indent=1, default=float)); print(json.dumps(r, indent=1, default=float))


if __name__ == "__main__":
    CAL.mkdir(parents=True, exist_ok=True)
    if sys.argv[1] == "dev":
        D = data()
        for s_ in (sys.argv[2:] or DEV):
            run_season(D, s_, ["M2", "M3"]).to_parquet(CAL / f"dev_{s_}.parquet", index=False); print("dev", s_, flush=True)
    else:
        {"select": select, "final": final}[sys.argv[1]]()
