"""C7 integrity-repair experiment. Research only; no production model or log writes.

Run after processed data are rebuilt from official sources:
  python -m pipeline.models.c7 build
  python -m pipeline.models.c7 eval
Requires all historical landmarks; does not promote a model. Official service years,
historical profile vintages and contract durations are not verified by this script.
"""
from __future__ import annotations

import json
import re
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.features import snapshots as SN
from pipeline.features.status import build_spells, REGIME, PROC, NEW_CONTRACT_KINDS
from pipeline.models import train as T
from pipeline.models import candidates as CA

ROOT = Path(__file__).resolve().parents[2]
VAL = ROOT / "data" / "validation"
CURRENT = "2026-27"
KEY = ["PLAYER_ID", "season", "landmark"]
# No historically unverified mutable bio, position, empirical deadline/end,
# erroneous vacancies, adjusted shooting priors, or NBA-style TS/USG.
DROP = {"open_slots", "height_in", "weight_lb", "draft_pick", "drafted", "intl",
        "pos_G", "pos_F", "pos_C", "days_to_deadline", "days_to_end",
        "fg3_eb", "ft_eb", "ts", "l5_ts", "trend_ts", "prev_ts", "usg"}
# Preliminary proposed non-inferiority margin, not a result or release approval.
MARGIN = 0.01


def conversion_direction(description):
    text = re.sub(r"[–—]", "-", str(description or "")).casefold()
    if re.search(r"\bto\s+(?:an?\s+)?two[ -]way(?:\s+nba)?\s+contract\b", text):
        return "to_two_way"
    if re.search(r"\bto\s+(?:an?\s+)?(?:standard(?:\s+nba)?|regular(?:\s+nba)?|nba|rest-of-season)\s+contract\b", text):
        return "to_nba"
    return "unknown"


def normalize_movement(m):
    m = m.copy()
    m["conversion_direction"] = None
    mask = m.event.eq("convert")
    m.loc[mask, "conversion_direction"] = m.loc[mask, "TRANSACTION_DESCRIPTION"].fillna("").map(conversion_direction)
    m.loc[m.conversion_direction.eq("to_two_way"), "event"] = "sign_two_way"
    m.loc[m.conversion_direction.eq("to_nba"), "event"] = "sign_standard"
    # Unknown conversion stays unknown, not automatically a standard deal.
    return m


def build():
    VAL.mkdir(parents=True, exist_ok=True)
    gl, nba, original, _, cal, bios = SN.load_inputs()
    m = normalize_movement(original)
    full = CA.cap_spells(build_spells(m, nba), nba)
    A = pd.read_parquet(PROC / "snapshots.parquet")
    hist = A[A.season < CURRENT]
    counts = m.conversion_direction.value_counts().to_dict()
    rows = []
    # Strict date cutoffs: no same-date records with unavailable publication timestamps.
    # Fixed priors are used only to satisfy the old snapshot API; C7 excludes both
    # posterior shooting rates and all interactions that depend on them.
    priors = {"fg3": {"mu": .35, "k": 1}, "ft": {"mu": .75, "k": 1}}
    for season, group in hist.groupby("season"):
        for day in sorted(group.landmark.unique()):
            day = pd.Timestamp(day)
            ml = m[m.date < day].copy()
            nl = nba[nba.GAME_DATE < day].copy()
            gp = gl[gl.GAME_DATE < day].copy()
            sp = CA.cap_spells(build_spells(ml, nl), nl)
            s, _ = SN.compute(gp, nl, ml, sp, cal, bios,
                              landmarks={season: [day]},
                              outcome_inputs=(m, full, nba, gl),
                              quiet=True, priors_override=priors)
            # Service years not observed: the original appearances proxy remains
            # a research filter, never a confirmed eligibility classification.
            s["eligibility_evidence"] = "UNKNOWN"
            s["age"] = s.age.where(s.age_basis.eq("birthdate"))
            rows.append(s)
            print("C7", season, day.date(), len(s), flush=True)
    D = pd.concat(rows, ignore_index=True)
    if D.duplicated(KEY).any():
        raise ValueError("Duplicate C7 landmark rows")
    # Reconstruct outcomes from explicit future contract events, not the
    # potentially stale pre-event status used by the legacy new-signing label.
    signed = m[m.event.isin(NEW_CONTRACT_KINDS) &
               (~m.resign.fillna(False) | m.conversion_direction.notna())]
    event_days = {p: np.sort(g.date.values) for p, g in signed.groupby("PLAYER_ID")}
    tw_days = {p: np.sort(g.date.values) for p, g in signed[signed.event.eq("sign_two_way")].groupby("PLAYER_ID")}
    unknown_days = {p: np.sort(g.date.values) for p, g in m[m.conversion_direction.eq("unknown")].groupby("PLAYER_ID")}
    def first(store, p, day, end):
        arr = store.get(p, np.array([], dtype="datetime64[ns]"))
        hit = arr[(arr >= np.datetime64(day)) & (arr <= np.datetime64(end))]
        return pd.Timestamp(hit[0]) if len(hit) else pd.NaT
    tw, any_ = [], []
    for row in D.itertuples():
        c = cal.loc[row.season]
        end = pd.Timestamp("2020-03-11") if row.season == "2019-20" else c.nba_last
        deadline = min(c.twoway_deadline, end)
        a = first(event_days, row.PLAYER_ID, row.landmark, end)
        t = first(tw_days, row.PLAYER_ID, row.landmark, deadline)
        u = first(unknown_days, row.PLAYER_ID, row.landmark, deadline)
        ua = first(unknown_days, row.PLAYER_ID, row.landmark, end)
        tw.append(1.0 if pd.notna(t) else np.nan if pd.notna(u) else 0.0)
        any_.append(1.0 if pd.notna(a) or pd.notna(t) else np.nan if pd.notna(ua) else 0.0)
    D["twS"] = tw
    D["anyS"] = any_
    D.to_parquet(VAL / "snap_C7.parquet", index=False)
    (VAL / "c7-build.json").write_text(json.dumps(dict(conversions=counts, rows=len(D),
        missing_tw_labels=int(D.twS.isna().sum()), missing_any_labels=int(D.anyS.isna().sum()),
        limitations=["historical contract duration and official service years unverified",
                     "bio birthdate provenance not historically timestamped",
                     "historical target event labels rebuilt, not independently adjudicated",
                     "two-way deadline remains empirical for seasons with unverified rules; outcome only"]),
        indent=2) + "\n", encoding="utf-8")


@contextmanager
def design_subset(drop):
    original_num, original_interactions = T.NUM, T.INTERACTIONS
    if T.K_MIN != 0:
        raise ValueError("C7 protocol requires K_MIN=0")
    T.NUM = [x for x in original_num if x not in drop]
    T.INTERACTIONS = [(a, b) for a, b in original_interactions if a not in drop and b not in drop]
    try:
        yield
    finally:
        T.NUM, T.INTERACTIONS = original_num, original_interactions


def research_cohort(S, target, corrected=False, conservative=False):
    if not corrected:
        return CA.cohort(S, "tw" if target == "twS" else "any").dropna(subset=[target])
    D = S[(S.at_risk == 1) & (S.observed == 1)].dropna(subset=[target]).copy()
    if target == "twS":
        D = D[D.nba_seasons_prior <= (2 if conservative else 3)]
        # Known CBA deadlines only; empirical last-signing dates are outcome
        # endpoints, not prospective predictors or cohort filters.
        deadline = D.season.map({s: pd.Timestamp(v["deadline"]) for s, v in REGIME.items() if v["deadline"]})
        D = D[deadline.isna() | (D.landmark <= deadline)]
    return D.reset_index(drop=True)


def paired_brier(y, base, candidate, players, *, repeats=2000, seed=20261204):
    y, base, candidate = (np.asarray(x, dtype=float) for x in (y, base, candidate))
    if not len(y) or not (len(y) == len(base) == len(candidate) == len(players)):
        raise ValueError("Paired rows required")
    if not np.isfinite(np.column_stack([y, base, candidate])).all():
        raise ValueError("Non-finite paired predictions")
    a, b = (base-y)**2, (candidate-y)**2
    _, inv = np.unique(players, return_inverse=True)
    aa, bb, nn = np.bincount(inv, a), np.bincount(inv, b), np.bincount(inv)
    rng = np.random.default_rng(seed)
    diffs = []
    for _ in range(repeats):
        w = np.bincount(rng.integers(0, len(nn), len(nn)), minlength=len(nn))
        denominator = w @ aa
        if denominator > 0:
            diffs.append(float((w @ bb - denominator) / denominator))
    delta = float(b.mean() - a.mean())
    relative = delta / float(a.mean()) if a.mean() else None
    ci = np.quantile(diffs, [.025, .975]).tolist() if diffs else None
    return dict(rows=len(y), players=len(nn), baseline_brier=float(a.mean()),
                candidate_brier=float(b.mean()), delta=delta, relative_delta=relative,
                relative_ci95=ci, proposed_margin=MARGIN,
                noninferior=bool(ci and ci[1] <= MARGIN),
                margin_sensitivity={str(k): bool(ci and ci[1] <= k) for k in (0, .005, .01, .02)})


def evaluate():
    from sklearn.metrics import roc_auc_score, average_precision_score, log_loss
    A = pd.read_parquet(PROC / "snapshots.parquet").query("season < @CURRENT")
    B = pd.read_parquet(VAL / "snap_C7.parquet")
    out = {"generated_at": datetime.now(timezone.utc).isoformat(), "status": "research_only",
           "protocol": "docs/c7-integrity-protocol.md", "targets": {},
           "note": "2025-26 reused diagnostic; no release authorization; raw season probabilities only."}
    for target in ("twS", "anyS"):
        cohorts = {"C0": research_cohort(A, target), "C6": research_cohort(A, target),
                   "C7": research_cohort(B, target, corrected=True)}
        if target == "twS":
            cohorts["C7_conservative"] = research_cohort(B, target, corrected=True, conservative=True)
        dev_pairs = {k: [] for k in cohorts if k != "C0"}
        report = {"cohort_rows": {k: len(v) for k,v in cohorts.items()}, "seasons": {}}
        for season in CA.DEV + [CA.DIAG]:
            scored = {}
            for name, D in cohorts.items():
                tr, te = D[D.season < season], D[D.season == season].copy()
                drop = set() if name == "C0" else {"open_slots"} if name == "C6" else DROP
                if len(te) == 0 or tr[target].nunique() < 2:
                    continue
                with design_subset(drop):
                    spec = T.m2_fit(tr, tr[target].values.astype(int))
                    te["p"] = T.m2_pred(spec, te)
                scored[name] = te[KEY + [target, "p"]]
            if not {"C0", "C7"}.issubset(scored):
                raise ValueError("Missing baseline or C7 predictions: " + season)
            # Every candidate evaluated on same corrected outcome labels.
            y = scored["C7"][KEY + [target]].rename(columns={target:"y"})
            base = scored["C0"][KEY + ["p"]].rename(columns={"p":"base"})
            season_res = {}
            for name in dev_pairs:
                if name not in scored:
                    continue
                j = y.merge(base, on=KEY, validate="one_to_one").merge(
                    scored[name][KEY + ["p"]], on=KEY, validate="one_to_one")
                if j.empty:
                    continue
                stats = paired_brier(j.y, j.base, j.p, j.PLAYER_ID)
                stats["baseline_auc"] = float(roc_auc_score(j.y, j.base)) if j.y.nunique()==2 else None
                stats["candidate_auc"] = float(roc_auc_score(j.y, j.p)) if j.y.nunique()==2 else None
                stats["candidate_pr_auc"] = float(average_precision_score(j.y, j.p))
                stats["candidate_log_loss"] = float(log_loss(j.y, j.p, labels=[0,1]))
                stats["calibration"] = list(T.cal_params(j.y.values.astype(int), j.p.values))
                season_res[name] = stats
                if season in CA.DEV:
                    dev_pairs[name].append(j)
            report["seasons"][season] = season_res
            print(target, season, season_res, flush=True)
        report["development_pooled"] = {}
        for name, chunks in dev_pairs.items():
            if chunks:
                j = pd.concat(chunks)
                report["development_pooled"][name] = paired_brier(j.y,j.base,j.p,j.PLAYER_ID)
        out["targets"][target] = report
    (ROOT / "docs" / "c7-results.json").write_text(json.dumps(out, indent=2, default=float)+"\n", encoding="utf-8")


if __name__ == "__main__":
    {"build": build, "eval": evaluate}[sys.argv[1]]()
