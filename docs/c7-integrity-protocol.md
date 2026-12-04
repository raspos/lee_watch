# C7 integrity-repair research protocol — 2026-12-04

Status: **PROPOSED / NOT EXECUTED / NOT APPROVED FOR PRODUCTION**.
The thresholds below are proposed after observing C0–C6, before any C7 results.
2025-26 is a reused diagnostic, not an independent test. Do not change historical live forecasts.

## Candidate
- C0: legacy M2 refit; C6: remove open slots and every interaction using it.
- C7: strict date-prefix reconstruction with conversion direction separated and unknown conversions retained as unknown. Use explicit transaction issuance for outcomes (with unknown labels excluded); evaluate C0, C6, C7 against the same corrected target labels on matched player-season-landmarks.
- Drop open slots, historical mutable height/weight/position/draft/nationality fields, empirical calendar-end features, legacy FT-sensitive TS/USG and shooting priors. Use birthdate-derived age only. Omitting these variables is deliberate until dated evidence exists.
- Unknown official service years remain UNKNOWN. Appearances-season eligibility is only a proxy; also run a conservative boundary-exclusion sensitivity.
- Contract duration, orphan-waiver inference, and complete historical event adjudication remain limitations; corrected labels need external review.
- Development seasons 2021-22 through 2024-25; 2025-26 diagnostic only. Keep 2026-27 prospective.

## Proposed repair gate
The existing 2% improvement gate remains unchanged for ordinary performance upgrades.
For integrity fixes, propose a maximum **1% relative Brier degradation** (half the existing upgrade threshold; conservative operational tolerance, not a scientifically derived margin). Report 0%, 0.5%, 1%, and 2% sensitivity.
Use paired player-cluster bootstrap (2,000 resamples, fixed seed 20261204) of candidate vs baseline squared errors on identical observed rows. Upper 95% relative-difference bound must be <= the predeclared margin. Report cohort changes and label disagreement separately; passing on an intersection alone does not validate excluded players.

## Release blockers
- independently adjudicated contract status, conversion outcomes, and eligibility
- point-in-time tests including source availability and roster durations
- all prediction horizons and exact publication postprocessing
- calibration, subgroup and uncertainty checks
- prospective or otherwise independent validation and approval

The script `pipeline/models/c7.py` implements a research-only first-stage season-target experiment; it does not claim the full release gates are satisfied.
No production artifact or prediction log is modified.

## Operations
New schedule and inference checks require a fresh full pipeline run. A missing team game is a blocking error; missing Lee participation is a review warning, because DNP is possible. An actual verified correction must be adjudicated before overriding a previously published game-count guard.
Legacy v1.0 vacancy mismatch is deliberately retained as a documented warning while v1.0 is shown as provisional. Changing the input alone would break the frozen model's definition. New models must not use the unverified vacancy input.
Official tracker snapshots are archived with actual UTC fetch timestamps and a content-derived identifier after the publication gate. They are not backfilled from inferred histories.
