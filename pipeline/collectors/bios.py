"""commonplayerinfo for every player who appeared in a G League game (birthdate,
height, position, draft, school, country). Cached per player."""
import json
import sys

from pipeline.collectors.http import gl, rows, RAW


def main():
    ids = json.loads((RAW / "gl_player_ids.json").read_text())
    if len(sys.argv) > 1:
        ids = [int(x) for x in sys.argv[1:]]
    out, fail = [], []
    for i, pid in enumerate(ids):
        try:
            d = gl("commonplayerinfo", {"LeagueID": "20", "PlayerID": pid}, "bios", str(pid))
            r = rows(d)
            if r:
                out.append(r[0])
        except Exception as e:
            fail.append({"id": pid, "err": str(e)[:200]})
        if i % 100 == 0:
            print(i, len(out), len(fail), flush=True)
    (RAW / "bios_all.json").write_text(json.dumps({"rows": out, "fail": fail}), encoding="utf-8")
    print("done", len(out), "fail", len(fail))


if __name__ == "__main__":
    main()
