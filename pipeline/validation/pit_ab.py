"""Point-in-time A/B audit (DATA LAB §5).

A = v1.0 snapshot row (all history available when the feature was computed).
B = the same row recomputed after physically deleting every record dated after the landmark:
    movement rows dated > L, NBA games dated >= L and G League games dated >= L are removed,
    then contract spells, open two-way slots, cohort membership and every model input are rebuilt.
    Calendar inputs use only what was published before the season:
      * two-way deadline: CBA rule seasons unchanged; 2020-21..2022-23 had no midseason deadline
        (NBA Board of Governors 2021-22 roster rules; carried over from 2020-21), so B uses the
        scheduled end of the NBA regular season (B1). B2 = 2017-CBA Jan 15 rule, reported as an
        alternative only.
      * 2019-20 contract end: A uses the COVID suspension date (2020-03-11, not knowable earlier);
        B uses the scheduled regular-season end, 2020-04-15.
    Outcomes (what happened after L) are always built from the full record: allowed by protocol.
    Empirical-Bayes priors are frozen v1.0 constants in both (they come from 2017-18..2020-21,
    seasons that are never test seasons; reported separately).

Usage: python -m pipeline.validation.pit_ab [--seasons 2021-22,...] [--every 1]
Writes data/validation/pit_B.parquet and docs/pit-ab-results.json. Read-only for v1.0.
"""
from __future__ import annotations

import argparse
import json
import pickle
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.features import snapshots as SN
from pipeline.features.status import build_spells, PROC, REGIME, season_end_june30, season_of_date
from pipeline.models import train as T
from pipeline.models.production import predict_spec

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "validation"
HIST_SEASONS = ["2017-18", "2018-19", "2019-20", "2020-21", "2021-22", "2022-23", "2023-24", "2024-25", "2025-26"]
NO_DEADLINE = {"2020-21", "2021-22", "2022-23"}


def b_calendar(cal: pd.DataFrame, variant: str = "B1") -> dict:
    o = {}
    for s in HIST_SEASONS:
        c = cal.loc[s]
        d = {}
        if s in NO_DEADLINE:
            d["deadline"] = pd.Timestamp(c.nba_last) if variant == "B1" else pd.Timestamp(f"{int(s[:4]) + 1}-01-15")
        if s == "2019-20":
            d["contract_end"] = pd.Timestamp("2020-04-15")
        if d:
            o[s] = d
    return o


def build_B(seasons, every=1, variant="B1"):
    gl, nba, m, sp, cal, bios = SN.load_inputs()
    nba_s = nba[["PLAYER_ID", "GAME_DATE", "season", "game_type"]]
    priors = json.loads((PROC / "priors.json").read_text())
    A = pd.read_parquet(PROC / "snapshots.parquet", columns=["season", "landmark"])
    cover = b_calendar(cal, variant)
    rows, timing = [], []
    for season in seasons:
        lms = sorted(A[A.season == season].landmark.unique())[::every]
        for L in lms:
            L = pd.Timestamp(L); t0 = time.time()
            mL = m[m.date <= L].copy()
            nL = nba_s[nba_s.GAME_DATE < L].copy()
            gL = gl[gl.GAME_DATE < L].copy()
            spL = build_spells(mL, nL)
            S, _ = SN.compute(gL, nba[nba.GAME_DATE < L], mL, spL, cal, bios, landmarks={season: [L]},
                              outcome_inputs=(m, sp, nba, gl), calendar_override=cover, quiet=True,
                              priors_override=priors)
            rows.append(S); timing.append(time.time() - t0)
            print(season, L.date(), len(S), int(S.at_risk.sum()), f"{timing[-1]:.1f}s", flush=True)
    return pd.concat(rows, ignore_index=True)


def classify(spA_by_p, pid, L):
    s = spA_by_p.get(pid)
    if s is None:
        return "none"
    hit = s[(s.start <= L) & (s.end >= L)]
    if not len(hit):
        return "none"
    r = hit.iloc[-1]
    if r.kind == "unseen_signing":
        return "orphan_waive_backfill"
    if r.kind == "implicit_nba_games":
        return "implicit_spell_until_later_nba_game"
    june30 = season_end_june30(season_of_date(pd.Timestamp(r.start)))
    if pd.Timestamp(r.end) > june30:
        return "extended_by_later_nba_games"
    return "other:" + str(r.closed_by)


def predict(df, target):
    art = pickle.load(open(ROOT / "models" / "artifacts" / f"{target}.pkl", "rb"))
    d = df.copy()
    for p in "GFC":
        d["pos_" + p] = d.POSITION.fillna("").str.contains(p).astype(int)
    d["exit7"] = 0
    return predict_spec(art["spec"], d, target)


def pops(df):
    """Cohort masks exactly as train.load()."""
    base = (df.at_risk == 1) & (df.days_to_end >= 0)
    return dict(tw=base & (df.twoway_eligible_approx == 1) & (df.days_to_deadline >= 0),
                any=base, debut=base & (df.nba_games_prior == 0))


def compare(B, out_json):
    A = pd.read_parquet(PROC / "snapshots.parquet")
    A = A[A.season.isin(B.season.unique()) & A.landmark.isin(B.landmark.unique())]
    key = ["PLAYER_ID", "landmark"]
    J = A.merge(B, on=key, how="outer", suffixes=("_A", "_B"), indicator=True)
    spA = pd.read_parquet(PROC / "contract_spells.parquet")
    spA_by_p = {p: g for p, g in spA.groupby("PLAYER_ID")}
    res = dict(generated_at=datetime.now(timezone.utc).isoformat(), status="diagnostic",
               definition=__doc__.split("Usage:")[0].strip(), seasons=sorted(B.season.unique().tolist()),
               n_landmarks=int(B.landmark.nunique()), n_player_landmarks_A=int(len(A)), n_player_landmarks_B=int(len(B)),
               rows_only_in_A=int((J._merge == "left_only").sum()), rows_only_in_B=int((J._merge == "right_only").sum()))
    both = J[J._merge == "both"].copy()
    # cohort membership
    Aa = both[[c for c in both.columns if c.endswith("_A")] + key].rename(columns=lambda c: c[:-2] if c.endswith("_A") else c)
    Bb = both[[c for c in both.columns if c.endswith("_B")] + key].rename(columns=lambda c: c[:-2] if c.endswith("_B") else c)
    pa, pb = pops(Aa), pops(Bb)
    cohort = {}
    for k in pa:
        a, b = pa[k].values, pb[k].values
        cohort[k] = dict(A=int(a.sum()), B=int(b.sum()), both=int((a & b).sum()), only_A=int((a & ~b).sum()),
                         only_B=int((~a & b).sum()),
                         distinct_players_changed=int(both.loc[a != b, "PLAYER_ID"].nunique()))
    res["cohort"] = cohort
    flip = (Aa.at_risk.values != Bb.at_risk.values)
    reasons = [classify(spA_by_p, int(p), pd.Timestamp(L)) if ar == 0 else "B_contracted:" + str(cs)
               for p, L, ar, cs in zip(both.PLAYER_ID[flip], both.landmark[flip], Aa.at_risk[flip], Bb.contract_status[flip])]
    res["at_risk_flips"] = dict(n=int(flip.sum()), by_reason=pd.Series(reasons).value_counts().to_dict() if reasons else {},
                                by_season=both[flip].groupby("season_A").size().to_dict())
    # every model input
    feat = {}
    for c in T.NUM:
        if c.startswith("pos_"):
            continue
        a = pd.to_numeric(Aa[c], errors="coerce").values.astype(float); b = pd.to_numeric(Bb[c], errors="coerce").values.astype(float)
        diff = ~((np.isclose(a, b, rtol=0, atol=1e-9)) | (np.isnan(a) & np.isnan(b)))
        feat[c] = dict(rows_differ=int(diff.sum()), share=float(diff.mean()),
                       max_abs=float(np.nanmax(np.abs(a - b))) if diff.any() else 0.0,
                       seasons=sorted(both.loc[diff, "season_A"].unique().tolist()))
    res["features"] = {k: v for k, v in feat.items()}
    res["features_identical"] = [k for k, v in feat.items() if v["rows_differ"] == 0]
    # final probabilities from the frozen production models on the rows each version would score
    probs = {}
    for target in ("twS", "anyS", "debutS", "tw30", "any30"):
        pop = T.TARGETS[target]["pop"]
        m = pa[pop].values & pb[pop].values
        if not m.any():
            continue
        p_a = predict(Aa[m], target); p_b = predict(Bb[m], target)
        d = p_b - p_a
        probs[target] = dict(rows_scored_in_both=int(m.sum()), rows_changed_gt_0_1pp=int((np.abs(d) > 0.001).sum()),
                             mean_abs_pp=float(100 * np.abs(d).mean()), max_abs_pp=float(100 * np.abs(d).max()),
                             p99_abs_pp=float(100 * np.quantile(np.abs(d), 0.99)))
    res["production_probability_change"] = probs
    # Lee's historical rows
    lee = both[both.PLAYER_ID == 1631253]
    res["lee_rows"] = int(len(lee))
    res["lee_rows_status_diff"] = int((lee.at_risk_A != lee.at_risk_B).sum())
    # per-landmark slot comparison
    sl = both.groupby("landmark").agg(A=("open_slots_A", "first"), B=("open_slots_B", "first"), season=("season_A", "first"))
    sl["d"] = sl.B - sl.A
    res["open_slots"] = dict(landmarks_differ=int((sl.d != 0).sum()), mean_diff=float(sl.d.mean()), min=int(sl.d.min()),
                             max=int(sl.d.max()), by_season=sl.groupby("season").d.agg(["mean", "min", "max"]).round(2).to_dict("index"))
    Path(out_json).write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seasons", default=",".join(HIST_SEASONS))
    ap.add_argument("--every", type=int, default=1)
    ap.add_argument("--variant", default="B1")
    ap.add_argument("--compare-only", action="store_true")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"pit_{a.variant}.parquet"
    if not a.compare_only:
        B = build_B(a.seasons.split(","), a.every, a.variant)
        B.to_parquet(path, index=False)
    B = pd.read_parquet(path)
    r = compare(B, ROOT / "docs" / f"pit-ab-results{'' if a.variant == 'B1' else '-' + a.variant}.json")
    print(json.dumps({k: r[k] for k in ("cohort", "at_risk_flips", "production_probability_change", "open_slots")}, indent=1, default=str))


if __name__ == "__main__":
    main()
