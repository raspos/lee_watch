"""Data audit: population counts, duplicate/consistency checks, official cross-checks.

Writes data/processed/population.json and docs/data-audit-results.json.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.collectors.http import gl, rows
from pipeline.features.status import contracted_on

ROOT = Path(__file__).resolve().parents[2]
PROC = ROOT / "data" / "processed"
DASH = {"LastNGames": 0, "Month": 0, "OpponentTeamID": 0, "PaceAdjust": "N", "Period": 0, "PlusMinus": "N",
        "Rank": "N", "TeamID": 0, "Outcome": "", "Location": "", "SeasonSegment": "", "DateFrom": "", "DateTo": "",
        "VsConference": "", "VsDivision": "", "GameSegment": "", "PlayerPosition": "", "PlayerExperience": "",
        "StarterBench": "", "DraftYear": "", "DraftPick": "", "College": "", "Country": "", "Height": "", "Weight": "",
        "Conference": "", "Division": "", "GameScope": "", "ShotClockRange": "", "PORound": 0, "TwoWay": ""}


def main(sample_n=12):
    res = {}
    g = pd.read_parquet(PROC / "gl_games.parquet")
    S = pd.read_parquet(PROC / "snapshots.parquet")
    sp = pd.read_parquet(PROC / "contract_spells.parquet")
    spp = {p: x for p, x in sp.groupby("PLAYER_ID")}
    c = pd.read_parquet(PROC / "callups.parquet")
    hist = g[g.season < "2026-27"]
    A = S[(S.at_risk == 1) & (S.observed == 1)]
    E = A[A.twoway_eligible_approx == 1]
    res["population"] = dict(
        seasons=sorted(hist.season.unique().tolist()),
        gl_players=int(hist.PLAYER_ID.nunique()), gl_player_seasons=int(hist.groupby(["PLAYER_ID", "season"]).ngroups),
        gl_player_games=int(len(hist)),
        at_risk_player_seasons=int(A.groupby(["PLAYER_ID", "season"]).ngroups),
        at_risk_rows=int(len(A)), twoway_rows=int(len(E)),
        twoway_events=int(E[E.twS == 1].drop_duplicates(["PLAYER_ID", "tw_date"]).shape[0]),
        any_events=int(A[A.anyS == 1].drop_duplicates(["PLAYER_ID", "any_date"]).shape[0]),
        no_contract_player_seasons=int((A.groupby(["PLAYER_ID", "season"]).anyS.max() == 0).sum()),
        left_gl_without_contract=int(A[(A.left_gl == 1)].groupby(["PLAYER_ID", "season"]).ngroups),
        by_season=A.groupby("season").agg(players=("PLAYER_ID", "nunique"), rows=("PLAYER_ID", "size")).reset_index().to_dict("records"),
    )
    pe = A.drop_duplicates(["PLAYER_ID", "season", "any_date"])
    res["population"]["events_by_season"] = (A[A.anyS == 1].drop_duplicates(["PLAYER_ID", "any_date"]).groupby("season").size().to_dict())
    res["population"]["twoway_events_by_season"] = (E[E.twS == 1].drop_duplicates(["PLAYER_ID", "tw_date"]).groupby("season").size().to_dict())
    # checks
    chk = {}
    chk["duplicate_player_games"] = int(g.duplicated(["GAME_ID", "PLAYER_ID"]).sum())
    chk["player_ids_with_multiple_names"] = int((g.groupby("PLAYER_ID").PLAYER_NAME.nunique() > 1).sum())
    chk["names_with_multiple_ids"] = g.groupby("PLAYER_NAME").PLAYER_ID.nunique().loc[lambda s: s > 1].index.tolist()
    chk["missing_age_rows_share"] = float(S.age.isna().mean())
    chk["age_from_birthdate_share"] = float((S.age_basis == "birthdate").mean())
    chk["position_missing_share"] = float(S.POSITION.isna().mean())
    # official call-ups classified as at-risk the day before (excluding consecutive 10-day chains)
    c = c.dropna(subset=["PLAYER_ID", "date"]).copy()
    c["pre"] = [contracted_on(spp, int(p), d - pd.Timedelta(days=1)) for p, d in zip(c.PLAYER_ID, c.date)]
    nonchain = c[~((c.type == "ten_day") & (c.pre == "sign_ten_day"))]
    chk["official_callups"] = int(len(c))
    chk["callups_at_risk_day_before_share"] = float(nonchain.pre.isna().mean())
    chk["callups_at_risk_by_type"] = nonchain.groupby("type").pre.apply(lambda s: float(s.isna().mean())).to_dict()
    mv = pd.read_parquet(PROC / "movement.parquet")
    s = mv[mv.event.str.startswith("sign") | (mv.event == "claim")]
    found = [len(s[(s.PLAYER_ID == p) & ((s.date - d).abs() <= pd.Timedelta(days=3))]) > 0 for p, d in zip(c.PLAYER_ID, c.date)]
    chk["callups_found_in_movement_feed"] = float(np.mean(found))
    orphan = mv[(mv.event == "waive")]
    chk["orphan_waive_share"] = float((sp.kind == "unseen_signing").sum() / max(len(orphan), 1))
    tw = pd.read_csv(PROC / "twoway_tracker.csv")
    chk["twoway_tracker_rows"] = int(len(tw))
    # snapshot leakage: features must use only games before the landmark
    lk = S.sample(min(3000, len(S)), random_state=1)
    last = lk.last_game
    chk["leak_last_game_on_or_after_landmark"] = int((last >= lk.landmark).sum())
    # Lee season totals vs official season totals (leaguedashplayerstats)
    lee = g[g.PLAYER_ID == 1631253]
    off = []
    for season, st in [("2022-23", "Regular Season"), ("2026-27", "Showcase")]:
        try:
            d = rows(gl("leaguedashplayerstats", {"LeagueID": "20", "Season": season, "SeasonType": st, **DASH, "PerMode": "Totals", "MeasureType": "Base"}, "audit", f"dash_{season}_{st.replace(' ', '')}", refresh=season == "2026-27"))
            o = next((x for x in d if x["PLAYER_ID"] == 1631253), None)
            mine = lee[(lee.season == season) & (lee.game_type == ("regular" if st == "Regular Season" else "showcase"))]
            if o:
                off.append(dict(season=season, type=st, official=dict(gp=o["GP"], pts=o["PTS"], reb=o["REB"], ast=o["AST"], fg3m=o["FG3M"], fg3a=o["FG3A"], fgm=o["FGM"], fga=o["FGA"]),
                                rebuilt=dict(gp=int(len(mine)), pts=int(mine.PTS.sum()), reb=int(mine.REB.sum()), ast=int(mine.AST.sum()),
                                             fg3m=int(mine.FG3M.sum()), fg3a=int(mine.FG3A.sum()), fgm=int(mine.FGM.sum()), fga=int(mine.FGA.sum()))))
        except Exception as e:
            off.append(dict(season=season, error=str(e)))
    for o in off:
        if "official" in o:
            o["match"] = all(o["official"][k] == o["rebuilt"][k] for k in o["official"])
    chk["lee_vs_official"] = off
    # random player-season sample vs official season totals
    random.seed(7)
    ps = hist[hist.game_type == "regular"].groupby(["PLAYER_ID", "season"]).agg(gp=("GAME_ID", "size"), pts=("PTS", "sum"), reb=("REB", "sum"), fg3m=("FG3M", "sum")).reset_index()
    samp = ps.sample(sample_n, random_state=7)
    sm = []
    for x in samp.itertuples():
        d = rows(gl("leaguedashplayerstats", {"LeagueID": "20", "Season": x.season, "SeasonType": "Regular Season",
                                              **DASH, "PerMode": "Totals", "MeasureType": "Base"}, "audit", f"dash_{x.season}_RegularSeason"))
        o = next((y for y in d if y["PLAYER_ID"] == x.PLAYER_ID), None)
        sm.append(dict(player_id=int(x.PLAYER_ID), season=x.season, rebuilt=[int(x.gp), int(x.pts), int(x.reb), int(x.fg3m)],
                       official=[o["GP"], o["PTS"], o["REB"], o["FG3M"]] if o else None,
                       match=bool(o and [o["GP"], o["PTS"], o["REB"], o["FG3M"]] == [int(x.gp), int(x.pts), int(x.reb), int(x.fg3m)])))
    chk["random_sample_vs_official"] = sm
    chk["random_sample_match_rate"] = float(np.mean([z["match"] for z in sm]))
    res["checks"] = chk
    (PROC / "population.json").write_text(json.dumps(res["population"], ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    (ROOT / "docs" / "data-audit-results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps(chk, ensure_ascii=False, indent=1, default=str)[:4000])


if __name__ == "__main__":
    main()
