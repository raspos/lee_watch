import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {verifyData, verifyPages} from "./check-pages.mjs";

function release() {
  const keys = ["latest", "data-status", "checks", "lee-games", "callup-board", "lab/sim-gate"];
  return Object.fromEntries(keys.map(name => [
    name + ".json", JSON.parse(readFileSync("dist/data/" + name + ".json", "utf8")),
  ]));
}
test("the deployed bundle contains the current source data and linked assets", () => {
  assert.ok(verifyPages("dist", "public").games > 0);
});
test("reject missing or inconsistent data while retaining non-fatal warnings", () => {
  const valid = release();
  assert.equal(verifyData(valid).warnings, valid["checks.json"].warnings);
  for (const change of [
    d => delete d["data-status.json"],
    d => d["data-status.json"].data_date = "",
    d => d["latest.json"].updated_at = "",
    d => d["checks.json"].failed_severe++,
    d => d["checks.json"].checks.length = 0,
    d => d["lee-games.json"].games.push(d["lee-games.json"].games[0]),
    d => d["latest.json"].lee.twS = 5,
    d => d["lab/sim-gate.json"] = {ok: true, landmark: "stale"},
  ]) {
    const bad = structuredClone(valid);
    change(bad);
    assert.throws(() => verifyData(bad));
  }
});
