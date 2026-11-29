"""Independent re-computation of the v1.0 data-quality claims (DATA LAB §2-3).

Deliberately imports nothing from pipeline.* : it reads the raw API/HTML files directly and
re-implements every rule from the written documentation, so a bug in the production code
does not silently reproduce itself here.

What this is and is not
  * Game-log sums vs official season totals use the same upstream (NBA G League stats).
    That is an internal-consistency census, not independent verification.
  * External-publisher checks (RealGM, team releases) are recorded separately in
    data/reference/external_checks.json and reported apart.

Usage: python -m pipeline.validation.independent_audit
Writes docs/independent-audit-results.json
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
OWN = RAW / "independent"
SEASONS = ["2017-18", "2018-19", "2019-20", "2020-21", "2021-22", "2022-23", "2023-24", "2024-25", "2025-26", "2026-27"]
TYPES = {"Regular Season": "2", "Showcase": "5", "Playoffs": "4"}
FIELDS = ["GP", "MIN", "PTS", "REB", "OREB", "DREB", "AST", "STL", "BLK", "TOV", "PF", "FGM", "FGA", "FG3M", "FG3A", "FTM", "FTA"]
LEE = 1631253
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
DASH = dict(LeagueID="20", PerMode="Totals", MeasureType="Base", LastNGames=0, Month=0, OpponentTeamID=0,
            PaceAdjust="N", Period=0, PlusMinus="N", Rank="N", TeamID=0, Outcome="", Location="", SeasonSegment="",
            DateFrom="", DateTo="", VsConference="", VsDivision="", GameSegment="", PlayerPosition="",
            PlayerExperience="", StarterBench="", DraftYear="", DraftPick="", College="", Country="", Height="",
            Weight="", Conference="", Division="", GameScope="", ShotClockRange="", PORound=0, TwoWay="")


def table(payload, i=0):
    rs = payload["resultSets"][i] if "resultSets" in payload else payload["resultSet"]
    return pd.DataFrame(rs["rowSet"], columns=rs["headers"])


def official_totals(season, stype, refresh=False):
    OWN.mkdir(parents=True, exist_ok=True)
    f = OWN / f"dash_{season}_{stype.replace(' ', '')}.json"
    if f.exists() and not refresh:
        return json.loads(f.read_text(encoding="utf-8"))
    url = "https://stats.gleague.nba.com/stats/leaguedashplayerstats?" + urllib.parse.urlencode(
        dict(Season=season, SeasonType=stype, **DASH), quote_via=urllib.parse.quote)
    for k in range(4):
        try:
            r = requests.get(url, headers={"User-Agent": UA, "Referer": "https://stats.gleague.nba.com/"}, timeout=60)
            if r.status_code == 200:
                f.write_text(r.text, encoding="utf-8")
                (OWN / (f.stem + ".meta.json")).write_text(json.dumps(dict(url=url, fetched_at=datetime.now(timezone.utc).isoformat())), encoding="utf-8")
                time.sleep(1.2)
                return r.json()
        except Exception:
            pass
        time.sleep(4 * (k + 1))
    raise RuntimeError(url)


def raw_logs(kind="P"):
    out = []
    for f in sorted((RAW / "gamelog_gl").glob(f"{kind}_*.json")):
        if f.name.endswith(".meta.json"):
            continue
        _, season, st = f.stem.split("_")
        d = json.loads(f.read_text(encoding="utf-8"))
        t = table(d)
        if len(t):
            t["file_season"] = season; t["file_type"] = st
            out.append(t)
    return pd.concat(out, ignore_index=True)


# ------------------------------------------------------------------ 1. season totals census
def census(P):
    res, mism = [], []
    for season in SEASONS:
        for stype, prefix in TYPES.items():
            g = P[(P.file_season == season) & (P.file_type == stype.replace(" ", ""))]
            g = g[g.SEASON_ID.astype(str).str[0] == prefix]
            if g.empty:
                continue
            o = table(official_totals(season, stype, refresh=season == "2026-27"))
            agg = g.groupby("PLAYER_ID").agg(GP=("GAME_ID", "nunique"), **{c: (c, "sum") for c in FIELDS if c != "GP"}).reset_index()
            j = agg.merge(o[["PLAYER_ID"] + FIELDS], on="PLAYER_ID", how="outer", suffixes=("_log", "_off"), indicator=True)
            both = j[j._merge == "both"]
            row = dict(season=season, type=stype, players_log=int(len(agg)), players_official=int(len(o)),
                       only_in_logs=int((j._merge == "left_only").sum()), only_in_official=int((j._merge == "right_only").sum()),
                       matched_players=int(len(both)))
            exact_all = np.ones(len(both), bool)
            per = {}
            for c in FIELDS:
                a, b = both[c + "_log"].astype(float).values, both[c + "_off"].astype(float).values
                tol = 1.0 if c == "MIN" else 0  # official MIN totals are rounded
                ok = np.abs(a - b) <= tol
                per[c] = float(ok.mean()) if len(ok) else None
                exact_all &= ok
                for i in np.where(~ok)[0][:200]:
                    mism.append(dict(season=season, type=stype, player_id=int(both.PLAYER_ID.iloc[i]), field=c,
                                     log_sum=float(a[i]), official=float(b[i])))
            row["field_match_rate"] = per
            row["players_all_fields_match"] = int(exact_all.sum())
            row["players_all_fields_match_rate"] = float(exact_all.mean()) if len(both) else None
            res.append(row)
            print(season, stype, row["matched_players"], row["players_all_fields_match_rate"], flush=True)
    return res, mism


# ------------------------------------------------------------------ 2. completeness
def completeness(P, T):
    P = P[P.SEASON_ID.astype(str).str[0].isin(["2", "4", "5"])]
    dup = int(P.duplicated(["GAME_ID", "PLAYER_ID"]).sum())
    team_pts = T.groupby(["GAME_ID", "TEAM_ID"]).PTS.first()
    ply_pts = P.groupby(["GAME_ID", "TEAM_ID"]).PTS.sum()
    j = pd.concat([team_pts.rename("team"), ply_pts.rename("players")], axis=1)
    teams_per_game = T.groupby("GAME_ID").TEAM_ID.nunique()
    ident = P.PTS - (2 * P.FGM + P.FG3M + P.FTM)
    season_id = P.file_season
    by = pd.DataFrame({"season": season_id, "res": ident}).groupby("season").res.apply(lambda s: float((s != 0).mean())).to_dict()
    return dict(duplicate_player_game_rows=dup,
                team_games=int(len(j)), team_games_without_player_rows=int(j.players.isna().sum()),
                team_games_player_points_equal_team_points=float((j.team == j.players).mean()),
                team_games_points_mismatch=int((j.team != j.players).sum()),
                games_without_two_teams=int((teams_per_game != 2).sum()),
                points_identity_2fgm_3pm_ftm_mismatch_share_by_season=by,
                note="From 2019-20 the share of rows where PTS != 2*FGM+FG3M+FTM jumps from 0% to ~45%: "
                     "consistent with the G League one-free-throw rule (a single free throw worth the value of the foul). "
                     "FTA therefore counts trips, not attempts, from 2019-20.")


# ------------------------------------------------------------------ 3. call-ups (independent parse)
def callups():
    rows = []
    for f in sorted((RAW / "pages").glob("*call*-*.html")):
        if f.name.startswith("all-time"):
            continue
        season = re.search(r"(\d{4}-\d{2})", f.name).group(1)
        try:
            tabs = pd.read_html(StringIO(f.read_text(encoding="utf-8")))
        except ValueError:
            continue
        for t in tabs:
            t = t.copy()
            if not any("NAME" in str(c).upper() for c in t.columns):
                hdr = t.index[t.apply(lambda r: r.astype(str).str.upper().str.contains("NAME").any(), axis=1)]
                if len(hdr) == 0:
                    continue
                t.columns = t.loc[hdr[0]].astype(str).str.upper(); t = t.loc[hdr[0] + 1:]
            t.columns = [str(c).upper().strip() for c in t.columns]
            ncol = next(c for c in t.columns if "NAME" in c)
            dcol = next((c for c in t.columns if "DATE" in c), None)
            tcol = next((c for c in t.columns if c in ("TYPE", "MORE")), None)
            for _, r in t.iterrows():
                nm = str(r[ncol]).strip()
                if nm and nm.upper() != "NAME" and nm != "nan":
                    ty = str(r[tcol]).lower() if tcol else ""
                    rows.append(dict(season=season, name=nm, date=str(r[dcol]) if dcol else None,
                                     type="ten_day" if "10-day" in ty or "10 day" in ty else "two_way" if "two-way" in ty or "two way" in ty else "standard"))
    c = pd.DataFrame(rows)
    c["date_parsed"] = pd.to_datetime(c.date.str.replace(".", "", regex=False).str.replace("Sept ", "Sep ", regex=False), errors="coerce", format="mixed")
    return c


def norm(s):
    s = re.sub(r"[^a-z ]", "", str(s).lower().replace("-", " ").replace(".", ""))
    return re.sub(r"\b(jr|sr|ii|iii|iv)\b", "", s).split() and " ".join(re.sub(r"\b(jr|sr|ii|iii|iv)\b", "", s).split())


def movement():
    d = json.loads((RAW / "movement" / "NBA_Player_Movement.json").read_text(encoding="utf-8"))
    rows = d["NBA_Player_Movement"]["rows"]
    m = pd.DataFrame(rows)
    m["date"] = pd.to_datetime(m.TRANSACTION_DATE).dt.normalize()
    m["PLAYER_ID"] = pd.to_numeric(m.PLAYER_ID, errors="coerce").fillna(0).astype(int)
    m["text"] = m.TRANSACTION_DESCRIPTION.str.lower()
    return m


def callup_match(c, m):
    """Same test as reported (sign/claim row within ±3 days), names matched independently."""
    sign = m[m.text.str.contains("signed|claimed", regex=True) & ~m.text.str.contains("extension", regex=False)].copy()
    sign["nk"] = sign.PLAYER_SLUG.fillna("").map(norm)
    c = c.dropna(subset=["date_parsed"]).copy()
    c["nk"] = c.name.map(norm)
    hits = []
    by = {k: g for k, g in sign.groupby("nk")}
    for r in c.itertuples():
        g = by.get(r.nk)
        hits.append(bool(g is not None and ((g.date - r.date_parsed).abs() <= pd.Timedelta(days=3)).any()))
    c["found"] = hits
    return c


# ------------------------------------------------------------------ 4. status the day before a call-up (independent re-implementation)
def june30(d):
    y = d.year + (1 if d.month >= 7 else 0)
    return pd.Timestamp(f"{y}-06-30")


def season_label(d):
    y = d.year - (1 if d.month < 7 else 0)
    return f"{y}-{str(y + 1)[2:]}"


def independent_spells(m, nba_dates, nba_season_games, cap=False):
    """Rules as written in docs/limitations.md and the status.py docstring, coded from scratch."""
    kind = np.select([m.Transaction_Type.eq("Waive"), m.Transaction_Type.eq("ContractConverted"), m.Transaction_Type.eq("AwardOnWaivers"),
                      m.Transaction_Type.eq("Signing") & m.text.str.contains("extension"),
                      m.Transaction_Type.eq("Signing") & m.text.str.contains("10-day"),
                      m.Transaction_Type.eq("Signing")],
                     ["waive", "convert", "sign", "ext", "ten", "sign"], "other")
    m = m.assign(kind=kind, srt=m.Additional_Sort.fillna(0))
    m = m[(m.PLAYER_ID > 0) & m.kind.isin(["waive", "convert", "sign", "ten"])].sort_values(["PLAYER_ID", "date", "srt"])
    spells = {}
    for pid, ev in m.groupby("PLAYER_ID"):
        out, cur = [], None
        for d, k in zip(ev.date, ev.kind):
            if k == "convert":
                continue
            if k in ("sign", "ten"):
                if cur is not None:
                    cur[1] = d - pd.Timedelta(days=1); cur[3] = "next"; out.append(cur)
                cur = [d, None, k, None]
            elif k == "waive":
                if cur is not None:
                    cur[1] = d; cur[3] = "waive"; out.append(cur); cur = None
                else:
                    st = min(pd.Timestamp(f"{int(season_label(d)[:4])}-07-01"), d - pd.Timedelta(days=120))
                    out.append([st, d, "orphan", "waive"])
        if cur is not None:
            out.append(cur)
        g = nba_dates.get(pid, np.array([], dtype="datetime64[ns]"))
        fin = []
        for st, en, k, how in out:
            if en is None:
                if k == "ten":
                    en = st + pd.Timedelta(days=10)
                else:
                    en = june30(st)
                    later = g[g > np.datetime64(st)]
                    if len(later):
                        en = max(en, june30(pd.Timestamp(later[-1])))
            elif cap and how in ("waive", "next") and k != "orphan":
                nat = st + pd.Timedelta(days=10) if k == "ten" else june30(st)
                later = g[(g > np.datetime64(st)) & (g <= np.datetime64(en))]
                if k != "ten" and len(later):
                    nat = max(nat, june30(pd.Timestamp(later[-1])))
                en = min(en, nat)
            fin.append((st, en, k))
        spells[pid] = fin
    # NBA appearances not covered by any spell -> covered from first to last game of that season
    for (pid, s), d in nba_season_games.items():
        fin = spells.setdefault(pid, [])
        d0, d1 = d.min(), d.max()
        if not any(st <= d0 <= en for st, en, _ in fin):
            fin.append((d0, d1, "implicit"))
    return spells


def status_before_callups(c, m, cap=False):
    N = raw_logs_nba()
    nba_dates = {p: np.sort(g.GAME_DATE.values) for p, g in N.groupby("PLAYER_ID")}
    nsg = {k: g.GAME_DATE for k, g in N.groupby(["PLAYER_ID", "season"])}
    sp = independent_spells(m, nba_dates, nsg, cap=cap)
    # map call-up names to IDs: G League game-log names in that season first, then movement-feed slugs
    P = raw_logs("P")
    gl_ids = P.assign(nk=P.PLAYER_NAME.map(norm)).drop_duplicates(["file_season", "nk"]).set_index(["file_season", "nk"]).PLAYER_ID.to_dict()
    m2 = m.assign(nk=m.PLAYER_SLUG.fillna("").map(norm))
    ids = m2[m2.PLAYER_ID > 0].drop_duplicates("nk", keep="last").set_index("nk").PLAYER_ID.to_dict()
    c = c.dropna(subset=["date_parsed"]).copy()
    c["nk"] = c.name.map(norm)
    c["pid"] = [gl_ids.get((s_, k), ids.get(k)) for s_, k in zip(c.season, c.nk)]
    out = []
    for r in c.dropna(subset=["pid"]).itertuples():
        d = r.date_parsed - pd.Timedelta(days=1)
        hit = [k for st, en, k in sp.get(int(r.pid), []) if st <= d <= en]
        out.append(dict(pid=int(r.pid), date=r.date_parsed, type=r.type, unsigned=not hit, prev=hit[-1] if hit else None))
    o = pd.DataFrame(out)
    chain = (o.type == "ten_day") & (o.prev == "ten")  # consecutive 10-day contracts excluded, as reported
    nc = o[~chain]
    return dict(callups_parsed=int(len(c)), callups_with_id=int(len(o)), excluded_ten_day_chains=int(chain.sum()),
                unsigned_day_before=float(nc.unsigned.mean()), n=int(len(nc)),
                by_type=nc.groupby("type").unsigned.mean().round(4).to_dict())


def raw_logs_nba():
    out = []
    for f in sorted((RAW / "gamelog_nba").glob("P_*_RegularSeason.json")):
        t = table(json.loads(f.read_text(encoding="utf-8")))
        if len(t):
            t["season"] = f.stem.split("_")[1]
            out.append(t[["PLAYER_ID", "GAME_DATE", "season"]])
    n = pd.concat(out, ignore_index=True)
    n["GAME_DATE"] = pd.to_datetime(n.GAME_DATE)
    return n


def main():
    t0 = time.time()
    P = raw_logs("P"); T = raw_logs("T")
    res = dict(generated_at=datetime.now(timezone.utc).isoformat(),
               independence="internal: same upstream (NBA G League stats); code independent of pipeline.*")
    cen, mism = census(P)
    res["season_totals_census"] = cen
    tot = pd.DataFrame(cen)
    hist = tot[tot.season != "2026-27"]
    res["season_totals_summary"] = dict(
        player_seasons_compared=int(hist.matched_players.sum()),
        player_seasons_all_fields_match=int(hist.players_all_fields_match.sum()),
        all_fields_match_rate=float(hist.players_all_fields_match.sum() / hist.matched_players.sum()),
        players_only_in_logs=int(hist.only_in_logs.sum()), players_only_in_official=int(hist.only_in_official.sum()))
    res["season_totals_mismatches_sample"] = mism[:400]
    res["season_totals_mismatch_by_field"] = pd.DataFrame(mism).groupby("field").size().to_dict() if mism else {}
    res["completeness"] = completeness(P, T)
    c = callups(); m = movement()
    cm = callup_match(c, m)
    res["callups"] = dict(parsed_rows=int(len(c)), with_date=int(c.date_parsed.notna().sum()),
                          by_season=c.groupby("season").size().to_dict(),
                          found_in_movement_within_3_days=float(cm.found.mean()), not_found=cm[~cm.found][["season", "name", "date"]].to_dict("records"))
    res["status_day_before_callup"] = dict(v1_rules=status_before_callups(c, m), capped=status_before_callups(c, m, cap=True))
    print("status", res["status_day_before_callup"])
    # homonyms
    names = P.groupby("PLAYER_NAME").PLAYER_ID.nunique()
    dup_names = names[names > 1].index.tolist()
    bd_all = {}
    for f in (RAW / "bios").glob("*.json"):
        if f.name.endswith(".meta.json"):
            continue
        try:
            t = table(json.loads(f.read_text(encoding="utf-8")))
            bd_all[int(t.PERSON_ID.iloc[0])] = (str(t.BIRTHDATE.iloc[0])[:10], str(t.get("SCHOOL", pd.Series([None])).iloc[0]))
        except Exception:
            pass
    hom = []
    for nm in dup_names:
        ids = sorted(int(i) for i in P[P.PLAYER_NAME == nm].PLAYER_ID.unique())
        bd = {i: bd_all.get(i) for i in ids}
        known = [v for v in bd.values() if v]
        hom.append(dict(name=nm, ids=ids, birthdate_school=bd,
                        distinct_people=(len(set(known)) == len(ids)) if len(known) == len(ids) else None))
    res["homonyms"] = hom
    res["ids_with_multiple_names"] = int((P.groupby("PLAYER_ID").PLAYER_NAME.nunique() > 1).sum())
    # Lee game-by-game from raw
    lee = P[P.PLAYER_ID == LEE].sort_values("GAME_DATE")
    res["lee_games"] = lee[["GAME_ID", "GAME_DATE", "SEASON_ID", "MATCHUP", "MIN", "PTS", "REB", "AST", "STL", "BLK", "TOV",
                            "FGM", "FGA", "FG3M", "FG3A", "FTM", "FTA"]].astype(str).to_dict("records")
    res["runtime_s"] = round(time.time() - t0, 1)
    out = ROOT / "docs" / "independent-audit-results.json"
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
    print(json.dumps(res["season_totals_summary"], indent=1), json.dumps(res["completeness"], indent=1),
          res["callups"]["found_in_movement_within_3_days"], res["callups"]["parsed_rows"])


if __name__ == "__main__":
    main()
