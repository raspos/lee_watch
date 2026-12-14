// Validate the real Pages build before upload, without loading the site or sending events.
import { strict as assert } from "node:assert";
import { readFileSync, readdirSync, lstatSync } from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

function read(root, name) {
  const path = join(root, name);
  assert(lstatSync(path).isFile(), "not a regular file: " + name);
  const bytes = readFileSync(path);
  assert(bytes.length > 0, "empty file: " + name);
  return bytes;
}

export function verifyData(data) {
  const latest = data["latest.json"];
  const date = latest.data_date;
  const status = data["data-status.json"];
  const checks = data["checks.json"];
  const games = data["lee-games.json"].games;
  assert(/^\d{4}-\d\d-\d\d$/.test(date) && new Date(date).toISOString().slice(0, 10) === date,
    "invalid data date");
  assert(Number.isFinite(Date.parse(latest.updated_at)) && latest.updated_at === status.updated_at,
    "different collection timestamps");
  assert(status.data_date === date && checks.data_date === date && data["callup-board.json"].date === date,
    "mixed release dates");
  assert(status.sources?.length && checks.passed === true && checks.failed_severe === 0 &&
    checks.checks.length === checks.n && checks.n > 0 &&
    checks.checks.every(x => x.severity !== "severe" || x.ok === true), "incomplete or failed data checks");
  assert(Array.isArray(games) && games.length && games.every(g => g.game_id && g.date <= date) &&
    games.length === new Set(games.map(g => g.game_id)).size &&
    games.map(g => g.date).sort().at(-1) === latest.last_game, "inconsistent game records");
  for (const key of ["twS", "anyS", "debutS", "tw7", "tw30", "any7", "any30"]) {
    const p = latest.lee?.[key];
    assert(p === null || (Number.isFinite(p) && p >= 0 && p <= 1), "invalid probability: " + key);
  }
  const gate = data["lab/sim-gate.json"];
  // A rejected simulator is already hidden by the app. Never release a stale green gate.
  assert(gate.ok === false || (gate.ok === true && gate.landmark === date &&
    gate.published === latest.lee.twS), "stale simulator check");
  return {date, games: games.length, warnings: checks.warnings, simulator: gate.ok};
}

export function verifyPages(dist, source) {
  const html = read(dist, "index.html").toString("utf8");
  assert(html.includes('id="root"'), "app shell missing");
  const paths = [...html.matchAll(/<(?:script|link)\b[^>]*\b(?:src|href)="\.\/([^"?#]+)/gi)].map(m => m[1]);
  for (const ext of ["js", "css"]) {
    assert(paths.some(p => p.startsWith("assets/") && p.endsWith("." + ext)), "missing built " + ext);
  }
  assert.equal(paths.filter(p => p === "databrew-analytics.js").length, 1, "analytics loader count");
  for (const file of paths) read(dist, file);
  const data = {};
  for (const file of ["og.png", "databrew-analytics.js", "databrew-analytics.css", ...[
    "latest", "data-status", "checks", "lee-games", "lee-probability", "lee-profile", "comparable-players",
    "callup-board", "nba-rosters", "model-report", "photos", "lab/why", "lab/sim-context", "lab/sim-gate",
    "lab/audit-summary", "lab/v11-results", "lab/sensitivity-results", "lab/backtest", "downloads/model_params",
  ].map(name => "data/" + name + ".json")]) read(source, file);
  for (const file of readdirSync(source, {recursive: true})) {
    const stat = lstatSync(join(source, file));
    if (stat.isDirectory()) continue;
    const content = read(dist, file);
    assert(content.equals(read(source, file)), "deployed copy differs from source: " + file);
    if (file.endsWith(".json")) data[file.replaceAll("\\", "/").slice(5)] = JSON.parse(content.toString("utf8"));
  }
  return verifyData(data);
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  console.log("Pages verified", verifyPages("dist", "public"));
}
