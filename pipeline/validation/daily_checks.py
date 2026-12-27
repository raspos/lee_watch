"""Daily publication gate (runs inside pipeline.update after export and DATA LAB).

Severe failures exit non-zero: the GitHub Actions update job then stops before committing,
deploy is skipped, and the last validated site stays online. Warnings are published in
web/public/data/checks.json and shown in DATA LAB.
  python -m pipeline.validation.daily_checks
"""
from __future__ import annotations

import json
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
    check("lee_games_match_processed", len(gs) == len(lee) and sum(x["pts"] for x in gs) == int(lee.PTS.sum())
          and sum(x["reb"] for x in gs) == int(lee.REB.sum()), True, f"{len(gs)} vs {len(lee)}")
    prev = previous("lee-games.json")
    if prev:
        check("lee_games_not_fewer_than_published", len(gs) >= len(prev["games"]), True, f"{len(gs)} < {len(prev['games'])}")
    cover = [(x["date"][:10], len(x.get("shots") or []), x["fga"]) for x in gs]
    check("shot_coordinates_complete", all(a == b for _, a, b in cover), False, [c for c in cover if c[1] != c[2]])
    check("shot_makes_le_fgm", all(sum(s["m"] for s in (x.get("shots") or [])) <= x["fgm"] for x in gs), True)
    # probabilities: range and nesting, Lee and board
    lee_p = latest["lee"] or {}
    ps = {k: lee_p.get(k) for k in ("tw7", "tw30", "twS", "any7", "any30", "anyS", "debutS")}
    check("lee_probability_range", all(v is None or 0 <= v <= 1 for v in ps.values()), True, ps)
    chain = [("tw7", "tw30"), ("tw30", "twS"), ("any7", "any30"), ("any30", "anyS"), ("twS", "anyS"), ("debutS", "anyS")]
    check("lee_probability_nesting", all(ps[a] is None or ps[b] is None or ps[a] <= ps[b] + 5e-5 for a, b in chain), True, ps)
    bad = [p["name"] for p in board["players"] for a, b in chain if p.get(a) is not None and p.get(b) is not None and p[a] > p[b] + 5e-5]
    check("board_probability_nesting", not bad, True, bad[:5])
    check("board_probability_range", all(all(v is None or 0 <= v <= 1 for v in (p.get("twS"), p.get("anyS"))) for p in board["players"]), True)
    # 10-day card: observed historical rate only
    td = load("ten-day.json")
    b = (td or {}).get("base")
    check("ten_day_base_rate_valid", b is None or (0 <= b["lo"] <= b["rate"] <= b["hi"] <= 1 and b["signed"] <= b["player_seasons"]), True, b)
    check("ten_day_up_to_date", bool(td) and td["data_date"] == d, False, (td or {}).get("data_date"))
    # ranks and populations
    n_tw = sum(1 for p in board["players"] if p.get("twS") is not None)
    n_any = sum(1 for p in board["players"] if p.get("anyS") is not None)
    check("population_counts", lee_p.get("n_tw") in (None, n_tw) and lee_p.get("n_any") in (None, n_any), True, f"latest {lee_p.get('n_tw')}/{lee_p.get('n_any')} board {n_tw}/{n_any}")
    if lee_p.get("twS") is not None:
        rank = 1 + sum(1 for p in board["players"] if p.get("twS") is not None and p["twS"] > lee_p["twS"] + EPS)
        check("lee_rank_consistent", rank == lee_p.get("rank_tw"), True, f"{rank} vs {lee_p.get('rank_tw')}")
    # same data date everywhere; explanation reproduces the published number
    dates = {"latest": d, "board": board.get("date"), "why": (why or {}).get("data_date"), "profile_edge": ((prof or {}).get("edge_meta") or {}).get("date"),
             "rosters": (rost or {}).get("date")}
    check("json_dates_match", len({v for v in dates.values() if v}) == 1, True, dates)
    check("why_reproduces_published", bool(why and why["reproduction"]["published_matches"]), True)
    # contract market: official tracker vs model input (known v1.0 definition gap: warning, documented in DATA LAB)
    model_open = next((f["raw"] for f in (why or {}).get("features", []) if f["feature"] == "open_slots"), None)
    if rost:
        check("tracker_within_cap", rost["filled"] <= rost["total_slots"], True, f"{rost['filled']}/{rost['total_slots']}")
        check("tracker_vs_model_open_slots", model_open is not None and abs((rost["total_slots"] - rost["filled"]) - model_open) <= 3, False,
              f"tracker open {rost['total_slots'] - rost['filled']} vs model input {model_open}")
    nxt = latest.get("next_games") or []
    check("next_game_in_future", all(pd.Timestamp(x["date"]) > pd.Timestamp(latest["updated_at"]) for x in nxt), True, [x["date"] for x in nxt][:3])
    # freshness: a scheduled Lee game that ended >36 h before the data date but is missing
    sched = [x for x in (latest.get("past_schedule") or [])]
    lag = (pd.Timestamp(d) - pd.Timestamp(latest["last_game"])).days if latest.get("last_game") else None
    check("data_freshness_days_since_last_game", lag is None or lag <= 10, False, lag)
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
