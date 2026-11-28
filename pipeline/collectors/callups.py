"""Parse official NBA G League season call-up lists and the live Two-Way tracker.

Source pages (gleague.nba.com) are cached in data/raw/pages. Output:
data/processed/callups_official.csv, data/processed/twoway_tracker.csv
"""
from __future__ import annotations

import csv
import html
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from pipeline.collectors.http import ROOT, UA

PAGES = ROOT / "data" / "raw" / "pages"
PROC = ROOT / "data" / "processed"
CALLUP_PAGES = {
    "2017-18": "nba-call-ups-for-the-2017-18-season",
    "2018-19": "nba-call-ups-from-the-2018-19-season",
    "2019-20": "nba-call-ups-for-the-2019-20-season",
    "2020-21": "nba-call-ups-for-the-2020-21-season",
    "2021-22": "nba-call-ups-for-the-2021-22-season",
    "2022-23": "nba-call-ups-from-the-2022-23-season",
    "2023-24": "nba-call-ups-2023-24",
    "2024-25": "nba-call-ups-2024-25",
    "2025-26": "nba-call-ups-2025-26",
    "2026-27": "nba-call-ups-2026-27",
}
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def get_page(slug: str, refresh=False) -> str:
    p = PAGES / f"{slug}.html"
    if p.exists() and not refresh:
        return p.read_text(encoding="utf-8")
    PAGES.mkdir(parents=True, exist_ok=True)
    r = requests.get(f"https://gleague.nba.com/{slug}", headers={"User-Agent": UA}, timeout=60)
    r.raise_for_status()
    p.write_text(r.text, encoding="utf-8")
    (PAGES / f"{slug}.meta.json").write_text(
        '{"url": "https://gleague.nba.com/%s", "fetched_at": "%s"}' % (
            slug, datetime.now(timezone.utc).isoformat()), encoding="utf-8")
    time.sleep(1)
    return r.text


def clean(x: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x))).strip()


def tables(t: str):
    for tb in re.findall(r"<table.*?</table>", t, re.S):
        out = []
        for tr in re.findall(r"<tr.*?</tr>", tb, re.S):
            cells = [clean(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)]
            if any(cells):
                out.append(cells)
        yield out


def parse_date(s: str, season: str):
    s = s.replace("Sept", "Sep").replace(".", "").strip()
    m = re.match(r"([A-Za-z]{3})[a-z]* (\d{1,2}),? ?(\d{4})?", s)
    if not m:
        m2 = re.match(r"(\d{1,2})/(\d{1,2})/(\d{2,4})", s)
        if m2:
            y = int(m2.group(3)); y = y + 2000 if y < 100 else y
            return f"{y:04d}-{int(m2.group(1)):02d}-{int(m2.group(2)):02d}"
        return None
    mon = MONTHS.get(m.group(1).lower())
    if not mon:
        return None
    day = int(m.group(2))
    if m.group(3):
        y = int(m.group(3))
    else:
        y0 = int(season[:4]); y = y0 if mon >= 7 else y0 + 1
    return f"{y:04d}-{mon:02d}-{day:02d}"


def norm_type(s: str) -> str:
    s0 = s.lower().replace("official release", "").strip()
    if s0 == "":
        return "unknown"
    if "two" in s0:
        return "two_way"
    if "10" in s0 or "ten" in s0 or "hardship" in s0:
        return "ten_day"
    if "convert" in s0:
        return "converted"
    if s0.strip() == "":
        return "unknown"
    return "standard"


def parse_callups(refresh_current=False):
    out, issues = [], []
    for season, slug in CALLUP_PAGES.items():
        t = get_page(slug, refresh=refresh_current and season == "2026-27")
        n = 0
        for tb in tables(t):
            hi = next((i for i, r in enumerate(tb)
                       if any(c.upper() in ("NAME", "PLAYER", "PLAYER NAME") for c in r)), None)
            if hi is None:
                continue
            head = [h.upper() for h in tb[hi]]
            tb = tb[hi:]
            if "TYPE" not in head and "MORE" in head:
                head[head.index("MORE")] = "TYPE"
            idx = {k: next((i for i, h in enumerate(head) if k in h), None)
                   for k in ("NAME", "G LEAGUE", "NBA TEAM", "DATE", "TYPE")}
            if idx["NAME"] is None:
                idx["NAME"] = next(i for i, h in enumerate(head) if "PLAYER" in h)
            if idx["NBA TEAM"] is None:
                idx["NBA TEAM"] = next((i for i, h in enumerate(head) if h.startswith("NBA") and "LEAGUE" not in h), None)
            for r in tb[1:]:
                g = lambda k: r[idx[k]] if idx[k] is not None and idx[k] < len(r) else ""
                name = g("NAME")
                if not name:
                    continue
                d = parse_date(g("DATE"), season)
                if d is None:
                    issues.append({"season": season, "row": r})
                out.append({"season": season, "name": name, "gl_team": g("G LEAGUE"),
                            "nba_team": g("NBA TEAM"), "date": d or "", "raw_date": g("DATE"),
                            "type_raw": g("TYPE"), "type": norm_type(g("TYPE")),
                            "source_url": f"https://gleague.nba.com/{slug}"})
                n += 1
        print(season, n, flush=True)
    PROC.mkdir(parents=True, exist_ok=True)
    with open(PROC / "callups_official.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader(); w.writerows(out)
    print("issues", len(issues), issues[:5])
    return out


def parse_twoway_tracker(refresh=True):
    t = get_page("twowayplayers", refresh=refresh)
    rows = []
    for tb in tables(t):
        if tb and "Player Name" in tb[0]:
            for r in tb[1:]:
                if len(r) >= 3:
                    rows.append({"name": r[0], "nba_team": r[1], "gl_team": r[2]})
    with open(PROC / "twoway_tracker.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["name", "nba_team", "gl_team"])
        w.writeheader(); w.writerows(rows)
    print("two-way tracker rows", len(rows))
    return rows


if __name__ == "__main__":
    import sys
    parse_callups(refresh_current="--refresh" in sys.argv)
    parse_twoway_tracker(refresh="--refresh" in sys.argv)
