import json
import subprocess
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data" / "processed"
WEB = ROOT / "web" / "public" / "data"


@pytest.mark.skipif(not (PROC / "snapshots.parquet").exists(), reason="snapshots not built")
def test_no_future_games_in_snapshots():
    S = pd.read_parquet(PROC / "snapshots.parquet", columns=["landmark", "last_game"])
    assert (S.last_game < S.landmark).all()


@pytest.mark.skipif(not (PROC / "snapshots.parquet").exists(), reason="snapshots not built")
def test_outcomes_after_landmark():
    S = pd.read_parquet(PROC / "snapshots.parquet", columns=["landmark", "tw_date", "any_date"])
    for c in ("tw_date", "any_date"):
        x = S.dropna(subset=[c])
        assert (x[c] >= x.landmark).all()


def test_board_probabilities_consistent():
    b = json.loads((WEB / "callup-board.json").read_text(encoding="utf-8"))
    for p in b["players"]:
        if p["twS"] is not None and p["anyS"] is not None:
            assert p["twS"] <= p["anyS"] + 1e-9
        if p["tw30"] is not None and p["twS"] is not None:
            assert p["tw30"] <= p["twS"] + 1e-9


def test_unvalidated_model_publishes_no_probability():
    latest = json.loads((WEB / "latest.json").read_text(encoding="utf-8"))
    if latest["model"]["status"] != "validated":
        assert latest["lee"] is None or latest["lee"]["twS"] is None
        b = json.loads((WEB / "callup-board.json").read_text(encoding="utf-8"))
        assert all(p["anyS"] is None for p in b["players"])


def test_prediction_log_is_append_only():
    log = ROOT / "data" / "predictions" / "predictions.csv"
    if not log.exists():
        pytest.skip("no log yet")
    try:
        old = subprocess.run(["git", "show", "HEAD:data/predictions/predictions.csv"], cwd=ROOT,
                             capture_output=True, text=True, encoding="utf-8").stdout
    except Exception:
        pytest.skip("git unavailable")
    if not old:
        pytest.skip("log not committed yet")
    new = log.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert new.startswith(old.replace("\r\n", "\n")), "published predictions were modified"


LAB = WEB / "lab"


@pytest.mark.skipif(not (LAB / "why.json").exists(), reason="data lab not built")
def test_why_reproduces_published_probability():
    w = json.loads((LAB / "why.json").read_text(encoding="utf-8"))
    latest = json.loads((WEB / "latest.json").read_text(encoding="utf-8"))
    if w["data_date"] != latest["data_date"]:
        pytest.skip("explanation is for another date; the page hides it")
    assert w["reproduction"]["abs_diff"] < 1e-10
    assert w["reproduction"]["published_matches"]
    sc = w["shapley_check"]
    assert abs(sc["sum_logit"] - sc["expected_logit"]) < 1e-9
    assert abs(sc["sum_prob"] - sc["expected_prob"]) < 1e-9
    assert abs(sum(f["term"] for f in w["features"]) + w["intercept"] - w["logit"]) < 1e-6


@pytest.mark.skipif(not (WEB / "downloads" / "model_params.json").exists(), reason="downloads not built")
def test_numpy_reproduction_script():
    import importlib.util
    spec = importlib.util.spec_from_file_location("rep", ROOT / "pipeline" / "publishing" / "reproduce.py")
    rep = importlib.util.module_from_spec(spec); spec.loader.exec_module(rep)
    P = json.loads((WEB / "downloads" / "model_params.json").read_text(encoding="utf-8"))
    x = json.loads((WEB / "downloads" / "lee_latest_input.json").read_text(encoding="utf-8"))
    p, _ = rep.predict(P["twS"], x["features"])
    p30, _ = rep.predict(P["tw30"], x["features"])
    latest = json.loads((WEB / "latest.json").read_text(encoding="utf-8"))
    if x["data_date"] == latest["data_date"]:
        assert abs(max(p, p30, latest["lee"].get("tw7") or 0) - latest["lee"]["twS"]) < 5e-5


def test_next_games_exclude_past_games_left_as_scheduled():
    from datetime import datetime, timezone
    from pipeline.publishing.export import upcoming
    s = [dict(date="2026-12-31T20:00:00Z"), dict(date="2026-11-21T01:00:00Z"), dict(date="2026-12-29T23:00:00Z")]
    got = [g["date"] for g in upcoming(s, datetime(2026, 12, 27, tzinfo=timezone.utc))]
    assert got == ["2026-12-29T23:00:00Z", "2026-12-31T20:00:00Z"]


def test_winter_showcase_label_uses_venue_and_month():
    from pipeline.publishing.export import winter_showcase_ids
    g = lambda i, a, d: dict(gameId=i, arenaName=a, gameDateTimeUTC=d)
    s = dict(leagueSchedule=dict(gameDates=[dict(games=[
        g("2022600007", "Orange County Convention Center", "2026-12-20T01:00:00Z"),
        g("2022600051", "Chiles Center", "2026-12-29T23:00:00Z")])]))
    assert winter_showcase_ids(s) == {"2022600007"}


def test_ten_day_outcome_window():
    from pipeline.models.ten_day import outcome
    ts = pd.Timestamp
    D = pd.DataFrame(dict(PLAYER_ID=[1, 1, 2, 3], season=["2024-25"] * 4, landmark=[ts("2024-12-20"), ts("2025-01-20"), ts("2024-12-20"), ts("2024-12-20")],
                          days_to_end=[114, 83, 114, 114]))
    m = pd.DataFrame(dict(PLAYER_ID=[1, 2, 3], event=["sign_ten_day", "sign_ten_day", "sign_two_way"],
                          date=[ts("2025-01-10"), ts("2024-12-28"), ts("2025-02-01")]))
    # counted from Jan 5; already signed before the landmark -> 0; hardship deal before Jan 5 -> 0; two-way is not a 10-day deal
    assert outcome(D, m).tolist() == [1, 0, 0, 0]
