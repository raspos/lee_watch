// Release gate for the SIMULATOR (docs/audit-v1.1-protocol.md §5, docs/datalab-protocol.md).
// Recomputes every published day of the current season from Lee's game rows in the browser code
// and compares features and probabilities with the Python pipeline. Writes lab/sim-gate.json;
// the page shows the simulator only when ok === true.
import { readFileSync, writeFileSync } from "node:fs";
import { features, predict } from "../src/lib/model.js";

const base = new URL("../public/data/", import.meta.url);
const ctx = JSON.parse(readFileSync(new URL("lab/sim-context.json", base), "utf8"));
const latest = JSON.parse(readFileSync(new URL("latest.json", base), "utf8"));
let maxFeat = 0, maxP = 0, worst = null; const fails = [];
for (const c of ctx.checks) {
  // open_slots is the league-wide market state on that day (not derived from Lee's games): taken as an input
  const f = features({ ...ctx, static: { ...ctx.static, open_slots: c.features.open_slots } }, ctx.games, c.landmark);
  for (const [k, v] of Object.entries(c.features)) {
    const a = f?.[k]; const both = (v === null || Number.isNaN(v)) && (a === null || a === undefined || Number.isNaN(a));
    if (both) continue;
    const d = Math.abs(a - v) / Math.max(1, Math.abs(v));
    if (!(d <= 1e-9)) fails.push({ landmark: c.landmark, feature: k, js: a, py: v });
    if (d > maxFeat) { maxFeat = d; worst = k; }
  }
  const p = predict(ctx.params.twS, f).p;
  maxP = Math.max(maxP, Math.abs(p - c.twS));
}
const last = ctx.checks[ctx.checks.length - 1];
const fl = features(ctx, ctx.games, last.landmark);
const pS = predict(ctx.params.twS, fl).p, p30 = predict(ctx.params.tw30, fl).p;
const pub = latest.lee?.twS, tw7 = latest.lee?.tw7 ?? 0;
const chain = Math.max(pS, p30, tw7);
const okPublished = pub != null && Math.abs(chain - pub) < 5e-5 && last.landmark === latest.data_date;
const gate = {
  generated_at: new Date().toISOString(), days_checked: ctx.checks.length, max_feature_rel_diff: maxFeat, worst_feature: worst,
  max_probability_abs_diff: maxP, feature_failures: fails.slice(0, 20), published: pub, recomputed: chain, landmark: last.landmark,
  ok: fails.length === 0 && maxP < 1e-9 && okPublished,
};
writeFileSync(new URL("lab/sim-gate.json", base), JSON.stringify(gate));
console.log(JSON.stringify(gate));
