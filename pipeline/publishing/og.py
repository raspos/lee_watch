"""Open Graph share image (1200x630): Lee photo + latest validated two-way probability.

The photo is a Korea national-team photo (KBA gallery) and is labelled as such, so it is
never presented as a G League game photo.
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web" / "public"
FONTS = Path(__file__).parent / "fonts"


def font(name, size):
    return ImageFont.truetype(str(FONTS / name), size)


def main():
    latest = json.loads((WEB / "data" / "latest.json").read_text(encoding="utf-8"))
    photos = json.loads((WEB / "data" / "photos.json").read_text(encoding="utf-8"))["items"]
    p = next((x for x in photos if x["era"] == "national"), None) or next(x for x in photos if x["kind"] == "photo")
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), (18, 18, 18))
    ph = Image.open(WEB / p["files"]["1600"]).convert("RGB")
    # right side photo, cover crop
    tw, th = 640, H
    r = max(tw / ph.width, th / ph.height)
    ph = ph.resize((int(ph.width * r), int(ph.height * r)))
    left = (ph.width - tw) // 2
    ph = ph.crop((left, 0, left + tw, th))
    img.paste(ph, (W - tw, 0))
    d = ImageDraw.Draw(img)
    # orange slash
    d.polygon([(W - tw - 40, 0), (W - tw + 30, 0), (W - tw - 10, H), (W - tw - 80, H)], fill=(217, 72, 15))
    d.rectangle([0, 0, W - tw - 60, H], fill=(18, 18, 18))
    d.polygon([(W - tw - 60, 0), (W - tw - 40, 0), (W - tw - 80, H), (W - tw - 60, H)], fill=(18, 18, 18))
    x = 56
    d.text((x, 52), "DataBrew SPORTS · WATCH", font=font("Oswald.ttf", 22), fill=(164, 159, 148))
    d.text((x, 86), "이현중 WATCH", font=font("Pretendard-Black.otf", 68), fill=(255, 255, 255))
    d.text((x, 166), "ROAD TO THE NBA", font=font("Oswald.ttf", 40), fill=(247, 103, 7))
    lee = latest.get("lee") or {}
    validated = latest["model"]["status"] == "validated" and lee.get("twS") is not None
    if validated:
        d.text((x, 252), "이번 시즌 투웨이 계약 확률", font=font("Pretendard-SemiBold.otf", 28), fill=(201, 195, 182))
        d.text((x - 4, 280), f"{round(lee['twS'] * 100)}%", font=font("Oswald.ttf", 190), fill=(255, 255, 255))
        d.text((x, 520), f"NBA 계약 {round(lee['anyS'] * 100)}% · 기준일 {latest['data_date']}", font=font("Pretendard-SemiBold.otf", 26), fill=(201, 195, 182))
    else:
        d.text((x, 300), "NBA까지, 한 경기씩.", font=font("Pretendard-Black.otf", 52), fill=(255, 255, 255))
        d.text((x, 380), "모형 검증 중", font=font("Pretendard-SemiBold.otf", 30), fill=(247, 103, 7))
    cap = (f"사진: 대한민국농구협회 · 국가대표 {p['date'][:7].replace('-', '.')}" if p["era"] == "national"
           else f"사진: {p['credit']} · {p['date'][:7].replace('-', '.')}")
    d.rectangle([W - tw, H - 40, W, H], fill=(0, 0, 0))
    d.text((W - tw + 14, H - 32), cap, font=font("Pretendard-SemiBold.otf", 18), fill=(220, 214, 200))
    img.save(WEB / "og.png", optimize=True)
    print("og.png", "validated" if validated else "pending")


if __name__ == "__main__":
    main()
