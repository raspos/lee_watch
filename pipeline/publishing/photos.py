"""Build the Lee Hyun-jung photo archive (web/public/photos) and its manifest.

Each entry records original URL, date, event, source, and usage terms.
Images are resized to 1600px and 800px WebP for mobile.
"""
from __future__ import annotations

import io
import json
from pathlib import Path

import requests
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "photos"
OUT = ROOT / "web" / "public" / "photos"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130 Safari/537.36"
KBA_IMG = "https://www.koreabasketball.or.kr/function/image.php?path=gallery&attach_path=&filename={}"
KBA_ALBUM = "https://www.koreabasketball.or.kr/media_center/gallery_list.php (앨범 board_idx={})"
KBA_TERMS = ("대한민국농구협회 갤러리. 사이트 표기 'COPYRIGHT 2018 KOREA BASKETBALL ASSOCIATION. "
             "ALL RIGHTS RESERVED.' 별도 이용 허락 미확보 — 출처 표기 후 사용, 권리자 요청 시 즉시 삭제.")

KBA_EVENTS = {
    22044: ("2025-12-01", "FIBA 농구 월드컵 2027 아시아 예선 1차 윈도우 vs 중국 (홈)", "FIBA World Cup 2027 Asian Qualifiers W1 vs China (home)"),
    22043: ("2025-11-28", "FIBA 농구 월드컵 2027 아시아 예선 1차 윈도우 vs 중국 (원정)", "FIBA World Cup 2027 Asian Qualifiers W1 vs China (away)"),
    21887: ("2025-07-20", "2025 남자농구 국가대표 평가전 vs 카타르", "2025 Korea men's national team friendly vs Qatar"),
    21886: ("2025-07-18", "2025 남자농구 국가대표 평가전 vs 카타르", "2025 Korea men's national team friendly vs Qatar"),
    21885: ("2025-07-13", "2025 남자농구 국가대표 평가전 vs 일본", "2025 Korea men's national team friendly vs Japan"),
    21884: ("2025-07-11", "2025 남자농구 국가대표 평가전 vs 일본", "2025 Korea men's national team friendly vs Japan"),
}
# indices into data/raw/photos/kba/lee_hits.json, chosen after viewing all 31 photos
KBA_PICKS = [0, 3, 4, 10, 11, 14, 17, 18, 21, 24, 26, 27, 28, 30]


def save_variants(img: Image.Image, stem: str):
    OUT.mkdir(parents=True, exist_ok=True)
    img = img.convert("RGB")
    files = {}
    for w in (1600, 800):
        im = img.copy()
        if im.width > w:
            im = im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
        p = OUT / f"{stem}-{w}.webp"
        im.save(p, "WEBP", quality=80)
        files[str(w)] = f"photos/{p.name}"
    return files, img.size


def main():
    items = []
    # 1) Davidson era — Wikimedia Commons, public domain (US Naval Academy photo)
    local = RAW / "davidson.jpg"
    if not local.exists():
        url = "https://commons.wikimedia.org/wiki/Special:FilePath/Lee_Hyun-jung_(cropped).jpg?width=1600"
        r = requests.get(url, headers={"User-Agent": "lee-watch/1.0 (https://raspos.github.io/lee_watch/)"}, timeout=120)
        r.raise_for_status(); local.write_bytes(r.content)
    files, size = save_variants(Image.open(local), "davidson-2019")
    items.append(dict(id="davidson-2019", era="college", date="2019-11-07",
                      event_ko="데이비슨대 — 미 해군사관학교 방문 (Veterans Classic)",
                      event_en="Davidson College at the U.S. Naval Academy (Veterans Classic)",
                      source="Wikimedia Commons / United States Naval Academy Photo Archive",
                      original_url="https://commons.wikimedia.org/wiki/File:Lee_Hyun-jung_(cropped).jpg",
                      license="Public domain (미국 연방정부 저작물)",
                      credit="U.S. Naval Academy / Public domain", files=files, size=size,
                      kind="photo", context="team_tour"))
    # 2) current G League — official NBA G League headshot (hot-linked, not re-hosted)
    items.append(dict(id="gleague-headshot-2026", era="gleague2", date="2026-11",
                      event_ko="립시티 리믹스 공식 프로필", event_en="Rip City Remix official headshot",
                      source="NBA G League (gleague.nba.com)",
                      original_url="https://ak-static.cms.nba.com/wp-content/uploads/headshots/gleague/1040x760/1631253.png",
                      license="NBA/G League 공식 헤드샷. 원본 주소 링크로만 표시(재배포 안 함).",
                      credit="NBA G League", files={"1600": "https://ak-static.cms.nba.com/wp-content/uploads/headshots/gleague/1040x760/1631253.png",
                                                    "800": "https://ak-static.cms.nba.com/wp-content/uploads/headshots/gleague/1040x760/1631253.png"},
                      size=[1040, 760], kind="headshot", context="profile"))
    # 3) Korea national team — KBA gallery
    hits = json.loads((RAW / "kba" / "lee_hits.json").read_text(encoding="utf-8"))
    for i in KBA_PICKS:
        h = hits[i]
        date, ko, en = KBA_EVENTS[h["album"]]
        img = Image.open(RAW / "kba" / f"{h['server']}.jpg")
        stem = f"korea-{date}-{h['server'][-6:]}"
        files, size = save_variants(img, stem)
        cap = h["file"].replace("[꾸미기]", "").rsplit(".", 1)[0].replace("_", " ")
        items.append(dict(id=stem, era="national", date=date, event_ko=ko, event_en=en,
                          caption_ko=cap, source="대한민국농구협회 (KBA) 미디어센터 갤러리",
                          original_url=KBA_IMG.format(h["server"]),
                          album=KBA_ALBUM.format(h["album"]), license=KBA_TERMS,
                          credit="사진 대한민국농구협회", files=files, size=size, kind="photo",
                          context="national_team"))
    # eras with no usable photo found (recorded so the UI shows typography instead)
    missing = [
        dict(era="draft", note_ko="2022 NBA 드래프트 도전 — 이용 조건이 확인된 사진 없음"),
        dict(era="gleague1", note_ko="2022-23 산타크루즈 워리어스 — 공식 헤드샷은 현재 소속만 제공"),
        dict(era="nbl", note_ko="2023-24 호주 NBL 일라와라 호크스 — 자유 이용 사진 없음"),
        dict(era="bleague", note_ko="2024-26 일본 B리그 나가사키 벨카 — 자유 이용 사진 없음"),
    ]
    manifest = dict(items=items, missing_eras=missing)
    (ROOT / "web" / "public" / "data").mkdir(parents=True, exist_ok=True)
    (ROOT / "web" / "public" / "data" / "photos.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(items), "photos")


if __name__ == "__main__":
    main()
