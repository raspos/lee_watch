export type Latest = {
  updated_at: string; data_date: string; last_game: string | null; phase: string;
  model: { version: string; status: "validated" | "validating"; fitted_at: string; train_seasons: string[] };
  lee: null | {
    twS: number | null; twS_lo: number | null; twS_hi: number | null; anyS: number | null; anyS_lo: number | null; anyS_hi: number | null;
    debutS: number | null; tw7: number | null; tw30: number | null; any7: number | null; any30: number | null;
    rank_tw: number | null; n_tw: number; rank_any: number; n_any: number; prev_twS: number | null; prev_date: string | null;
    days_to_deadline: number;
  };
  next_games: { date: string; home: string; away: string; home_name: string; away_name: string }[];
  consistency_violations: Record<string, number>;
};

export type Contrib = { key: string; ko: string; en: string; logit: number; pp: number | null };
export type Shot = { g: string; x: number; y: number; m: number; t: string; z: string; d: number };
export type Game = {
  n: number; date: string; game_id: string; opp: string; opp_name: string; home: boolean; wl: string; team_pts: number; opp_pts: number;
  game_type: string; min: number; pts: number; reb: number; oreb: number; dreb: number; ast: number; stl: number; blk: number;
  tov: number; pf: number; fgm: number; fga: number; fg3m: number; fg3a: number; ftm: number; fta: number; pm: number; ts: number | null;
  tw_pre: number | null; tw_post: number | null; any_pre: number | null; any_post: number | null; d_tw: number | null;
  headline_ko: string; headline_en: string; contrib: Contrib[] | null; pred_type: string; shots: Shot[]; event?: string | null;
};
export type Hist = { date: string; type: string; version: string; twS: number | null; lo: number | null; hi: number | null; anyS: number | null; rank: number | null; pool: number };
export type ProbFile = { history: Hist[]; events: { date: string; ko: string; en: string; detail?: string }[]; key_dates: { date: string; ko: string; en: string }[]; launch: string };
export type BoardPlayer = {
  id: number; name: string; team: string; age: number | null; pos: string | null; ht: number | null; gp: number; pts36: number | null;
  ts: number | null; fg3: number | null; fg3a36: number | null; drafted: number | null; nba_g: number; tw_eligible: number;
  twS: number | null; twS_lo: number | null; twS_hi: number | null; anyS: number | null; debutS: number | null; tw30: number | null; any30: number | null;
  d_tw: number | null; d_any: number | null;
};
export type Board = { date: string; players: BoardPlayer[]; signed: { id: number; name: string; date: string; type: string; desc: string; last_pub: number | null; status?: string; gl_before?: boolean }[]; n_pool: number; n_tw_pool: number };
export type Comp = {
  id: number; name: string; season: string; team: string; age: number | null; ht: number | null; pos: string | null; gp: number;
  pts36: number | null; fg3: number | null; fg3a36: number | null; ts: number | null; usg: number | null; dist: number;
  twS: number; anyS: number; days_to_contract: number | null; nba_games_after: number; nba_seasons_after: number; settled: boolean;
};
export type Comps = { as_of_days: number; players: Comp[]; pool: number; features: string[] };
export type Team = { team: string; gl_team: string; players: { name: string; id: number | null; signed: string | null; status: string }[]; open: number; slots: number; recent: { date: string; desc: string; event: string }[]; highlight: boolean };
export type Rosters = { date: string; slots_per_team: number; total_slots: number; filled: number; teams: Team[] };
export type CompRow = { key: string; ko: string; en: string; value: number | null; pct_all: number | null; n_all: number; pct_pos: number | null; n_pos: number; min_basis: string; min_value: number; qualified: boolean };
export type Profile = {
  birthdate: string; height: string; weight: string; position: string; college: string; draft: string; team: string;
  status: { ko: string; en: string; source: string };
  seasons: { season: string; team: string; team_name: string; gp: number; min: number; pts: number; reb: number; ast: number; fg: number; fg3: number; fg3a: number; ft: number; ts: number }[];
  competitiveness: CompRow[]; pos_group: string;
  timeline: { era: string; date: string; ko: string; en: string; sources: string[]; photo?: string; stat_season?: string }[];
};
export type RateRow = { group: string; n: number; events: number; rate: number; lo: number; hi: number };
export type Report = {
  dev: { target: string; model: string; brier: number; bss: number; logloss: number; auc: number; prauc: number; cal_int: number; cal_slope: number; p10: number; p20: number; r20: number }[];
  selection: Record<string, string | null>;
  final: null | { run_at: string; test_season: string; targets: Record<string, { selected: string | null; passes: boolean; M0: Record<string, number>; model?: Record<string, number>; calibration?: { b: string; n: number; pred: number; obs: number }[] }> };
  research: Record<string, any>;
  population: null | Record<string, any>;
  coefficients: { feature: string; coef_std: number }[] | null;
  version: string;
};
