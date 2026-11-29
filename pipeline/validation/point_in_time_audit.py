"""Diagnostic for v1.0 contract-state look-ahead, not a model refit.

Run after building processed tables:
    python -m pipeline.validation.point_in_time_audit --per-season 2
This writes docs/point-in-time-audit-results.json without changing model or predictions.
The prefix version is not assumed to be ground truth: differences show dependence
on records dated after the cutoff, and require adjudication with dated sources.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.features.status import build_spells, load, PROC, REGIME

ROOT = Path(__file__).resolve().parents[2]


def active(spells, day):
    return spells[(spells.start <= day) & (spells.end >= day)]


def states(spells, day):
    # Same last-row rule as contracted_on().
    return active(spells, day).drop_duplicates("PLAYER_ID", keep="last").set_index("PLAYER_ID").kind.to_dict()


def tw_slots(spells, day, season):
    # Deliberately mirrors v1.0, including its known conversion/overlap weaknesses.
    a = active(spells, day)
    tw = a.kind.str.startswith("sign_two_way") & ~a.kind.str.contains("converted")
    return int(30 * REGIME[season]["slots"] - tw.sum())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--per-season", type=int, default=2)
    args = parser.parse_args()
    if args.per_season < 1:
        parser.error("--per-season must be positive")
    m, nba, gl = load()
    snapshots = pd.read_parquet(PROC / "snapshots.parquet")
    full = build_spells(m, nba)
    results = []
    for season, grp in snapshots[snapshots.season < "2026-27"].groupby("season"):
        dates = sorted(pd.to_datetime(grp.landmark.unique()))
        if not dates:
            continue
        indices = sorted(set(np.linspace(0, len(dates)-1, min(len(dates), args.per_season), dtype=int)))
        for i in indices:
            day = pd.Timestamp(dates[i])
            # Contract events on day L are included per v1.0; NBA games on L are
            # excluded, since their results may not have been available at prediction.
            prefix = build_spells(m[m.date <= day].copy(), nba[nba.GAME_DATE < day].copy())
            a, b = states(full, day), states(prefix, day)
            pids = sorted(set(grp.loc[grp.landmark == day, "PLAYER_ID"].astype(int)))
            diffs = [dict(player_id=p, full_status=a.get(p), prefix_status=b.get(p))
                     for p in pids if a.get(p) != b.get(p)]
            flips = [d for d in diffs if (d["full_status"] is None) != (d["prefix_status"] is None)]
            results.append(dict(season=season, landmark=day.strftime("%Y-%m-%d"), n_players=len(pids),
                                status_differences=len(diffs), eligibility_pool_flips=len(flips),
                                full_open_slots=tw_slots(full, day, season),
                                prefix_open_slots=tw_slots(prefix, day, season),
                                differing_players=diffs))
            print(season, day.date(), len(diffs), len(flips), flush=True)
    n = sum(r["n_players"] for r in results)
    flips = sum(r["eligibility_pool_flips"] for r in results)
    result = dict(generated_at=datetime.now(timezone.utc).isoformat(), status="diagnostic_only",
                  scope="historical contract-state and vacancy prefix test; not a full feature audit",
                  n_landmarks=len(results), n_player_landmarks=n,
                  eligibility_pool_flips=flips, eligibility_pool_flip_rate=flips/n if n else None,
                  open_slot_mismatch_landmarks=sum(r["full_open_slots"] != r["prefix_open_slots"] for r in results),
                  rows=results)
    out = ROOT / "docs" / "point-in-time-audit-results.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print("wrote", out)


if __name__ == "__main__":
    main()
