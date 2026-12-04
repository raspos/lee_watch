"""Archive observed official two-way tracker rosters, not inferred history."""
from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "pages"
PROC = ROOT / "data" / "processed"
OUT = ROOT / "web" / "public" / "data" / "tracker-history"


def archive():
    meta = json.loads((RAW / "twowayplayers.meta.json").read_text(encoding="utf-8"))
    fetched = datetime.fromisoformat(meta["fetched_at"].replace("Z", "+00:00"))
    if fetched.tzinfo is None:
        raise ValueError("Tracker timestamp lacks timezone")
    source = meta["url"]
    if source != "https://gleague.nba.com/twowayplayers":
        raise ValueError("Unexpected tracker source")
    with (PROC / "twoway_tracker.csv").open(encoding="utf-8", newline="") as f:
        players = sorted(csv.DictReader(f), key=lambda r: (r["nba_team"], r["name"], r["gl_team"]))
    if not players:
        raise ValueError("Empty official tracker")
    if len({(r["name"], r["nba_team"]) for r in players}) != len(players):
        raise ValueError("Duplicate tracker rows")
    data = dict(source=source, fetched_at=fetched.isoformat(), filled=len(players), players=players)
    payload = json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    digest = hashlib.sha256(payload.encode()).hexdigest()
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / (fetched.strftime("%Y%m%dT%H%M%S") + "-" + digest[:12] + ".json")
    if not path.exists():
        path.write_text(payload, encoding="utf-8")
    elif path.read_text(encoding="utf-8") != payload:
        raise ValueError("Tracker snapshot collision")
    print("Archived official tracker:", path.name)
    return path
