"""External publisher check of contract events: Basketball-Reference season transaction pages.

Basketball-Reference compiles transactions from team/league releases; it is a second publisher,
not proof of independent upstream collection. Pages fetched once by hand-rate (5 s apart,
robots.txt allows /leagues/), stored under data/raw/external/bbref (not redistributed).

Checks (census, not sample):
  1. every v1.0 outcome event (first new contract per at-risk player-season, two-way and any)
     -> is there a BBRef signing/claim of the same player within ±3 days? Same contract type?
  2. reverse recall: every BBRef in-season two-way signing of a player who was in the v1.0
     at-risk two-way cohort the week before -> did v1.0 record the event?
  3. no-event check for the pre-registered sample (data/validation/external_sample_plan.json).
Writes docs/external-bbref-results.json
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime, timezone
from html import unescape
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "data" / "raw" / "external" / "bbref"
PROC = ROOT / "data" / "processed"


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z ]", " ", s.replace("-", " ").replace(".", "").replace("'", ""))
    return " ".join(w for w in s.split() if w not in {"jr", "sr", "ii", "iii", "iv"})


def parse(year: int) -> pd.DataFrame:
    html = (SRC / f"NBA_{year}_transactions.html").read_text(encoding="utf-8")
    out = []
    for li in re.findall(r"<li><span>(.*?)</span>(.*?)</li>", html, flags=re.S):
        date = pd.to_datetime(li[0], errors="coerce")
        for p in re.findall(r"<p>(.*?)</p>", li[1], flags=re.S):
            text = unescape(re.sub(r"<[^>]+>", "", p))
            players = re.findall(r'href="/players/\w/(\w+)\.html">(.*?)</a>', p)
            low = text.lower()
            if "signed" in low:
                kind = ("two_way" if "two-way" in low else "ten_day" if "10-day" in low else
                        "exhibit10" if "exhibit 10" in low else "standard")
                if "converted" in low:
                    kind = "convert"
            elif "claimed" in low:
                kind = "claim"
            elif "converted" in low:
                kind = "convert"
            elif "waived" in low or "released" in low:
                kind = "waive"
            else:
                continue
            for slug, nm in players:
                out.append(dict(date=date, kind=kind, bbref_id=slug, name=unescape(nm), nk=norm(unescape(nm)), text=text[:200]))
    return pd.DataFrame(out)


def main():
    T = pd.concat([parse(y).assign(season=f"{y - 1}-{str(y)[2:]}") for y in range(2018, 2028)], ignore_index=True)
    S = pd.read_parquet(PROC / "snapshots.parquet")
    A = S[(S.at_risk == 1) & (S.observed == 1)]
    names = pd.read_parquet(PROC / "gl_games.parquet", columns=["PLAYER_ID", "PLAYER_NAME"]).drop_duplicates("PLAYER_ID")
    nk = dict(zip(names.PLAYER_ID, names.PLAYER_NAME.map(norm)))
    by = {k: g for k, g in T.groupby("nk")}
    sig = T[T.kind.isin(["two_way", "ten_day", "standard", "claim", "exhibit10", "convert"])]
    sig_by = {k: g for k, g in sig.groupby("nk")}
    res = dict(generated_at=datetime.now(timezone.utc).isoformat(), source="https://www.basketball-reference.com/leagues/NBA_YYYY_transactions.html",
               independence="second publisher compiled from team/league releases; not an independent upstream",
               bbref_rows=int(len(T)), bbref_by_kind=T.kind.value_counts().to_dict())
    # 1. outcome events
    ev = []
    for col, dcol, label in (("twS", "tw_date", "two_way"), ("anyS", "any_date", "any")):
        E = A[A[col] == 1]
        if label == "two_way":
            E = E[(E.twoway_eligible_approx == 1)]
        E = E.drop_duplicates(["PLAYER_ID", dcol])
        mv = pd.read_parquet(PROC / "signing_events.parquet")
        for r in E.itertuples():
            d = getattr(r, dcol)
            g = sig_by.get(nk.get(r.PLAYER_ID))
            hit = g[(g.date - d).abs() <= pd.Timedelta(days=3)] if g is not None else pd.DataFrame()
            v1 = mv[(mv.PLAYER_ID == r.PLAYER_ID) & (mv.date == d) & mv.new]
            v1_kind = v1.event.iloc[0] if len(v1) else None
            ev.append(dict(target=label, player_id=int(r.PLAYER_ID), name=r.name, season=r.season, date=str(d.date()),
                           v1_kind=v1_kind, found=bool(len(hit)), bbref_kind=hit.kind.iloc[0] if len(hit) else None,
                           bbref_date=str(hit.date.iloc[0].date()) if len(hit) else None,
                           day_diff=int((hit.date.iloc[0] - d).days) if len(hit) else None,
                           name_in_bbref=g is not None))
    ev = pd.DataFrame(ev)
    tmap = {"sign_two_way": "two_way", "sign_ten_day": "ten_day", "claim": "claim"}
    ev["type_agrees"] = [(b is not None) and (tmap.get(v, "standard") == b or (b == "standard" and v in ("sign_standard", "sign_rest_of_season", "sign_rookie_scale")))
                         for v, b in zip(ev.v1_kind, ev.bbref_kind)]
    summ = {}
    for t, g in ev.groupby("target"):
        f = g[g.found]
        summ[t] = dict(events=int(len(g)), found_within_3_days=int(g.found.sum()), found_rate=float(g.found.mean()),
                       same_day=int((f.day_diff == 0).sum()), type_agrees=int(f.type_agrees.sum()),
                       type_agree_rate_among_found=float(f.type_agrees.mean()) if len(f) else None,
                       name_not_in_bbref=int((~g.name_in_bbref).sum()))
    res["v1_events_vs_bbref"] = summ
    res["v1_events_not_found"] = ev[~ev.found].assign(day_diff=None).to_dict("records")
    res["v1_events_type_disagree"] = ev[ev.found & ~ev.type_agrees].to_dict("records")[:100]
    # 2. reverse recall: BBRef two-way signings of at-risk eligible players
    E2 = A[(A.twoway_eligible_approx == 1) & (A.days_to_deadline >= 0)]
    miss = []
    tw = T[T.kind == "two_way"]
    lmk = {k: g for k, g in E2.groupby("PLAYER_ID")}
    pid_by_nk = {}
    for p, k in nk.items():
        pid_by_nk.setdefault(k, []).append(p)
    hits = 0; checked = 0
    for r in tw.itertuples():
        for p in pid_by_nk.get(r.nk, []):
            g = lmk.get(p)
            if g is None:
                continue
            w = g[(g.landmark <= r.date) & (g.landmark > r.date - pd.Timedelta(days=7))]
            if not len(w):
                continue
            checked += 1
            got = (w.twS == 1).any() and (pd.to_datetime(w.tw_date) - r.date).abs().min() <= pd.Timedelta(days=3)
            hits += int(bool(got))
            if not got:
                miss.append(dict(player_id=int(p), name=r.name, bbref_date=str(r.date.date()), season=w.season.iloc[0],
                                 v1_tw_date=str(w.tw_date.iloc[-1]) if pd.notna(w.tw_date.iloc[-1]) else None, text=r.text))
    res["bbref_twoway_signings_of_at_risk_players"] = dict(checked=checked, recorded_by_v1=hits,
                                                         recall=hits / checked if checked else None, missed=miss)
    # 3. pre-registered no-event sample
    plan = json.loads((ROOT / "data" / "validation" / "external_sample_plan.json").read_text(encoding="utf-8"))
    ne = []
    for s in plan["sample"]:
        if not s["stratum"].startswith("no_event"):
            continue
        g = A[(A.PLAYER_ID == s["PLAYER_ID"]) & (A.season == s["season"])]
        lo, hi = g.landmark.min(), g.landmark.max() + pd.Timedelta(days=7)
        x = sig_by.get(nk.get(s["PLAYER_ID"]))
        x = x[(x.date >= lo) & (x.date <= hi)] if x is not None else pd.DataFrame()
        ne.append(dict(player_id=s["PLAYER_ID"], season=s["season"], name=s["name"], window=[str(lo.date()), str(hi.date())],
                       bbref_signings_in_window=x[["date", "kind", "text"]].astype(str).to_dict("records") if len(x) else []))
    res["no_event_sample"] = dict(n=len(ne), with_bbref_signing=sum(bool(z["bbref_signings_in_window"]) for z in ne), rows=ne)
    out = ROOT / "docs" / "external-bbref-results.json"
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("bbref_rows", "v1_events_vs_bbref")}, indent=1),
          {k: v for k, v in res["bbref_twoway_signings_of_at_risk_players"].items() if k != "missed"},
          res["no_event_sample"]["n"], res["no_event_sample"]["with_bbref_signing"])


if __name__ == "__main__":
    main()
