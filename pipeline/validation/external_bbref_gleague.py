"""Pre-registered stratified sample (data/validation/external_sample_plan.json) vs
Basketball-Reference G League player season totals.

RealGM, named in the plan as the first choice, served a Cloudflare bot challenge to both
scripted and browser access after one page; it was not bypassed. Basketball-Reference is
used for the same, unchanged sample. robots.txt allows /search/ and /gleague/players/
(crawl-delay 3); requests are spaced 4.5 s. Raw pages stay in data/raw/external (not published).
Same upstream caveat: BBRef G League stats are compiled from league box scores.

Usage: python -m pipeline.validation.external_bbref_gleague
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse
from datetime import datetime, timezone
from html import unescape
from pathlib import Path

import pandas as pd
import requests

from pipeline.validation.external_bbref import norm

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "data" / "raw" / "external" / "bbref_gleague"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
FIELDS = {"g": "GP", "fg": "FGM", "fga": "FGA", "fg3": "FG3M", "fg3a": "FG3A", "ft": "FTM", "fta": "FTA",
          "trb": "REB", "ast": "AST", "pts": "PTS"}
_last = [0.0]


def get(url, path):
    if path.exists():
        return path.read_text(encoding="utf-8")
    wait = 4.5 - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    r = requests.get(url, headers={"User-Agent": UA}, timeout=60)
    _last[0] = time.time()
    if r.status_code != 200:
        return None
    path.write_text(r.text, encoding="utf-8")
    return r.text


def candidates(name):
    q = urllib.parse.quote_plus(name)
    html = get(f"https://www.basketball-reference.com/search/search.fcgi?search={q}", SRC / f"search_{norm(name).replace(' ', '_')}.html")
    if html is None:
        return []
    return sorted(set(re.findall(r'/gleague/players/\w/(\w+)\.html', html)))


def totals(slug):
    """{'regular': rows, 'showcase': rows} from tables nbdl_totals-reg / nbdl_totals-sc."""
    html = get(f"https://www.basketball-reference.com/gleague/players/{slug[0]}/{slug}.html", SRC / f"{slug}.html")
    if html is None:
        return None
    s = html.replace("<!--", "").replace("-->", "")
    out = {}
    for typ, tid in (("regular", "nbdl_totals-reg"), ("showcase", "nbdl_totals-sc")):
        i = s.find(f'id="{tid}"')
        if i < 0:
            continue
        t = s[i: s.find("</table>", i)]
        rows = []
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", t, flags=re.S):
            cells = {m[0]: re.sub("<[^>]+>", "", m[1]).strip() for m in re.findall(r'data-stat="(\w+)"[^>]*>(.*?)</t[dh]>', tr)}
            if re.fullmatch(r"\d{4}-\d{2}", cells.get("season", "")) and cells.get("g"):
                rows.append(cells)
        out[typ] = rows
    return out


def main():
    SRC.mkdir(parents=True, exist_ok=True)
    plan = json.loads((ROOT / "data" / "validation" / "external_sample_plan.json").read_text(encoding="utf-8"))
    g = pd.read_parquet(ROOT / "data" / "processed" / "gl_games.parquet")
    g = g[g.game_type != "playoffs"]
    out = []
    for s in plan["sample"]:
        mine = g[(g.PLAYER_ID == s["PLAYER_ID"]) & (g.season == s["season"])]
        rec = dict(player_id=s["PLAYER_ID"], name=s["name"], season=s["season"], stratum=s["stratum"], status=None)
        mineagg = dict(GP=int(mine.GAME_ID.nunique()), **{v: int(mine[v].sum()) for v in FIELDS.values() if v != "GP"})
        rec["v1"] = mineagg
        best = None
        yr = s["season"]
        for slug in candidates(s["name"])[:4]:
            tabs = totals(slug)
            if not tabs:
                continue
            ext, ok = {v: 0 for v in FIELDS.values()}, False
            for typ in ("regular", "showcase"):
                sea = [r for r in tabs.get(typ, []) if r.get("season") == yr]
                if not sea:
                    continue
                tot = next((r for r in sea if r.get("team_id") in ("TOT", "2TM", "3TM")), None)
                use = [tot] if tot else sea
                for r_ in use:
                    for k, v in FIELDS.items():
                        ext[v] += int(float(r_.get(k) or 0))
                ok = True
            if not ok:
                continue
            if best is None or abs(ext["GP"] - mineagg["GP"]) < abs(best[1]["GP"] - mineagg["GP"]):
                best = (slug, ext)
        if best is None:
            rec["status"] = "not_found"
        else:
            rec["bbref_id"], rec["bbref"] = best
            rec["diff"] = {k: rec["bbref"][k] - mineagg[k] for k in mineagg if rec["bbref"][k] != mineagg[k]}
            rec["status"] = "match" if not rec["diff"] else "differs"
        out.append(rec)
        print(s["season"], s["name"], rec["status"], rec.get("diff"), flush=True)
    df = pd.DataFrame(out)
    found = df[df.status != "not_found"]
    nf = sum(len(FIELDS) for _ in range(len(found)))
    nd = sum(len(d) for d in found["diff"]) if len(found) else 0
    res = dict(generated_at=datetime.now(timezone.utc).isoformat(), plan_revision=plan.get("revision"),
               source="https://www.basketball-reference.com/gleague/players/", substitution="RealGM blocked by Cloudflare bot challenge; not bypassed",
               sampled=len(df), found=int(len(found)), not_found=int((df.status == "not_found").sum()),
               player_seasons_all_fields_match=int((found.status == "match").sum()),
               fields_compared=nf, fields_differ=nd, field_match_rate=(1 - nd / nf) if nf else None,
               by_stratum=df.groupby("stratum").status.value_counts().unstack(fill_value=0).to_dict("index"),
               rows=out)
    (ROOT / "docs" / "external-bbref-gleague-results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
    print({k: res[k] for k in ("sampled", "found", "not_found", "player_seasons_all_fields_match", "fields_compared", "fields_differ", "field_match_rate")})


if __name__ == "__main__":
    main()
