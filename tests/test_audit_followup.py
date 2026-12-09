import json
from copy import deepcopy
from pathlib import Path

from pipeline.validation.daily_checks import valid_probability, valid_interval, reproduce_why
from pipeline.models.c7 import conversion_direction, paired_brier, design_subset
from pipeline.models import train as T

WEB = Path(__file__).resolve().parents[1] / "web" / "public" / "data"


def test_probability_ranges():
    assert valid_probability(0) and valid_probability(1)
    assert not valid_probability(True) and not valid_probability(float("nan"))
    assert not valid_probability(-.1)
    assert valid_interval({"twS": .3, "twS_lo": .1, "twS_hi": .5}, "twS")
    assert not valid_interval({"twS": .3, "twS_lo": .6, "twS_hi": .5}, "twS")


def test_independent_reproduction_and_tampering():
    why = json.loads((WEB / "lab" / "why.json").read_text(encoding="utf-8"))
    latest = json.loads((WEB / "latest.json").read_text(encoding="utf-8"))
    if latest["lee"] and latest["lee"]["twS"] is not None:
        assert reproduce_why(why, latest["lee"]["twS"])
        bad = deepcopy(why)
        bad["features"][0]["coef"] += 1
        assert not reproduce_why(bad, latest["lee"]["twS"])
        assert not reproduce_why(why, 1.0)


def test_conversion_directions():
    assert conversion_direction("Team converted Player's contract to a Two-Way Contract.") == "to_two_way"
    assert conversion_direction("Team converted Player's Two-Way Contract to a Standard NBA Contract.") == "to_nba"
    assert conversion_direction("Contract converted.") == "unknown"


def test_paired_brier():
    a = paired_brier([0, 1, 0, 1], [.2, .8, .1, .9], [.2, .8, .1, .9], [1, 1, 2, 2], repeats=50)
    assert a["relative_delta"] == 0 and a["noninferior"]
    b = paired_brier([0, 1], [.1, .9], [.4, .6], [1, 2], repeats=50)
    assert b["relative_delta"] > 0 and not b["noninferior"]


def test_design_subset_restores_legacy():
    n, i = list(T.NUM), list(T.INTERACTIONS)
    with design_subset({"open_slots"}):
        assert "open_slots" not in T.NUM
        assert not any("open_slots" in pair for pair in T.INTERACTIONS)
    assert T.NUM == n and T.INTERACTIONS == i
