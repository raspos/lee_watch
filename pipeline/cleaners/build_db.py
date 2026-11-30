"""Build the processed database from cached raw files.

Outputs (data/processed/*.parquet + lee_watch.duckdb):
  gl_games      one row per player-game (G League, all season types)
  gl_team_games one row per team-game with opponent totals
  nba_games     one row per player-game (NBA regular season + playoffs)
  movement      NBA official player movement, classified
  callups       official G League call-up lists, matched to PLAYER_ID
  bios          commonplayerinfo (birthdate, height, position, draft ...)
"""
from __future__ import annotations

import glob
import json
import re
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
PROC = ROOT / "data" / "processed"
# official call-up list spellings that differ from stats.gleague.nba.com names
ALIASES = {"Nigel Hayes": 1628502, "Walter Lemon Jr.": 1627215, "Tajere McCall": 1628769,
           "Emmanuel Terry": 1629150, "Alfonso McKinnie": 1628035, "Juwan Evans": 1628393,
           "Devontae Cacock": 1629719, "Jeenathan Williams": 1631466}
TYPE_BY_PREFIX = {"2": "regular", "4": "playoffs", "5": "showcase"}


def season_of(d: pd.Series) -> pd.Series:
    d = pd.to_datetime(d)
    y = d.dt.year - (d.dt.month < 7).astype(int)
    return y.astype(str) + "-" + ((y + 1) % 100).astype(str).str.zfill(2)


HIST = ROOT / "data" / "historical"
CURRENT = "2026-27"


def load_logs(folder: str, pot: str) -> pd.DataFrame:
    """Frozen historical seasons (data/historical) + raw API files for any other season."""
    frames = []
    hist_file = HIST / f"{folder}_{pot}.parquet"
    hist_seasons = set()
    if hist_file.exists():
        h = pd.read_parquet(hist_file)
        hist_seasons = set(h["season"].unique())
        frames.append(h)
    for f in sorted(glob.glob(str(RAW / folder / f"{pot}_*.json"))):
        if f.endswith(".meta.json"):
            continue
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        rs = d["resultSets"][0]
        if not rs["rowSet"]:
            continue
        season = Path(f).stem.split("_")[1]
        if season in hist_seasons:
            continue
        df = pd.DataFrame(rs["rowSet"], columns=rs["headers"])
        df["season"] = season
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    df["game_type"] = df["SEASON_ID"].astype(str).str[0].map(TYPE_BY_PREFIX)
    df["GAME_DATE"] = pd.to_datetime(df["GAME_DATE"])
    df = df.drop(columns=[c for c in df.columns if c in ("VIDEO_AVAILABLE",)])
    key = ["GAME_ID", "PLAYER_ID"] if pot == "P" else ["GAME_ID", "TEAM_ID"]
    before = len(df)
    df = df.drop_duplicates(key)
    dupes = before - len(df)
    # Games still in progress come back without a result (WL empty). Keep only final games, so a collection
    # that runs during a game never publishes a partial box score (2026-11-30: 85-86 mid-game line on 11-29).
    not_final = 0
    if "WL" in df.columns:
        # current season only: frozen history keeps its rows (2019-20 game 2021900026 is final but has no WL)
        live = (df["season"] == "2026-27") & (df["WL"].isna() | (df["WL"].astype(str).str.strip().isin(["", "None"])))
        not_final = int(live.sum())
        if not_final:
            print(f"{folder}/{pot}: skipped {not_final} rows from games not yet final:",
                  sorted(df.loc[live, "GAME_ID"].astype(str).unique())[:10])
        df = df[~live].copy()
    df.attrs["dupes_removed"] = dupes
    df.attrs["not_final_removed"] = not_final
    return df


def norm_name(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z ]", "", s.lower().replace("-", " "))
    s = re.sub(r"\b(jr|sr|ii|iii|iv)\b", "", s)
    return re.sub(r"\s+", " ", s).strip()


def classify_movement(desc: str, ttype: str) -> str:
    t = desc.lower()
    if ttype == "ContractConverted":
        return "convert"
    if ttype == "Waive":
        return "waive"
    if ttype == "Trade":
        return "trade"
    if ttype == "AwardOnWaivers":
        return "claim"
    if ttype == "Signing":
        if "two-way" in t:
            return "sign_two_way"
        if "10-day" in t:
            return "sign_ten_day"
        if "exhibit 10" in t:
            return "sign_exhibit10"
        if "extension" in t:
            return "extension"
        if "rookie scale" in t:
            return "sign_rookie_scale"
        if "rest-of-season" in t or "rest of season" in t:
            return "sign_rest_of_season"
        return "sign_standard"
    return "other"


def merge_split_ids(g: pd.DataFrame):
    """One person recorded under two PLAYER_IDs (found by the DATA LAB audit, 2026-11-29: Themus Fulks
    1643787 / 196700275). Rule: same normalized name, same team and season, never in the same game, and
    one ID is a G League-only placeholder (>= 1e8). Rows move to the regular ID; the change is logged."""
    merged = []
    k = g.assign(nk=g.PLAYER_NAME.map(norm_name))
    for (nk, season, team), x in k.groupby(["nk", "season", "TEAM_ID"]):
        ids = sorted(x.PLAYER_ID.unique())
        if len(ids) != 2 or not (ids[0] < 1e8 <= ids[1]):
            continue
        a, b = (set(x[x.PLAYER_ID == i].GAME_ID) for i in ids)
        if a & b:
            continue
        g.loc[g.PLAYER_ID == ids[1], "PLAYER_ID"] = ids[0]
        merged.append(dict(name=x.PLAYER_NAME.iloc[0], season=season, kept=int(ids[0]), merged=int(ids[1]), games=len(b)))
    if merged:
        print("merged split player IDs:", merged)
    return g, merged


def build():
    PROC.mkdir(parents=True, exist_ok=True)
    audit = {}
    gp = load_logs("gamelog_gl", "P")
    gt = load_logs("gamelog_gl", "T")
    npl = load_logs("gamelog_nba", "P")
    audit["gl_player_game_dupes_removed"] = gp.attrs["dupes_removed"]
    audit["nba_player_game_dupes_removed"] = npl.attrs["dupes_removed"]

    # team-game with opponent totals
    t = gt[["GAME_ID", "TEAM_ID", "TEAM_ABBREVIATION", "GAME_DATE", "season", "game_type",
            "MATCHUP", "WL", "MIN", "FGM", "FGA", "FG3M", "FG3A", "FTM", "FTA", "OREB", "DREB",
            "REB", "AST", "STL", "BLK", "TOV", "PF", "PTS"]].copy()
    opp = t[["GAME_ID", "TEAM_ID", "TEAM_ABBREVIATION", "FGA", "FTA", "OREB", "DREB", "TOV", "PTS", "FGM", "FG3A"]]
    opp = opp.rename(columns={c: "OPP_" + c for c in opp.columns if c != "GAME_ID"})
    t = t.merge(opp, on="GAME_ID")
    t = t[t["TEAM_ID"] != t["OPP_TEAM_ID"]]
    t["POSS"] = 0.5 * ((t.FGA + 0.44 * t.FTA - t.OREB + t.TOV) +
                       (t.OPP_FGA + 0.44 * t.OPP_FTA - t.OPP_OREB + t.OPP_TOV))
    t["TEAM_MIN"] = t["MIN"]
    audit["team_games"] = len(t)

    keep = ["SEASON_ID", "season", "game_type", "PLAYER_ID", "PLAYER_NAME", "TEAM_ID",
            "TEAM_ABBREVIATION", "TEAM_NAME", "GAME_ID", "GAME_DATE", "MATCHUP", "WL", "MIN",
            "FGM", "FGA", "FG3M", "FG3A", "FTM", "FTA", "OREB", "DREB", "REB", "AST", "STL",
            "BLK", "TOV", "PF", "PTS", "PLUS_MINUS"]
    g = gp[keep].merge(t[["GAME_ID", "TEAM_ID", "TEAM_MIN", "FGA", "FTA", "TOV", "OREB", "DREB",
                          "OPP_OREB", "OPP_DREB", "FGM", "POSS", "PTS", "OPP_PTS",
                          "OPP_TEAM_ABBREVIATION"]].rename(columns={
        "FGA": "T_FGA", "FTA": "T_FTA", "TOV": "T_TOV", "OREB": "T_OREB", "DREB": "T_DREB",
        "FGM": "T_FGM", "PTS": "T_PTS"}), on=["GAME_ID", "TEAM_ID"], how="left")
    audit["gl_games_without_team_row"] = int(g["T_FGA"].isna().sum())
    g, merged = merge_split_ids(g)
    audit["split_ids_merged"] = merged
    g["home"] = g["MATCHUP"].str.contains(" vs. ")
    g.to_parquet(PROC / "gl_games.parquet", index=False)
    t.to_parquet(PROC / "gl_team_games.parquet", index=False)
    npl[keep].to_parquet(PROC / "nba_games.parquet", index=False)

    # movement
    pm = json.loads((RAW / "movement" / "NBA_Player_Movement.json").read_text(encoding="utf-8"))
    m = pd.DataFrame(pm["NBA_Player_Movement"]["rows"])
    m["date"] = pd.to_datetime(m["TRANSACTION_DATE"].str[:10])
    m["PLAYER_ID"] = m["PLAYER_ID"].fillna(0).astype(int)
    m["TEAM_ID"] = m["TEAM_ID"].fillna(0).astype(int)
    m["event"] = [classify_movement(d, tt) for d, tt in zip(m.TRANSACTION_DESCRIPTION, m.Transaction_Type)]
    m["resign"] = m.TRANSACTION_DESCRIPTION.str.contains("re-signed", case=False)
    m["season"] = season_of(m["date"])
    m = m.drop_duplicates(["PLAYER_ID", "date", "TRANSACTION_DESCRIPTION"])
    m.to_parquet(PROC / "movement.parquet", index=False)
    audit["movement_rows"] = len(m)

    # bios: frozen historical bios + any raw commonplayerinfo files (new players)
    rows_ = []
    for f in glob.glob(str(RAW / "bios" / "*.json")):
        if f.endswith(".meta.json"):
            continue
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        rs = d["resultSets"][0]
        if rs["rowSet"]:
            rows_.append(dict(zip(rs["headers"], rs["rowSet"][0])))
    b = pd.DataFrame(rows_)
    if len(b):
        b["BIRTHDATE"] = pd.to_datetime(b["BIRTHDATE"].str[:10], errors="coerce")

        def inches(h):
            try:
                f, i = str(h).split("-"); return int(f) * 12 + int(i)
            except Exception:
                return np.nan
        b["height_in"] = b["HEIGHT"].map(inches)
        b["weight_lb"] = pd.to_numeric(b["WEIGHT"], errors="coerce")
    if (HIST / "bios.parquet").exists():
        h = pd.read_parquet(HIST / "bios.parquet")
        b = pd.concat([b, h], ignore_index=True) if len(b) else h
    if len(b):
        b = b.drop_duplicates("PERSON_ID")
        b.to_parquet(PROC / "bios.parquet", index=False)
    audit["bios"] = len(b)

    # official call-ups -> PLAYER_ID via name + season G League appearance
    c = pd.read_csv(PROC / "callups_official.csv")
    c["date"] = pd.to_datetime(c["date"])
    ids = gp[["PLAYER_ID", "PLAYER_NAME", "season"]].drop_duplicates()
    ids["nk"] = ids["PLAYER_NAME"].map(norm_name)
    c["nk"] = c["name"].map(norm_name)
    c["row_id"] = range(len(c))
    mm = m[["PLAYER_ID", "PLAYER_SLUG"]].drop_duplicates()
    mm["nk"] = mm["PLAYER_SLUG"].fillna("").str.replace("-", " ").map(norm_name)
    c = c.merge(ids[["PLAYER_ID", "nk", "season"]], on=["nk", "season"], how="left")
    miss = c["PLAYER_ID"].isna()
    alt = c.loc[miss, ["nk"]].merge(ids[["PLAYER_ID", "nk"]].drop_duplicates("nk"), on="nk", how="left")
    c.loc[miss, "PLAYER_ID"] = alt["PLAYER_ID"].values
    miss = c["PLAYER_ID"].isna()
    alt = c.loc[miss, ["nk"]].merge(mm.drop_duplicates("nk"), on="nk", how="left")
    c.loc[miss, "PLAYER_ID"] = alt["PLAYER_ID"].values
    for nm, pid in ALIASES.items():
        c.loc[c["name"].eq(nm), "PLAYER_ID"] = pid
    c = c.drop_duplicates("row_id")
    audit["callups"] = len(c)
    audit["callups_unmatched"] = c[c.PLAYER_ID.isna()][["season", "name"]].values.tolist()
    c.to_parquet(PROC / "callups.parquet", index=False)

    (ROOT / "data" / "processed" / "build_audit.json").write_text(
        json.dumps(audit, indent=1, default=str), encoding="utf-8")
    print(json.dumps(audit, indent=1, default=str)[:3000])


if __name__ == "__main__":
    build()
