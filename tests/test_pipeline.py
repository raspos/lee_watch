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
