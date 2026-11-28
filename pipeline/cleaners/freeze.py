"""Freeze completed seasons into data/historical (committed once, never rewritten daily)."""
import glob
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
HIST = ROOT / "data" / "historical"
CURRENT = "2026-27"


def main():
    HIST.mkdir(parents=True, exist_ok=True)
    for folder in ("gamelog_gl", "gamelog_nba"):
        for pot in ("P", "T"):
            frames = []
            for f in sorted(glob.glob(str(RAW / folder / f"{pot}_*.json"))):
                if f.endswith(".meta.json"):
                    continue
                season = Path(f).stem.split("_")[1]
                if season >= CURRENT:
                    continue
                rs = json.loads(Path(f).read_text(encoding="utf-8"))["resultSets"][0]
                if rs["rowSet"]:
                    df = pd.DataFrame(rs["rowSet"], columns=rs["headers"]); df["season"] = season
                    frames.append(df)
            if frames:
                out = pd.concat(frames, ignore_index=True)
                if folder == "gamelog_nba" and pot == "T":
                    continue
                out.to_parquet(HIST / f"{folder}_{pot}.parquet", index=False, compression="zstd")
                print(folder, pot, len(out))
    b = pd.read_parquet(ROOT / "data" / "processed" / "bios.parquet")
    keep = [c for c in ["PERSON_ID", "DISPLAY_FIRST_LAST", "BIRTHDATE", "HEIGHT", "WEIGHT", "POSITION", "SCHOOL",
                        "COUNTRY", "DRAFT_YEAR", "DRAFT_ROUND", "DRAFT_NUMBER", "FROM_YEAR", "TO_YEAR", "height_in", "weight_lb"] if c in b]
    b[keep].to_parquet(HIST / "bios.parquet", index=False)
    print("bios", len(b))


if __name__ == "__main__":
    main()
