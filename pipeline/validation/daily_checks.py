"""Daily publication gate (runs inside pipeline.update after export and DATA LAB).

Severe failures exit non-zero: the GitHub Actions update job then stops before committing,
deploy is skipped, and the last validated site stays online. Warnings are published in
web/public/data/checks.json and shown in DATA LAB.
  python -m pipeline.validation.daily_checks
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web" / "public" / "data"
PROC = ROOT / "data" / "processed"
CURRENT = "2026-27"
EPS = 1e-6


def load(name):
    p = WEB / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def previous(name):
    try:
        return json.loads(subprocess.run(["git", "show", f"HEAD:web/public/data/{name}"], cwd=ROOT, capture_output=True,
                                         text=True, encoding="utf-8", check=True).stdout)
    except Exception:
        return None


def valid_probability(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and 0 <= v <= 1


def valid_interval(row, key):
    p, lo, hi = (row.get(k) for k in (key, key + "_lo", key + "_hi"))
    if p is None:
        return lo is None and hi is None
    # Bootstrap percentile ranges need not contain the point estimate.
    return all(valid_probability(v) for v in (p, lo, hi)) and lo <= hi


def reproduce_why(why, published):
    """Independently check rounded public design values; not a retraining test."""
    try:
        if not valid_probability(published) or not why["features"]:
            return False
        fs = why["features"]
        if len({f["feature"] for f in fs}) != len(fs):
            return False
        z = float(why["intercept"])
        for f in fs:
            standardized = (f["prepared"] - f["mean"]) / f["scale"]
            term = standardized * f["coef"]
            if not (math.isclose(standardized, f["z"], abs_tol=2e-5, rel_tol=2e-6)
                    and math.isclose(term, f["term"], abs_tol=2e-5, rel_tol=2e-6)):
                return False
            z += term
        raw = 1 / (1 + math.exp(-max(-700, min(700, z))))
        expected = max(raw, why["reproduction"]["tw30_raw"], why["reproduction"]["tw7_published"])
        return (math.isclose(z, why["logit"], abs_tol=2e-5)
                and math.isclose(raw, why["raw_probability"], abs_tol=2e-5)
                and math.isclose(expected, published, abs_tol=7e-5)
                and math.isclose(why["published_twS"], published, abs_tol=7e-5))
    except (KeyError, TypeError, ValueError, ZeroDivisionError, OverflowError, AttributeError):
        return False


def main():
    out = []

    def check(key, ok, severe, detail=""):
        out.append(dict(key=key, ok=bool(ok), severity="severe" if severe else "warn", detail=str(detail)[:300]))

    latest, games, board, why, prof = load("latest.json"), load("lee-games.json"), load("callup-board.json"), load("lab/why.json"), load("lee-profile.json")
    rost = load("nba-rosters.json")
    d = latest["data_date"]
    g = pd.read_parquet(PROC / "gl_games.parquet")
    cur = g[g.season == CURRENT]
    # box-score integrity (current season)
    check("duplicate_player_game", not cur.duplicated(["GAME_ID", "PLAYER_ID"]).any(), True, int(cur.duplicated(["GAME_ID", "PLAYER_ID"]).sum()))
    base = 2 * cur.FGM + cur.FG3M
    bad_pts = ~((cur.PTS >= base + cur.FTM) & (cur.PTS <= base + 3 * cur.FTM))  # one-free-throw rule: an FT is worth 1-3
    check("points_composition", not bad_pts.any(), True, cur.loc[bad_pts, ["PLAYER_NAME", "GAME_ID"]].head(5).values.tolist())
    check("rebounds_sum", (cur.REB == cur.OREB + cur.DREB).all(), True, int((cur.REB != cur.OREB + cur.DREB).sum()))
    shoot = (cur.FGM <= cur.FGA) & (cur.FG3M <= cur.FG3A) & (cur.FTM <= cur.FTA) & (cur.FG3A <= cur.FGA) & (cur.FG3M <= cur.FGM)
    check("made_le_attempted", shoot.all(), True, int((~shoot).sum()))
    # Lee: published games = processed games; never fewer than already published (collection failure is not a slump)
    lee = cur[cur.PLAYER_ID == 1631253]
    gs = games["games"]
    norm_id = lambda x: str(x).zfill(10)
    fields = {"pts": "PTS", "reb": "REB", "oreb": "OREB", "dreb": "DREB",
              "ast": "AST", "stl": "STL", "blk": "BLK", "tov": "TOV",
              "pf": "PF", "fgm": "FGM", "fga": "FGA", "fg3m": "FG3M",
              "fg3a": "FG3A", "ftm": "FTM", "fta": "FTA", "pm": "PLUS_MINUS"}
    by_id = {norm_id(r.GAME_ID): r for r in lee.itertuples()}
    discrepancies = []
    for x in gs:
        row = by_id.get(norm_id(x["game_id"]))
        if row is None:
            discrepancies.append([x["game_id"], "missing"])
        else:
            for key, col in fields.items():
                if x.get(key) != getattr(row, col):
                    discrepancies.append([x["game_id"], key, x.get(key), getattr(row, col)])
    check("lee_games_match_processed", len(gs) == len(lee) and len({x["game_id"] for x in gs}) == len(gs)
          and not discrepancies, True, discrepancies[:10])
    prev = previous("lee-games.json")
    if prev:
        check("lee_games_not_fewer_than_published", len(gs) >= len(prev["games"]), True, f"{len(gs)} < {len(prev['games'])}")
    cover = [(x["date"][:10], len(x.get("shots") or []), x["fga"]) for x in gs]
    check("shot_coordinates_complete", all(a == b for _, a, b in cover), False, [c for c in cover if c[1] != c[2]])
    check("shot_makes_le_fgm", all(sum(s["m"] for s in (x.get("shots") or [])) <= x["fgm"] for x in gs), True)
    # probabilities: range and nesting, Lee and board
    lee_p = latest["lee"] or {}
    ps = {k: lee_p.get(k) for k in ("tw7", "tw30", "twS", "any7", "any30", "anyS", "debutS")}
    check("lee_probability_range", all(v is None or valid_probability(v) for v in ps.values()), True, ps)
    chain = [("tw7", "tw30"), ("tw30", "twS"), ("any7", "any30"), ("any30", "anyS"), ("twS", "anyS"), ("tw7", "any7"), ("tw30", "any30"), ("debutS", "anyS")]
    check("lee_probability_nesting", all(ps[a] is None or ps[b] is None or ps[a] <= ps[b] + 5e-5 for a, b in chain), True, ps)
    bad = [p["name"] for p in board["players"] for a, b in chain if p.get(a) is not None and p.get(b) is not None and p[a] > p[b] + 5e-5]
    check("board_probability_nesting", not bad, True, bad[:5])
    check("board_probability_range", all(all(p.get(k) is None or valid_probability(p[k]) for k in ps) for p in board["players"]), True)
    check("lee_probability_intervals", all(valid_interval(lee_p, k) for k in ("twS", "anyS")), True)
    check("board_probability_intervals", all(valid_interval(p, k) for p in board["players"] for k in ("twS", "anyS")), True)
    check("board_horizons_present", all(all(k in p for k in ps) for p in board["players"]), True)
    lee_rows = [p for p in board["players"] if p["id"] == 1631253]
    if lee_p.get("twS") is not None:
        check("lee_board_matches_latest", len(lee_rows) == 1 and all(lee_rows[0].get(k) == lee_p.get(k) for k in ps), True)
    # ranks and populations
    n_tw = sum(1 for p in board["players"] if p.get("twS") is not None)
    n_any = sum(1 for p in board["players"] if p.get("anyS") is not None)
    check("population_counts", lee_p.get("n_tw") in (None, n_tw) and lee_p.get("n_any") in (None, n_any), True, f"latest {lee_p.get('n_tw')}/{lee_p.get('n_any')} board {n_tw}/{n_any}")
    for key, rank_key in (("twS", "rank_tw"), ("anyS", "rank_any")):
        if lee_p.get(key) is not None:
            others = [p[key] for p in board["players"] if p["id"] != 1631253 and p.get(key) is not None]
            # Full-precision rank is not always recoverable from rounded probabilities.
            low = 1 + sum(v > lee_p[key] + EPS for v in others)
            high = 1 + sum(v >= lee_p[key] - EPS for v in others)
            rank = lee_p.get(rank_key)
            check("lee_rank_consistent_" + key, isinstance(rank, int) and low <= rank <= high, True, f"{low}-{high} vs {rank}")
    # same data date everywhere; explanation reproduces the published number
    dates = {"latest": d, "board": board.get("date"), "why": (why or {}).get("data_date"), "profile_edge": ((prof or {}).get("edge_meta") or {}).get("date"),
             "rosters": (rost or {}).get("date")}
    check("json_dates_match", all(isinstance(v, str) and v == d for v in dates.values()), True, dates)
    check("why_reproduces_published", reproduce_why(why, lee_p.get("twS")) if lee_p.get("twS") is not None else True, True)
    # contract market: official tracker vs model input (known v1.0 definition gap: warning, documented in DATA LAB)
    model_open = next((f["raw"] for f in (why or {}).get("features", []) if f["feature"] == "open_slots"), None)
    if rost:
        check("tracker_within_cap", rost["filled"] <= rost["total_slots"], True, f"{rost['filled']}/{rost['total_slots']}")
        check("tracker_vs_model_open_slots", model_open is not None and abs((rost["total_slots"] - rost["filled"]) - model_open) <= 3, False,
              f"tracker open {rost['total_slots'] - rost['filled']} vs model input {model_open}")
    # Final team games must exist in the game-log feed. A missing Lee row
    # alone is not proof of a collection error (he may have been inactive).
    schedule = latest.get("past_schedule")
    check("schedule_available", isinstance(schedule, list), True)
    if isinstance(schedule, list):
        normalize = lambda x: str(x).zfill(10)
        ids = {normalize(x) for x in cur.GAME_ID}
        missing = [x["game_id"] for x in schedule if normalize(x["game_id"]) not in ids]
        check("final_team_games_present", not missing, True, missing[:10])
        lee_ids = {normalize(x) for x in lee.GAME_ID}
        absent = [x["game_id"] for x in schedule if normalize(x["game_id"]) not in lee_ids]
        check("lee_absence_requires_review", not absent, False, absent[:10])
    try:
        lag = (datetime.now(timezone.utc) - pd.Timestamp(latest["updated_at"]).to_pydatetime()).total_seconds() / 3600
        fresh = 0 <= lag <= 36
    except (KeyError, TypeError, ValueError):
        lag, fresh = None, False
    check("export_timestamp_fresh", fresh, True, lag)
    severe = [c for c in out if not c["ok"] and c["severity"] == "severe"]
    res = dict(generated_at=datetime.now(timezone.utc).isoformat(), data_date=d, passed=not severe,
               n=len(out), failed_severe=len(severe), warnings=sum(1 for c in out if not c["ok"] and c["severity"] == "warn"), checks=out)
    (WEB / "checks.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    for c in out:
        print(("OK  " if c["ok"] else ("FAIL" if c["severity"] == "severe" else "WARN")), c["key"], "" if c["ok"] else c["detail"])
    if severe:
        print("SEVERE FAILURES: not publishing", [c["key"] for c in severe])
        sys.exit(1)


if __name__ == "__main__":
    main()
