"""Contract-status reconstruction and season calendars.

contract spells: (PLAYER_ID, start, end, kind) built from the NBA official
player-movement feed, closed by waivers, and extended with NBA game
appearances. A player is "under NBA contract" on date d if any spell covers d.

Note on hindsight: the *status* on a past date is a historical fact that was
public at the time; using later movement rows to pin down when a contract
ended reconstructs that fact. It is never used as a predictive feature
beyond the status itself.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
PROC = ROOT / "data" / "processed"

SIGN_KINDS = {"sign_two_way", "sign_ten_day", "sign_standard", "sign_rest_of_season",
              "sign_rookie_scale", "sign_exhibit10", "claim", "convert"}
NEW_CONTRACT_KINDS = {"sign_two_way", "sign_ten_day", "sign_standard",
                      "sign_rest_of_season", "sign_rookie_scale", "claim"}

# Two-way slots per team and signing deadline. Sources in docs/data-audit.md.
#  - 2 slots through 2022-23, 3 from 2023-24 (2023 CBA; Wikipedia "Two-way contract",
#    Cap Crunch primer, cbaguide.com)
#  - deadline Jan 15 under 2017 CBA (Forbes 2023-06-30: "moved from 15th January
#    to 4th March"), March 4 under 2023 CBA (cbaguide.com "Cannot be signed after March 4th").
#  - 2019-20 / 2020-21 COVID calendars: rule not verified -> empirical last signing date.
REGIME = {
    "2017-18": dict(slots=2, deadline="2018-01-15", deadline_basis="rule"),
    "2018-19": dict(slots=2, deadline="2019-01-15", deadline_basis="rule"),
    "2019-20": dict(slots=2, deadline="2020-01-15", deadline_basis="rule"),
    "2020-21": dict(slots=2, deadline=None, deadline_basis="empirical"),
    # 2021-22 / 2022-23: dozens of two-way signings after Jan 15 in the official feed,
    # so the Jan 15 rule did not bind; use the empirical last in-season signing.
    "2021-22": dict(slots=2, deadline=None, deadline_basis="empirical"),
    "2022-23": dict(slots=2, deadline=None, deadline_basis="empirical"),
    "2023-24": dict(slots=3, deadline="2024-03-04", deadline_basis="rule"),
    "2024-25": dict(slots=3, deadline="2025-03-04", deadline_basis="rule"),
    "2025-26": dict(slots=3, deadline="2026-03-04", deadline_basis="rule"),
    "2026-27": dict(slots=3, deadline="2027-03-04", deadline_basis="rule"),
}


def season_end_june30(season: str) -> pd.Timestamp:
    return pd.Timestamp(f"{int(season[:4]) + 1}-06-30")


def season_of_date(d: pd.Timestamp) -> str:
    y = d.year - (1 if d.month < 7 else 0)
    return f"{y}-{str(y + 1)[2:]}"


def load():
    m = pd.read_parquet(PROC / "movement.parquet")
    nba = pd.read_parquet(PROC / "nba_games.parquet", columns=["PLAYER_ID", "GAME_DATE", "season", "game_type"])
    gl = pd.read_parquet(PROC / "gl_games.parquet")
    return m, nba, gl


def build_spells(m: pd.DataFrame, nba: pd.DataFrame) -> pd.DataFrame:
    nba_by_p = {p: g.sort_values("GAME_DATE")["GAME_DATE"].values for p, g in nba.groupby("PLAYER_ID")}
    spells = []
    for pid, ev in m[m.PLAYER_ID > 0].sort_values(["date", "Additional_Sort"]).groupby("PLAYER_ID"):
        ev = ev.reset_index(drop=True)
        open_ = None
        for _, e in ev.iterrows():
            k = e["event"]
            if k in SIGN_KINDS:
                if open_ is not None and k != "convert":
                    # new signing while open: close previous the day before
                    open_["end"] = e["date"] - pd.Timedelta(days=1)
                    open_["closed_by"] = "next_signing"
                    spells.append(open_); open_ = None
                if k == "convert" and open_ is not None:
                    open_["kind"] = open_["kind"] + "+converted"
                    continue
                open_ = dict(PLAYER_ID=pid, start=e["date"], kind=k, team=e["TEAM_ID"], end=None,
                             closed_by=None)
            elif k == "waive":
                if open_ is not None:
                    open_["end"] = e["date"]; open_["closed_by"] = "waive"
                    spells.append(open_); open_ = None
                else:
                    # waive without signing row: player was under contract before this date
                    spells.append(dict(PLAYER_ID=pid, start=pd.NaT, kind="unseen_signing",
                                       team=e["TEAM_ID"], end=e["date"], closed_by="waive_orphan"))
        if open_ is not None:
            spells.append(open_)
    sp = pd.DataFrame(spells)
    # default ends for spells never closed by a waiver
    games = nba_by_p
    ends = []
    for r in sp.itertuples():
        if r.end is not None and not pd.isna(r.end):
            ends.append(r.end); continue
        if r.kind == "sign_ten_day":
            ends.append(r.start + pd.Timedelta(days=10)); continue
        season = season_of_date(r.start)
        end = season_end_june30(season)
        # extend while the player keeps appearing in NBA games in later seasons
        g = games.get(r.PLAYER_ID)
        if g is not None:
            later = g[g > np.datetime64(r.start)]
            if len(later):
                end = max(end, season_end_june30(season_of_date(pd.Timestamp(later[-1]))))
        ends.append(end)
    sp["end"] = pd.to_datetime(ends)
    # orphan waives: we only know the contract existed before the waive; start unknown.
    # assume it began at the earlier of July 1 of that league year or 120 days before.
    o = sp["start"].isna()
    sp.loc[o, "start"] = [min(pd.Timestamp(f"{int(season_of_date(e)[:4])}-07-01"), e - pd.Timedelta(days=120))
                          for e in sp.loc[o, "end"]]
    # implicit spells from NBA game appearances not covered by any spell (e.g. pre-2015 signings)
    waives = {p: np.sort(g.date.values) for p, g in m[m.event == "waive"].groupby("PLAYER_ID")}
    cover = []
    for pid, g in nba.groupby("PLAYER_ID"):
        s_p = sp[sp.PLAYER_ID == pid]
        for season, gs in g.groupby("season"):
            d0, d1 = gs.GAME_DATE.min(), gs.GAME_DATE.max()
            covered = ((s_p.start <= d0) & (s_p.end >= d0)).any() if len(s_p) else False
            if not covered:
                # end at the last NBA game: extending to June 30 lowered the share of official
                # call-ups reconstructed as unsigned (84.2% -> 83.1%), so it was not adopted
                cover.append(dict(PLAYER_ID=pid, start=d0, end=d1, kind="implicit_nba_games",
                                  team=0, closed_by="last_game"))
    sp = pd.concat([sp, pd.DataFrame(cover)], ignore_index=True)
    return sp


def contracted_on(sp_by_p: dict, pid: int, d: pd.Timestamp) -> str | None:
    s = sp_by_p.get(pid)
    if s is None:
        return None
    hit = s[(s.start <= d) & (s.end >= d)]
    if len(hit):
        return hit.iloc[-1]["kind"]
    return None


def calendars(gl: pd.DataFrame, nba: pd.DataFrame, m: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for season, g in gl[gl.game_type != "playoffs"].groupby("season"):
        n = nba[(nba.season == season) & (nba.game_type == "regular")]
        tw = m[(m.event == "sign_two_way") & (m.season == season)]
        reg = REGIME[season]
        nba_last = n.GAME_DATE.max() if len(n) else pd.NaT
        tw_in = tw[tw.date <= nba_last] if len(n) else tw
        emp_last = tw_in.date.max() if len(tw_in) else pd.NaT
        deadline = pd.Timestamp(reg["deadline"]) if reg["deadline"] else emp_last
        rows.append(dict(season=season, gl_first=g.GAME_DATE.min(), gl_last=g.GAME_DATE.max(),
                         nba_first=n.GAME_DATE.min() if len(n) else pd.NaT,
                         nba_last=n.GAME_DATE.max() if len(n) else pd.NaT,
                         slots_per_team=reg["slots"], twoway_deadline=deadline,
                         deadline_basis=reg["deadline_basis"], empirical_last_twoway=emp_last,
                         twoway_after_deadline=int(((tw.date > deadline) & (tw.date <= nba_last)).sum()) if len(tw) else 0))
    return pd.DataFrame(rows)


CURRENT = "2026-27"


def tracker_spells(m: pd.DataFrame, gl: pd.DataFrame) -> pd.DataFrame:
    """Players on the official NBA G League Two-Way Tracker are under contract now,
    even when the movement feed misses their signing (live season only)."""
    from pipeline.cleaners.build_db import norm_name
    p = PROC / "twoway_tracker.csv"
    if not p.exists():
        return pd.DataFrame()
    tw = pd.read_csv(p)
    cur = gl[gl.season == CURRENT][["PLAYER_ID", "PLAYER_NAME"]].drop_duplicates("PLAYER_ID")
    cur["nk"] = cur.PLAYER_NAME.map(norm_name)
    mm = m.sort_values("date")[["PLAYER_ID", "PLAYER_SLUG"]].dropna().drop_duplicates("PLAYER_ID", keep="last")
    mm["nk"] = mm.PLAYER_SLUG.str.replace("-", " ").map(norm_name)
    ids = pd.concat([cur[["PLAYER_ID", "nk"]], mm[["PLAYER_ID", "nk"]]]).drop_duplicates("nk")
    tw["nk"] = tw.name.map(norm_name)
    tw = tw.merge(ids, on="nk", how="left")
    # the tracker only tells us who is signed *now*: the spell starts on the tracker fetch date
    meta = ROOT / "data" / "raw" / "pages" / "twowayplayers.meta.json"
    try:
        import json as _j
        start = pd.Timestamp(_j.loads(meta.read_text())["fetched_at"][:10])
    except Exception:
        start = pd.Timestamp.now().normalize()
    rows = [dict(PLAYER_ID=int(r.PLAYER_ID), start=start, end=season_end_june30(CURRENT), kind="tracker_two_way",
                 team=0, closed_by="tracker") for r in tw.dropna(subset=["PLAYER_ID"]).itertuples()]
    print("tracker spells", len(rows), "unmatched", tw.PLAYER_ID.isna().sum())
    return pd.DataFrame(rows)


def main():
    m, nba, gl = load()
    sp = build_spells(m, nba)
    sp = pd.concat([sp, tracker_spells(m, gl)], ignore_index=True)
    sp.to_parquet(PROC / "contract_spells.parquet", index=False)
    cal = calendars(gl, nba, m)
    cal.to_parquet(PROC / "calendar.parquet", index=False)
    print(sp.kind.value_counts())
    print(cal.to_string())


if __name__ == "__main__":
    main()
