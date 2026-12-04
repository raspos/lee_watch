"""Two-way slot audit (DATA LAB, 2026-12-04).

v1.0 counts filled two-way slots as active spells whose kind starts with sign_two_way and is not
"+converted". The official movement feed's ContractConverted rows go both ways: 104 of 139 are
conversions TO a two-way contract (e.g. Exhibit 10 -> two-way), which v1.0 drops from the count,
and players whose only row is such a conversion get a non-two-way "convert" spell.

This module recounts filled slots with the conversion direction read from the description, using
only events dated on or before each landmark, and compares with the official tracker for today.
  python -m pipeline.validation.twoway_slots    -> docs/twoway-slots-audit.json
Read-only: v1.0 inputs are not changed.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
PROC = ROOT / "data" / "processed"


def conversions(m: pd.DataFrame) -> pd.DataFrame:
    c = m[m.event == "convert"][["PLAYER_ID", "date", "TRANSACTION_DESCRIPTION"]].copy()
    c["to_two_way"] = c.TRANSACTION_DESCRIPTION.str.contains("to a Two-Way", case=False)
    return c


def two_way_on(sp: pd.DataFrame, conv: pd.DataFrame, L: pd.Timestamp) -> set:
    """Player IDs holding a two-way contract on L (corrected rule)."""
    act = sp[(sp.start <= L) & (sp.end >= L)]
    cv = conv[conv.date <= L].sort_values("date").drop_duplicates("PLAYER_ID", keep="last").set_index("PLAYER_ID")
    out = set()
    for r in act.itertuples():
        k = str(r.kind)
        last = cv.loc[r.PLAYER_ID] if r.PLAYER_ID in cv.index else None
        conv_in_spell = last is not None and pd.Timestamp(last.date) >= pd.Timestamp(r.start)
        if conv_in_spell:
            if bool(last.to_two_way):
                out.add(int(r.PLAYER_ID))
        elif k.startswith("sign_two_way") or k == "tracker_two_way":
            out.add(int(r.PLAYER_ID))
    return out


def v10_count(sp, L):
    a = sp[(sp.start <= L) & (sp.end >= L)]
    return int((a.kind.str.startswith("sign_two_way") & ~a.kind.str.contains("converted")).sum())


def main():
    sp = pd.read_parquet(PROC / "contract_spells.parquet")
    m = pd.read_parquet(PROC / "movement.parquet")
    S = pd.read_parquet(PROC / "snapshots.parquet", columns=["season", "landmark", "open_slots"])
    conv = conversions(m)
    from pipeline.features.status import REGIME
    lms = S.drop_duplicates("landmark")
    rows = []
    for r in lms.itertuples():
        L = pd.Timestamp(r.landmark)
        cap = 30 * REGIME[r.season]["slots"]
        hist_sp = sp[sp.kind != "tracker_two_way"]
        rows.append(dict(season=r.season, landmark=str(L.date()), v10_open=int(r.open_slots), v10_filled=v10_count(hist_sp, L),
                         corrected_filled=len(two_way_on(hist_sp, conv, L)), cap=cap))
    df = pd.DataFrame(rows)
    df["corrected_open"] = df.cap - df.corrected_filled
    df["diff"] = df.corrected_open - df.v10_open
    today = df.landmark.max()
    trk = pd.read_csv(PROC / "twoway_tracker.csv")
    L = pd.Timestamp(today)
    cur_ids = two_way_on(sp, conv, L)                           # with tracker spells (current season)
    cur_feed = two_way_on(sp[sp.kind != "tracker_two_way"], conv, L)
    res = dict(generated_at=datetime.now(timezone.utc).isoformat(), date=today,
               conversions=dict(total=int(len(conv)), to_two_way=int(conv.to_two_way.sum()), to_nba=int((~conv.to_two_way).sum())),
               today=dict(tracker_filled=int(len(trk)), v10_model_open_slots=int(df[df.landmark == today].v10_open.iloc[0]),
                          v10_filled_from_feed=int(df[df.landmark == today].v10_filled.iloc[0]),
                          corrected_filled_from_feed=len(cur_feed), corrected_filled_with_tracker=len(cur_ids),
                          cap=int(df[df.landmark == today].cap.iloc[0])),
               by_season=df.groupby("season").agg(v10_open_mean=("v10_open", "mean"), corrected_open_mean=("corrected_open", "mean"),
                                                  diff_mean=("diff", "mean"), diff_min=("diff", "min"), diff_max=("diff", "max"),
                                                  negative_corrected_open=("corrected_open", lambda s: int((s < 0).sum()))).round(2).reset_index().to_dict("records"),
               note="Corrected open slots can go below zero when spells overlap (unclosed old two-way spells); those landmarks flag remaining reconstruction error.")
    (ROOT / "docs" / "twoway-slots-audit.json").write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(res["today"], indent=1)); print(pd.DataFrame(res["by_season"]).to_string())


if __name__ == "__main__":
    main()
