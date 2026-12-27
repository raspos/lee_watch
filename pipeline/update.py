"""Daily update (GitHub Actions or local). Never retrains or re-selects the model.

1-6  collect current-season G League/NBA game logs, movement, call-ups, two-way tracker, ages, new bios
7    rebuild processed tables (frozen history + current season)
8    contract spells & calendar
9    point-in-time snapshots
10   predict with frozen artifacts, append to the permanent prediction log, export site JSON
11   share image
12   DATA LAB: exact explanation, model parameters, simulator context, backtest tables, audit summary
     (a failure here never blocks the forecast; the page hides any explanation that does not match)
Exit code 0 even when no new game is found; the export simply re-states the day's values.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

from pipeline.collectors import callups, gamelogs
from pipeline.collectors.http import fetch, gl, rows, RAW

ROOT = Path(__file__).resolve().parents[1]
CURRENT = "2026-27"


def collect():
    for league, types in (("20", gamelogs.GL_TYPES), ("00", gamelogs.NBA_TYPES)):
        for stype in types:
            for pot in ("P", "T"):
                if league == "00" and pot == "T":
                    continue
                gamelogs.pull(league, CURRENT, stype, pot, refresh=True)
    fetch("https://stats.nba.com/js/data/playermovement/NBA_Player_Movement.json", "movement",
          "NBA_Player_Movement", refresh=True)
    callups.parse_callups(refresh_current=True)
    callups.parse_twoway_tracker(refresh=True)
    for st in ("Regular Season", "Showcase"):
        gl("leaguedashplayerbiostats", {"LeagueID": "20", "PerMode": "Totals", "Season": CURRENT, "SeasonType": st},
           "biostats", f"{CURRENT}_{st.replace(' ', '')}", refresh=True)
    gl("playerindex", {"LeagueID": "20", "Season": CURRENT, "Historical": 1}, "index_current", "gl_playerindex", refresh=True)
    # bios for players new this season (birthdate, position)
    hist = pd.read_parquet(ROOT / "data" / "historical" / "bios.parquet")
    known = set(hist.PERSON_ID)
    cur = rows(json.loads((RAW / "gamelog_gl" / f"P_{CURRENT}_Showcase.json").read_text(encoding="utf-8")))
    try:
        cur += rows(json.loads((RAW / "gamelog_gl" / f"P_{CURRENT}_RegularSeason.json").read_text(encoding="utf-8")))
    except Exception:
        pass
    new = sorted({r["PLAYER_ID"] for r in cur} - known)[:80]
    extra = []
    for pid in new:
        try:
            r = rows(gl("commonplayerinfo", {"LeagueID": "20", "PlayerID": pid}, "bios", str(pid)))
            if r:
                extra.append(r[0])
        except Exception as e:
            print("bio", pid, e)
    print("new bios", len(extra))


def main():
    if "--no-collect" not in sys.argv:
        collect()
    from pipeline.cleaners import build_db
    from pipeline.features import snapshots, status
    from pipeline.publishing import export, og
    build_db.build()
    status.main()
    snapshots.build()
    export.main()
    og.main()
    try:
        from pipeline.publishing import ten_day
        ten_day.main()
    except Exception as e:  # separate product: a failure hides the card (date mismatch), never blocks v1.0
        import traceback
        traceback.print_exc()
        print("10-day export failed:", e)
    try:
        from pipeline.publishing import datalab
        from pipeline.validation import summary
        datalab.main()
        summary.main()
    except Exception as e:  # never block the daily forecast
        import traceback
        traceback.print_exc()
        print("DATA LAB export failed:", e)
    # publication gate: severe data errors stop here (no commit, no deploy, last validated site stays)
    from pipeline.validation import daily_checks
    daily_checks.main()


if __name__ == "__main__":
    main()
