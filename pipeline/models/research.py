"""'NBA의 선택 공식' — descriptive research on who gets NBA contracts out of the G League.

Unit: player-season, taken at the first landmark >= 42 days into the season where the
player is at risk (no NBA contract) and has >= 5 G League games. Outcome: new NBA contract
(any type) or new two-way contract before season end / deadline. Seasons 2017-18..2025-26.
All numbers are observational associations, not causal effects.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
PROC = ROOT / "data" / "processed"


def wilson(k, n, z=1.645):
    if n == 0:
        return (np.nan, np.nan)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (c - h, c + h)


def rate_table(df, col, y="anyS", order=None):
    rows = []
    for k, g in df.groupby(col, observed=True):
        n, e = len(g), int(g[y].sum())
        lo, hi = wilson(e, n)
        rows.append(dict(group=str(k), n=n, events=e, rate=e / n if n else np.nan, lo=lo, hi=hi))
    r = pd.DataFrame(rows)
    if order is not None:
        r["o"] = r.group.map({str(o): i for i, o in enumerate(order)}); r = r.sort_values("o").drop(columns="o")
    return r.round(4).to_dict("records")


def player_seasons():
    S = pd.read_parquet(PROC / "snapshots.parquet")
    S = S[(S.at_risk == 1) & (S.observed == 1) & (S.GP >= 5) & (S.days_since_start >= 42)]
    S = S.sort_values("landmark").groupby(["PLAYER_ID", "season"]).head(1)
    return S


def main():
    P = player_seasons()
    out = {"unit": "player-season at first at-risk landmark >=42 days into season with >=5 GP",
           "n": int(len(P)), "events_any": int(P.anyS.sum()), "events_tw": int(P.twS.sum())}
    P["age_band"] = pd.cut(P.age, [0, 22, 24, 26, 28, 30, 50], labels=["≤22", "23-24", "25-26", "27-28", "29-30", "31+"], right=True)
    out["age"] = rate_table(P, "age_band")
    P["pos_group"] = P.POSITION.fillna("?").str.split("-").str[0]
    out["position"] = rate_table(P[P.pos_group.isin(["Guard", "Forward", "Center"])], "pos_group")
    P["pts_band"] = pd.qcut(P.pts36, 5, labels=["하위 20%", "20-40%", "40-60%", "60-80%", "상위 20%"])
    out["pts36_quintile"] = rate_table(P, "pts_band")
    P["ts_band"] = pd.qcut(P.ts, 5, labels=["하위 20%", "20-40%", "40-60%", "60-80%", "상위 20%"])
    out["ts_quintile"] = rate_table(P, "ts_band")
    usg_hi = P.usg >= P.usg.median(); ts_hi = P.ts >= P.ts.median()
    P["usg_ts"] = np.select([~usg_hi & ts_hi, usg_hi & ts_hi, ~usg_hi & ~ts_hi, usg_hi & ~ts_hi],
                            ["저점유·고효율", "고점유·고효율", "저점유·저효율", "고점유·저효율"], "")
    out["usage_efficiency"] = rate_table(P, "usg_ts")
    P["fg3_profile"] = np.select([(P.fg3_eb >= P.fg3_eb.median()) & (P.fg3a36 >= P.fg3a36.median()),
                                  (P.fg3_eb >= P.fg3_eb.median()), (P.fg3a36 >= P.fg3a36.median())],
                                 ["정확도↑·시도↑", "정확도↑·시도↓", "정확도↓·시도↑"], "정확도↓·시도↓")
    out["three_point_profile"] = rate_table(P, "fg3_profile")
    P["tall_shooter"] = np.where((P.height_in >= 79) & (P.fg3_eb >= P.fg3_eb.quantile(0.6)) & (P.fg3a36 >= 5),
                                 "장신 슈터(6-7 이상)", "그 외")
    out["tall_shooter"] = rate_table(P, "tall_shooter")
    P["draft_status"] = np.where(P.drafted == 1, "드래프트 지명", "미지명")
    out["draft"] = rate_table(P, "draft_status")
    P["nba_exp"] = np.where(P.nba_games_prior > 0, "NBA 출전 경험 있음", "NBA 출전 경험 없음")
    out["nba_experience"] = rate_table(P, "nba_exp")
    P["intl_noexp"] = np.select([(P.intl == 1) & (P.nba_games_prior == 0), (P.intl == 0) & (P.nba_games_prior == 0)],
                                ["해외 국적·NBA 경험 없음", "미국 국적·NBA 경험 없음"], "NBA 경험 있음")
    out["international"] = rate_table(P, "intl_noexp")
    # top scorers who did not get a contract ("MVP-level" proxy: top 10 by pts36, >= 20 mpg)
    top = P[P.mpg >= 20].sort_values("pts36", ascending=False).groupby("season").head(10)
    out["top_scorers"] = dict(n=int(len(top)), events=int(top.anyS.sum()), rate=float(top.anyS.mean()),
                              mean_age_signed=float(top[top.anyS == 1].age.mean()),
                              mean_age_unsigned=float(top[top.anyS == 0].age.mean()),
                              share_with_nba_exp=float((top.nba_games_prior > 0).mean()))
    out["pts_vs_contract_corr"] = float(P[["pts36", "anyS"]].corr().iloc[0, 1])
    out["fg3pct_vs_contract_corr"] = float(P[["fg3_eb", "anyS"]].corr().iloc[0, 1])
    out["fg3a_vs_contract_corr"] = float(P[["fg3a36", "anyS"]].corr().iloc[0, 1])
    # signings by month (all new contracts by at-risk G League players)
    ev = pd.read_parquet(PROC / "signing_events.parquet")
    gl_ids = set(pd.read_parquet(PROC / "gl_games.parquet", columns=["PLAYER_ID"]).PLAYER_ID)
    cal = pd.read_parquet(PROC / "calendar.parquet").set_index("season")
    ev = ev[ev.new & ev.PLAYER_ID.isin(gl_ids)].copy()
    ev = ev[[cal.loc[s, "gl_first"] <= d <= cal.loc[s, "nba_last"] if s in cal.index else False
             for s, d in zip(ev.season, ev.date)]]
    ev["month"] = ev.date.dt.month
    mon = ev[ev.season < "2026-27"].groupby(["month", "event"]).size().unstack(fill_value=0)
    out["signings_by_month"] = {int(k): {kk: int(vv) for kk, vv in v.items()} for k, v in mon.T.to_dict().items()}
    per = ev[ev.season < "2026-27"].groupby(["season", "event"]).size().unstack(fill_value=0)
    out["signings_by_season"] = {k: {kk: int(vv) for kk, vv in v.items()} for k, v in per.T.to_dict().items()}
    # slot expansion: two-way rate among at-risk eligible player-seasons, 2-slot vs 3-slot era
    E = P[P.twoway_eligible_approx == 1]
    out["slot_era"] = rate_table(E.assign(era=np.where(E.slots3 == 1, "3명 정원(2023-24~)", "2명 정원(~2022-23)")),
                                 "era", y="twS")
    (ROOT / "data" / "processed" / "research.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k in ("n", "events_any", "events_tw", "usage_efficiency", "slot_era", "top_scorers")}, ensure_ascii=False, indent=1, default=float))


if __name__ == "__main__":
    main()
