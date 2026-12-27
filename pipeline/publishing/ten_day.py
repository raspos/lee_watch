"""10-day contract card. Runs after export.main(), writes web/public/data/ten-day.json.

The registered model failed its 2025-26 check (docs/ten-day-protocol.md), so no personal probability is
published. The card shows only what happened: of past unsigned G League players at the same point of the
season, the share who then signed a 10-day deal between Jan 5 and the end of the regular season.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone

import pandas as pd

from pipeline.models.ten_day import CAL, PROC, outcome, window_start
from pipeline.publishing.export import CURRENT, WEB


def wilson(k, n, z=1.96):
    p = k / n; d = 1 + z * z / n; c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def history() -> pd.DataFrame:
    """Unsigned G League players at every past landmark, with the 10-day outcome. Few columns: small memory."""
    H = pd.read_parquet(PROC / "snapshots.parquet", columns=["PLAYER_ID", "season", "landmark", "days_to_end", "days_since_start"],
                        filters=[("at_risk", "==", 1), ("observed", "==", 1), ("days_to_end", ">=", 0)]).reset_index(drop=True)
    H["ten10S"] = outcome(H, pd.read_parquet(PROC / "movement.parquet", columns=["PLAYER_ID", "event", "date"]))
    return H


def base_rate(H: pd.DataFrame, day: int) -> dict:
    """Each player-season once: its first unsigned observation within 7 days of this point of the season."""
    W = H[(H.days_since_start - day).abs() <= 7].sort_values("landmark").drop_duplicates(["PLAYER_ID", "season"])
    k, n = int(W.ten10S.sum()), int(len(W))
    if not n:
        return None
    lo, hi = wilson(k, n)
    return dict(rate=round(k / n, 4), lo=round(lo, 4), hi=round(hi, 4), signed=k, player_seasons=n)


def main():
    latest = json.loads((WEB / "latest.json").read_text(encoding="utf-8"))
    date, start = latest["data_date"], window_start(CURRENT)
    cal = pd.read_parquet(PROC / "calendar.parquet").set_index("season")
    day = int((pd.Timestamp(date) - cal.loc[CURRENT, "gl_first"]).days)
    test = json.loads((CAL / "final_test.json").read_text())
    in_pool = bool(latest.get("lee") and latest["lee"].get("anyS") is not None)
    out = dict(updated_at=datetime.now(timezone.utc).isoformat(), data_date=date, window_start=str(start.date()),
               days_to_start=int((start - pd.Timestamp(date)).days), season_day=day,
               base=base_rate(history(), day) if in_pool else None,
               model=dict(published=False, test_season=test["season"], bss=round(test["metrics"]["bss"], 4), cal_slope=round(test["metrics"]["cal_slope"], 2)))
    (WEB / "ten-day.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("ten-day", date, "day", day, out["base"])


if __name__ == "__main__":
    main()
