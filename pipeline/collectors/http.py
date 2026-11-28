"""Cached, throttled HTTP fetcher for official NBA / G League endpoints.

Every response is stored under data/raw/<bucket>/<key>.json together with a
sidecar .meta.json (url, fetched_at, status). Re-running never re-downloads a
cached file unless refresh=True.
"""
from __future__ import annotations

import hashlib
import json
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")
GL_HOST = "https://stats.gleague.nba.com/stats/"
HEADERS = {"User-Agent": UA, "Referer": "https://stats.gleague.nba.com/",
           "Accept": "application/json, text/plain, */*"}
MIN_INTERVAL = 1.0  # seconds between live requests
_last = [0.0]
_session = requests.Session()


def _key(url: str) -> str:
    return hashlib.sha1(url.encode()).hexdigest()[:16]


def fetch(url: str, bucket: str, name: str | None = None, refresh: bool = False,
          retries: int = 4, timeout: int = 60, as_json: bool = True):
    folder = RAW / bucket
    folder.mkdir(parents=True, exist_ok=True)
    stem = name or _key(url)
    path = folder / (stem + (".json" if as_json else ".html"))
    meta = folder / (stem + ".meta.json")
    if path.exists() and not refresh:
        txt = path.read_text(encoding="utf-8")
        return json.loads(txt) if as_json else txt
    err = None
    for attempt in range(retries):
        wait = MIN_INTERVAL - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        try:
            r = _session.get(url, headers=HEADERS, timeout=timeout)
            _last[0] = time.time()
            if r.status_code == 200:
                txt = r.text
                data = json.loads(txt) if as_json else txt
                path.write_text(txt, encoding="utf-8")
                meta.write_text(json.dumps({
                    "url": url, "status": 200,
                    "fetched_at": datetime.now(timezone.utc).isoformat(),
                    "bytes": len(txt)}, ensure_ascii=False), encoding="utf-8")
                return data
            err = f"HTTP {r.status_code}"
        except Exception as e:  # network / decode
            err = repr(e)
            _last[0] = time.time()
        time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"fetch failed {url}: {err}")


def gl(endpoint: str, params: dict, bucket: str, name: str | None = None,
       refresh: bool = False):
    url = GL_HOST + endpoint + "?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
    return fetch(url, bucket, name, refresh)


def rows(payload: dict, idx: int = 0) -> list[dict]:
    rs = payload["resultSets"][idx] if "resultSets" in payload else payload["resultSet"]
    h = rs["headers"]
    return [dict(zip(h, r)) for r in rs["rowSet"]]
