"""Collect league-wide player & team game logs (G League + NBA).

G League: LeagueID=20, NBA: LeagueID=00 (served by the same stats host).
Season types are verified by the SEASON_ID prefix on returned rows because the
API silently falls back to another type for unknown values.
"""
from __future__ import annotations

import json
import sys

from pipeline.collectors.http import gl, rows, RAW

SEASONS = [f"{y}-{str(y + 1)[2:]}" for y in range(2017, 2027)]
GL_TYPES = {"Regular Season": "2", "Showcase": "5", "Playoffs": "4"}
NBA_TYPES = {"Regular Season": "2", "Playoffs": "4"}


def pull(league: str, season: str, stype: str, pot: str, refresh=False):
    bucket = f"gamelog_{'gl' if league == '20' else 'nba'}"
    name = f"{pot}_{season}_{stype.replace(' ', '')}"
    data = gl("leaguegamelog", {"Counter": 0, "Direction": "DESC", "LeagueID": league,
                                "PlayerOrTeam": pot, "Season": season,
                                "SeasonType": stype, "Sorter": "DATE"},
              bucket, name, refresh)
    return rows(data)


def main(refresh_current=False):
    report = []
    for league, types in (("20", GL_TYPES), ("00", NBA_TYPES)):
        for season in SEASONS:
            for stype, prefix in types.items():
                for pot in ("P", "T"):
                    cur = season == SEASONS[-1]
                    rs = pull(league, season, stype, pot, refresh=refresh_current and cur)
                    ok = [r for r in rs if str(r["SEASON_ID"]).startswith(prefix)]
                    report.append({"league": league, "season": season, "type": stype,
                                   "pot": pot, "rows": len(rs), "matching_prefix": len(ok),
                                   "prefixes": sorted({str(r['SEASON_ID'])[0] for r in rs})})
                    print(report[-1], flush=True)
    (RAW / "gamelog_manifest.json").write_text(json.dumps(report, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(refresh_current="--refresh" in sys.argv)
