"""v1.1 candidate data definitions C1-C5 and their walk-forward comparison with v1.0 (C0).

Registered in docs/datalab-protocol.md before fitting. Research only: never writes to
models/artifacts, data/processed/snapshots.parquet or the prediction log.

  python -m pipeline.models.candidates build    # candidate snapshots -> data/validation/snap_C*.parquet
  python -m pipeline.models.candidates eval     # walk-forward + 2025-26 reused diagnostic -> docs/v11-results.json
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.features import snapshots as SN
from pipeline.features.status import build_spells, season_end_june30, season_of_date, PROC
from pipeline.models import train as T

ROOT = Path(__file__).resolve().parents[2]
VAL = ROOT / "data" / "validation"
DEV = ["2021-22", "2022-23", "2023-24", "2024-25"]
DIAG = "2025-26"
TWO_WAY = {"sign_two_way", "tracker_two_way"}


# ------------------------------------------------------------------ C1: cap at natural expiry
def cap_spells(sp: pd.DataFrame, nba: pd.DataFrame) -> pd.DataFrame:
    """Spells closed by a waiver / next signing end no later than their natural expiry:
    10-day -> start + 10 days; otherwise June 30 of the signing league year, extended to the June 30
    of the last later NBA regular-season appearance (multi-year deals, same rule as v1.0)."""
    sp = sp.copy()
    last_game = nba.groupby("PLAYER_ID").GAME_DATE.apply(lambda s: np.sort(s.values))
    nat = []
    for r in sp.itertuples():
        if r.closed_by not in ("waive", "next_signing") or pd.isna(r.start):
            nat.append(r.end); continue
        if str(r.kind).startswith("sign_ten_day"):
            n = r.start + pd.Timedelta(days=10)
        else:
            n = season_end_june30(season_of_date(pd.Timestamp(r.start)))
            g = last_game.get(r.PLAYER_ID)
            if g is not None:
                later = g[(g > np.datetime64(r.start)) & (g <= np.datetime64(r.end))]
                if len(later):
                    n = max(n, season_end_june30(season_of_date(pd.Timestamp(later[-1]))))
        nat.append(min(r.end, n))
    sp["end"] = pd.to_datetime(nat)
    return sp


# ------------------------------------------------------------------ C2: service-year eligibility
def service_seasons(sp: pd.DataFrame, nba: pd.DataFrame) -> dict:
    """Seasons credited as NBA service: a non-two-way contract spell covering >= 1 regular-season day,
    or a regular-season appearance not covered by a two-way spell (pre-2015 seasons: appearances only)."""
    reg = nba[nba.game_type == "regular"]
    cal = reg.groupby("season").GAME_DATE.agg(["min", "max"])
    out: dict[int, set] = {}
    nontw = sp[~sp.kind.isin(TWO_WAY) & ~sp.kind.eq("sign_two_way")]
    for s, (a, b) in cal.iterrows():
        hit = nontw[(nontw.start <= b) & (nontw.end >= a)]
        for p in hit.PLAYER_ID.unique():
            out.setdefault(int(p), set()).add(s)
    tw = sp[sp.kind.isin(TWO_WAY) | sp.kind.eq("sign_two_way")]
    twp = {p: g for p, g in tw.groupby("PLAYER_ID")}
    for (p, s), g in reg.groupby(["PLAYER_ID", "season"]):
        t = twp.get(p)
        if t is None:
            out.setdefault(int(p), set()).add(s); continue
        covered = g.GAME_DATE.apply(lambda d: ((t.start <= d) & (t.end >= d)).any())
        if (~covered).any():
            out.setdefault(int(p), set()).add(s)
    return out


def apply_service(S: pd.DataFrame, serv: dict) -> pd.DataFrame:
    S = S.copy()
    S["service_seasons_prior"] = [sum(1 for s in serv.get(int(p), ()) if s < season) for p, season in zip(S.PLAYER_ID, S.season)]
    S["twoway_eligible_approx"] = (S.service_seasons_prior <= 3).astype(int)
    return S


# ------------------------------------------------------------------ C4: one-free-throw rule
def apply_ft_rule(S: pd.DataFrame, gl: pd.DataFrame) -> pd.DataFrame:
    """From 2019-20 the G League shoots one free throw worth the foul's value, so a free-throw attempt
    is a trip: possession coefficient 1.0 instead of 0.44."""
    S = S.copy()
    c = np.where(S.season >= "2019-20", 1.0, 0.44)
    S["ts"] = S.PTS / (2 * (S.FGA + c * S.FTA)).replace(0, np.nan)
    S["l5_ts"] = S.l5_PTS / (2 * (S.l5_FGA + c * S.l5_FTA)).replace(0, np.nan)
    S["trend_ts"] = S.l5_ts - S.ts
    mn = S.MIN.replace(0, np.nan)
    S["usg"] = ((S.FGA + c * S.FTA + S.TOV) * (S.TEAM_MIN / 5)) / (mn * (S.T_FGA + c * S.T_FTA + S.T_TOV)).replace(0, np.nan)
    g = gl[gl.game_type != "playoffs"]
    sea = g.groupby(["PLAYER_ID", "season"])[["PTS", "FGA", "FTA"]].sum().reset_index()
    cs = np.where(sea.season >= "2019-20", 1.0, 0.44)
    sea["prev_ts_c4"] = sea.PTS / (2 * (sea.FGA + cs * sea.FTA)).replace(0, np.nan)
    seasons = sorted(S.season.unique())
    nxt = {s: seasons[i + 1] for i, s in enumerate(seasons[:-1])}
    sea["season"] = sea.season.map(nxt)
    S = S.drop(columns=[c for c in ("prev_ts_c4",) if c in S]).merge(sea[["PLAYER_ID", "season", "prev_ts_c4"]].dropna(subset=["season"]),
                                                                    on=["PLAYER_ID", "season"], how="left")
    S["prev_ts"] = S["prev_ts_c4"]
    return S.drop(columns=["prev_ts_c4"])


# ------------------------------------------------------------------ builders
def build():
    VAL.mkdir(parents=True, exist_ok=True)
    gl, nba, m, sp, cal, bios = SN.load_inputs()
    nba_all = pd.read_parquet(PROC / "nba_games.parquet", columns=["PLAYER_ID", "GAME_DATE", "season", "game_type"])
    priors = json.loads((PROC / "priors.json").read_text())
    A = pd.read_parquet(PROC / "snapshots.parquet")
    hist = A[A.season < "2026-27"]
    lms = {s: sorted(pd.to_datetime(g.landmark.unique())) for s, g in hist.groupby("season")}
    # C1
    sp1 = cap_spells(sp, nba)
    S1, _ = SN.compute(gl, nba, m, sp1, cal, bios, landmarks=lms, priors_override=priors, quiet=True)
    S1.to_parquet(VAL / "snap_C1.parquet", index=False); print("C1", S1.shape, int(S1.at_risk.sum()))
    # C2 (v1.0 spells, service-year eligibility)
    serv = service_seasons(sp, nba_all)
    apply_service(hist, serv).to_parquet(VAL / "snap_C2.parquet", index=False); print("C2")
    # C4
    apply_ft_rule(hist, gl).to_parquet(VAL / "snap_C4.parquet", index=False); print("C4")
    # C3 = data/validation/pit_B1.parquet (pit_ab.py). C5 = prefix build with capped spells + C2 + C4.


def build_c5():
    """Prefix build with capped spells, service eligibility from prefix spells, FT rule."""
    from pipeline.validation.pit_ab import b_calendar, HIST_SEASONS
    gl, nba, m, sp, cal, bios = SN.load_inputs()
    nba_s = nba[["PLAYER_ID", "GAME_DATE", "season", "game_type"]]
    nba_all = pd.read_parquet(PROC / "nba_games.parquet", columns=["PLAYER_ID", "GAME_DATE", "season", "game_type"])
    priors = json.loads((PROC / "priors.json").read_text())
    A = pd.read_parquet(PROC / "snapshots.parquet", columns=["season", "landmark"])
    cover = b_calendar(cal, "B1")
    sp_out = cap_spells(sp, nba)
    rows = []
    for season in HIST_SEASONS:
        for L in sorted(A[A.season == season].landmark.unique()):
            L = pd.Timestamp(L)
            mL = m[m.date <= L]; nL = nba_s[nba_s.GAME_DATE < L]
            spL = cap_spells(build_spells(mL.copy(), nL.copy()), nL)
            S, _ = SN.compute(gl[gl.GAME_DATE < L], nba[nba.GAME_DATE < L], mL, spL, cal, bios, landmarks={season: [L]},
                              outcome_inputs=(m, sp_out, nba, gl), calendar_override=cover, quiet=True, priors_override=priors)
            S = apply_service(S, service_seasons(spL, nba_all[nba_all.GAME_DATE < L]))
            rows.append(S); print("C5", season, L.date(), int(S.at_risk.sum()), flush=True)
    S = pd.concat(rows, ignore_index=True)
    apply_ft_rule(S, gl).to_parquet(VAL / "snap_C5.parquet", index=False)


# ------------------------------------------------------------------ evaluation
def cohort(S: pd.DataFrame, pop: str) -> pd.DataFrame:
    S = S[(S.at_risk == 1) & (S.observed == 1)].copy()
    for p in "GFC":
        S["pos_" + p] = S.POSITION.fillna("").str.contains(p).astype(int)
    if pop == "tw":
        S = S[(S.twoway_eligible_approx == 1) & (S.days_to_deadline >= 0)]
    S = S[S.days_to_end >= 0]
    return S.reset_index(drop=True)


def clustered_ci(y, p, base, ps, B=500, seed=3):
    rng = np.random.default_rng(seed)
    keys, inv = np.unique(ps, return_inverse=True)
    se = (p - y) ** 2; sb = (base - y) ** 2
    s1 = np.bincount(inv, se); s0 = np.bincount(inv, sb); n = np.bincount(inv)
    out = []
    for _ in range(B):
        w = np.bincount(rng.integers(0, len(keys), len(keys)), minlength=len(keys))
        out.append((w @ s1) / (w @ n))
    return float(np.percentile(out, 2.5)), float(np.percentile(out, 97.5))


def score(te, p, base):
    from sklearn.metrics import roc_auc_score
    y = te.y.values.astype(float)
    br = float(np.mean((p - y) ** 2)); b0 = float(np.mean((base - y) ** 2))
    inter, slope = T.cal_params(y.astype(int), p)
    lo, hi = clustered_ci(y, p, base, (te.PLAYER_ID.astype(str) + te.season).values)
    return dict(rows=int(len(y)), player_seasons=int((te.PLAYER_ID.astype(str) + te.season).nunique()), events=int(y.sum()),
                brier=br, brier_ci=[lo, hi], m0_brier=b0, bss=1 - br / b0, auc=float(roc_auc_score(y, p)) if 0 < y.sum() < len(y) else None,
                cal_slope=slope, mean_pred=float(p.mean()), obs=float(y.mean()))


def evaluate():
    from pipeline.models.production import fit_spec, predict_spec
    snaps = {"C0": pd.read_parquet(PROC / "snapshots.parquet").query("season < '2026-27'")}
    for c, f in (("C1", "snap_C1"), ("C2", "snap_C2"), ("C3", "pit_B1"), ("C4", "snap_C4"), ("C5", "snap_C5")):
        p = VAL / f"{f}.parquet"
        if p.exists():
            snaps[c] = pd.read_parquet(p)
    key = ["PLAYER_ID", "landmark"]
    res = dict(generated_at=datetime.now(timezone.utc).isoformat(), protocol="docs/datalab-protocol.md",
               note="2025-26 is a reused diagnostic season for v1.1 (already seen with v1.0), not an independent final test.",
               candidates=sorted(snaps), targets={})
    for target, pop in (("twS", "tw"), ("anyS", "any")):
        co = {c: cohort(S, pop) for c, S in snaps.items()}
        common = None
        for c, D in co.items():
            k = set(map(tuple, D[key].astype(str).values))
            common = k if common is None else common & k
        tres = {"cohort_rows": {c: int(len(D)) for c, D in co.items()},
                "cohort_player_seasons": {c: int(D.groupby(["PLAYER_ID", "season"]).ngroups) for c, D in co.items()},
                "events": {c: int(D.drop_duplicates(["PLAYER_ID", "season"] if True else key)[target].sum()) for c, D in co.items()},
                "own": {}, "common": {}}
        for c, D in co.items():
            own, com = {}, {}
            for test in DEV + [DIAG]:
                tr = D[D.season < test]; te = D[D.season == test].copy()
                if te.empty:
                    continue
                spec = fit_spec("M2", tr, target); base = predict_spec(fit_spec("M0", tr, target), te, target)
                p = predict_spec(spec, te, target)
                te["y"] = te[target].values; te["p"] = p; te["b"] = base
                own[test] = score(te, p, base)
                mask = np.array([tuple(x) in common for x in te[key].astype(str).values])
                if mask.any():
                    tc = te[mask]
                    com[test] = score(tc, tc.p.values, tc.b.values)
                print(target, c, test, round(own[test]["brier"], 5), round(own[test]["bss"], 4), flush=True)
            for d in (own, com):
                dv = [d[s] for s in DEV if s in d]
                if dv:
                    d["dev_mean"] = dict(brier=float(np.mean([x["brier"] for x in dv])), bss=float(np.mean([x["bss"] for x in dv])),
                                         auc=float(np.mean([x["auc"] for x in dv if x["auc"] is not None])),
                                         cal_slope=float(np.mean([x["cal_slope"] for x in dv])))
            tres["own"][c] = own; tres["common"][c] = com
        # registered review rule (§2): flag only, never promote
        c0 = tres["common"].get("C0", {}).get("dev_mean", {}).get("brier")
        flags = {}
        for c, d in tres["common"].items():
            if c == "C0" or "dev_mean" not in d:
                continue
            imp = (c0 - d["dev_mean"]["brier"]) / c0 if c0 else None
            slope_ok = 0.8 <= d["dev_mean"]["cal_slope"] <= 1.2
            diag_ok = DIAG in d and DIAG in tres["common"]["C0"] and d[DIAG]["brier"] <= tres["common"]["C0"][DIAG]["brier"]
            flags[c] = dict(brier_improvement=imp, slope_ok=slope_ok, diagnostic_not_worse=diag_ok,
                            review_candidate=bool(imp is not None and imp >= 0.02 and slope_ok and diag_ok))
        tres["review_flags"] = flags
        tres["common_rows"] = len(common)
        res["targets"][target] = tres
    (ROOT / "docs" / "v11-results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=float) + "\n", encoding="utf-8")
    print(json.dumps({t: v["review_flags"] for t, v in res["targets"].items()}, indent=1))


if __name__ == "__main__":
    {"build": build, "build_c5": build_c5, "eval": evaluate}[sys.argv[1]]()
