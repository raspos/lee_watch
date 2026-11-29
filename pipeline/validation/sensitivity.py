"""Sensitivity of Lee's season two-way probability (docs/datalab-protocol.md §4). Research only.

  python -m pipeline.validation.sensitivity
Writes docs/sensitivity-results.json. Production artifacts and published values are untouched.
"""
from __future__ import annotations

import json
import pickle
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.features import snapshots as SN
from pipeline.models import train as T
from pipeline.models.production import fit_spec, predict_spec
from pipeline.models import candidates as CA

ROOT = Path(__file__).resolve().parents[2]
PROC = ROOT / "data" / "processed"
VAL = ROOT / "data" / "validation"
LEE = 1631253


def prod_pred(row, target="twS"):
    art = pickle.load(open(ROOT / "models" / "artifacts" / f"{target}.pkl", "rb"))
    r = row.copy()
    for p in "GFC":
        r["pos_" + p] = r.POSITION.fillna("").str.contains(p).astype(int)
    return float(predict_spec(art["spec"], r, target)[0])


def with_pos(df):
    df = df.copy()
    for p in "GFC":
        df["pos_" + p] = df.POSITION.fillna("").str.contains(p).astype(int)
    return df


def uncertain_flags(S, sp):
    """Row-level flags for at-risk rows whose status/eligibility rests on a reconstruction."""
    S = S.copy()
    spp = {p: g for p, g in sp.groupby("PLAYER_ID")}
    orphan = sp[sp.kind == "unseen_signing"]
    o_by = {p: g.end.values for p, g in orphan.groupby("PLAYER_ID")}
    near = []
    for p, L in zip(S.PLAYER_ID, S.landmark):
        e = o_by.get(p)
        near.append(bool(e is not None and ((e > np.datetime64(L)) & (e <= np.datetime64(L + pd.Timedelta(days=150)))).any()))
    S["u_orphan_after"] = near           # a later waiver whose signing row is missing: was he signed at L?
    S["u_eligibility_edge"] = S.nba_seasons_prior.isin([3, 4])
    return S


def main():
    S = pd.read_parquet(PROC / "snapshots.parquet")
    sp = pd.read_parquet(PROC / "contract_spells.parquet")
    latest = json.loads((ROOT / "web" / "public" / "data" / "latest.json").read_text(encoding="utf-8"))
    today = pd.Timestamp(latest["data_date"])
    lee = S[(S.PLAYER_ID == LEE) & (S.landmark == today)]
    assert len(lee) == 1, "no Lee snapshot for the published date"
    base = prod_pred(lee)
    rows = [dict(key="base", ko="현재 공개 모형 v1.0", en="Published v1.0", p=base)]
    hist = S[(S.observed == 1)]
    # 1. uncertain cohort exclusion / inclusion (refit M2 through 2025-26, research only)
    H = uncertain_flags(hist, sp)
    tw = CA.cohort(H, "tw")
    unc = tw.u_orphan_after | tw.u_eligibility_edge
    m_ex = fit_spec("M2", tw[~unc], "twS")
    m_all = fit_spec("M2", tw, "twS")
    rows.append(dict(key="refit_same", ko="같은 자료로 다시 학습(기준선)", en="Refit on the same data (reference)", p=float(predict_spec(m_all, with_pos(lee), "twS")[0])))
    rows.append(dict(key="refit_exclude_uncertain", ko=f"불확실 집단 제외 학습({int(unc.sum()):,}행 제외)", en=f"Refit without uncertain rows ({int(unc.sum()):,} dropped)",
                     p=float(predict_spec(m_ex, with_pos(lee), "twS")[0])))
    # include rows v1.0 treated as contracted only through a reconstructed spell
    A0 = hist[(hist.at_risk == 0) & hist.contract_status.isin(["unseen_signing", "implicit_nba_games"])].copy()
    A0["at_risk"] = 1
    tw_inc = pd.concat([tw, CA.cohort(A0, "tw")], ignore_index=True)
    m_inc = fit_spec("M2", tw_inc, "twS")
    rows.append(dict(key="refit_include_reconstructed", ko=f"재구성 계약 구간 선수 포함 학습(+{len(tw_inc) - len(tw):,}행)",
                     en=f"Refit including players contracted only via reconstructed spells (+{len(tw_inc) - len(tw):,} rows)",
                     p=float(predict_spec(m_inc, with_pos(lee), "twS")[0])))
    # 2. RealGM-disputed values (AST +1 on 11-10 and 11-11, REB/DREB +1 on 11-13)
    gl, nba, m, spl, cal, bios = SN.load_inputs()
    g2 = gl.copy()
    for d, cols in (("2026-11-10", ["AST"]), ("2026-11-11", ["AST"]), ("2026-11-13", ["REB", "DREB"])):
        msk = (g2.PLAYER_ID == LEE) & (g2.GAME_DATE == pd.Timestamp(d))
        for c in cols:
            g2.loc[msk, c] += 1
    S2, _ = SN.compute(g2, nba, m, spl, cal, bios, landmarks={"2026-27": [today]}, quiet=True,
                       priors_override=json.loads((PROC / "priors.json").read_text()))
    rows.append(dict(key="realgm_values", ko="RealGM 기록 3개 반영(어시스트 +2, 리바운드 +1)", en="RealGM values for 3 disputed fields (AST +2, REB +1)",
                     p=prod_pred(S2[S2.PLAYER_ID == LEE])))
    # 3. open slots ± the largest look-ahead difference seen in the A/B audit
    pit = json.loads((ROOT / "docs" / "pit-ab-results.json").read_text(encoding="utf-8")) if (ROOT / "docs" / "pit-ab-results.json").exists() else None
    dmax = max(abs(pit["open_slots"]["min"]), abs(pit["open_slots"]["max"])) if pit else 4
    for dd in (-dmax, dmax):
        x = lee.copy(); x["open_slots"] = x.open_slots + dd
        rows.append(dict(key=f"open_slots_{dd:+d}", ko=f"투웨이 공석 {dd:+d}개", en=f"Open two-way slots {dd:+d}", p=prod_pred(x)))
    # 4. cutoff date ±1 day
    S3, _ = SN.compute(gl, nba, m, spl, cal, bios, landmarks={"2026-27": [today - pd.Timedelta(days=1), today + pd.Timedelta(days=1)]},
                       quiet=True, priors_override=json.loads((PROC / "priors.json").read_text()))
    for L, ko, en in ((today - pd.Timedelta(days=1), "관측일 하루 전", "Landmark one day earlier"), (today + pd.Timedelta(days=1), "관측일 하루 뒤(새 경기 없음)", "Landmark one day later (no new game)")):
        rows.append(dict(key=str(L.date()), ko=ko, en=en, p=prod_pred(S3[(S3.PLAYER_ID == LEE) & (S3.landmark == L)])))
    # 5. v1.1 candidates refit through 2025-26
    lee4 = CA.apply_ft_rule(S[(S.PLAYER_ID == LEE) & (S.season == "2026-27")], gl)
    lee4 = lee4[lee4.landmark == today]
    for c, f, li in (("C1", "snap_C1", lee), ("C2", "snap_C2", lee), ("C3", "pit_B1", lee), ("C4", "snap_C4", lee4), ("C5", "snap_C5", lee4)):
        p = VAL / f"{f}.parquet"
        if not p.exists():
            continue
        D = CA.cohort(pd.read_parquet(p), "tw")
        mm = fit_spec("M2", D, "twS")
        names = {"C1": ("계약 상태 수정", "Contract-state fix"), "C2": ("계약 자격 개선", "Eligibility fix"), "C3": ("미래 정보 차단", "Look-ahead removed"),
                 "C4": ("슈팅 변수 개선", "FT-rule shooting"), "C5": ("전부 반영", "All changes")}[c]
        rows.append(dict(key=c, ko=f"v1.1 후보 {c} {names[0]}", en=f"v1.1 candidate {c} {names[1]}", p=float(predict_spec(mm, with_pos(li), "twS")[0])))
    res = dict(generated_at=datetime.now(timezone.utc).isoformat(), data_date=latest["data_date"], base=base, published=latest["lee"]["twS"], rows=rows,
               uncertain_rows=int(unc.sum()), tw_rows=int(len(tw)),
               note_ko="연구용 재학습 결과이며 공개 확률을 바꾸지 않습니다. 같은 자료 재학습 값과 공개값의 차이는 학습 시점·내부 교차검증 차이입니다.",
               note_en="Research refits; the published probability is unchanged. The gap between the same-data refit and the published value reflects refit noise.")
    (ROOT / "docs" / "sensitivity-results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for r in rows:
        print(f"{r['p']:.4f}  {r['p'] - base:+.4f}  {r['ko']}")


if __name__ == "__main__":
    main()
