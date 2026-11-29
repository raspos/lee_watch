// Exact browser port of the v1.0 feature build (pipeline/features/snapshots.py) for one player,
// and of frozen M2 inference (pipeline/publishing/reproduce.py). Used by the SIMULATOR and checked
// against Python outputs for every published day by web/scripts/check-sim.mjs before deploy.

const DAY = 86400000;
const toDate = (s) => new Date(s + "T00:00:00Z");
const days = (a, b) => Math.round((toDate(a) - toDate(b)) / DAY);
const div = (a, b) => (b === 0 || !Number.isFinite(b) || !Number.isFinite(a) ? NaN : a / b);
const COUNT = ["MIN", "FGM", "FGA", "FG3M", "FG3A", "FTM", "FTA", "OREB", "DREB", "REB", "AST", "STL", "BLK", "TOV", "PF",
  "PTS", "PLUS_MINUS", "TEAM_MIN", "T_FGA", "T_FTA", "T_TOV", "T_OREB", "T_DREB", "OPP_OREB", "OPP_DREB", "T_FGM", "WIN"];

function sum(games, k) { return games.reduce((s, g) => s + g[k], 0); }

/** Features at landmark L (YYYY-MM-DD) from games strictly before L. */
export function features(ctx, games, L) {
  const past = games.filter((g) => g.GAME_DATE < L).sort((a, b) => (a.GAME_DATE < b.GAME_DATE ? -1 : 1));
  if (!past.length) return null;
  const S = {}; COUNT.forEach((k) => (S[k] = sum(past, k)));
  const GP = past.length;
  const PTS2 = past.reduce((s, g) => s + g.PTS * g.PTS, 0);
  const l5g = past.slice(-5); const l5 = {}; ["MIN", "PTS", "FGA", "FTA"].forEach((k) => (l5[k] = sum(l5g, k)));
  const mn = S.MIN === 0 ? NaN : S.MIN;
  const f = { GP, MIN: S.MIN };
  for (const k of ["PTS", "REB", "OREB", "DREB", "AST", "STL", "BLK", "TOV", "PF", "FG3A", "FTA", "PLUS_MINUS"]) f[k.toLowerCase() + "36"] = 36 * S[k] / mn;
  f.mpg = S.MIN / GP;
  f.ts = div(S.PTS, 2 * (S.FGA + 0.44 * S.FTA));
  f.efg = div(S.FGM + 0.5 * S.FG3M, S.FGA);
  f.usg = div((S.FGA + 0.44 * S.FTA + S.TOV) * (S.TEAM_MIN / 5), mn * (S.T_FGA + 0.44 * S.T_FTA + S.T_TOV));
  f.orb_pct = div(S.OREB * (S.TEAM_MIN / 5), mn * (S.T_OREB + S.OPP_DREB));
  f.drb_pct = div(S.DREB * (S.TEAM_MIN / 5), mn * (S.T_DREB + S.OPP_OREB));
  f.ast_pct = div(S.AST, (S.MIN / (S.TEAM_MIN / 5)) * S.T_FGM - S.FGM);
  f.ast_to = div(S.AST, S.TOV);
  f.fg3_rate = div(S.FG3A, S.FGA);
  const p = ctx.priors;
  f.fg3_eb = (S.FG3M + p.fg3.mu * p.fg3.k) / (S.FG3A + p.fg3.k);
  f.ft_eb = (S.FTM + p.ft.mu * p.ft.k) / (S.FTA + p.ft.k);
  f.pts_sd = Math.sqrt(Math.max(PTS2 / GP - (S.PTS / GP) ** 2, 0));
  f.win_pct = S.WIN / GP;
  const l5m = l5.MIN === 0 ? NaN : l5.MIN;
  f.l5_pts36 = 36 * l5.PTS / l5m;
  f.l5_ts = div(l5.PTS, 2 * (l5.FGA + 0.44 * l5.FTA));
  f.l5_mpg = l5.MIN / Math.min(GP, 5);
  f.trend_pts36 = f.l5_pts36 - f.pts36;
  f.trend_ts = f.l5_ts - f.ts;
  f.trend_mpg = f.l5_mpg - f.mpg;
  f.days_since_last_game = days(L, past[past.length - 1].GAME_DATE);
  f.age = ctx.birthdate ? days(L, ctx.birthdate) / 365.25 : NaN;
  f.days_since_start = days(L, ctx.season_start);
  f.days_to_deadline = days(ctx.deadline, L);
  f.days_to_end = days(ctx.contract_end, L);
  Object.assign(f, ctx.static);
  return f;
}

/** Frozen M2 inference: clip -> impute median -> interactions -> standardize -> logistic. */
export function predict(P, row) {
  const x = {};
  for (const k of P.features) {
    let v = row[k];
    v = v === null || v === undefined ? NaN : Number(v);
    if (!Number.isNaN(v)) v = Math.min(Math.max(v, P.clip_low[k]), P.clip_high[k]);
    x[k] = Number.isNaN(v) ? P.median[k] : v;
  }
  for (const c of P.interactions) { const [a, b] = c.split("*"); x[c] = x[a] * x[b]; }
  let z = P.intercept;
  const terms = P.columns.map((c, i) => { const t = P.coef[i] * (x[c] - P.scaler_mean[i]) / P.scaler_scale[i]; z += t; return t; });
  return { p: 1 / (1 + Math.exp(-z)), logit: z, terms };
}

export function addDays(s, n) { return new Date(toDate(s).getTime() + n * DAY).toISOString().slice(0, 10); }
