# DATA LAB — v1.1 data audit and release gates

Status: protocol, not an audit pass. v1.0 production artifacts and public prediction history remain frozen.
Registered 2026-11-29, after the v1.0 2025-26 test. That season is no longer an untouched test for v1.1.

## 1. Source audit

- Compare every published Lee game with official box scores, official season totals and at least one external publisher such as RealGM, when access/terms permit. Record game ID, field, dates, source URLs, both values, adjudication and timestamps. Never silently overwrite discrepancies.
- Initial manual comparison: 6 games x 7 fields, 39/42 matched; three differences in assists/rebounds. Official data retained. See web/public/data/audit-report.json. External publisher is not proof of independent upstream collection.
- Compare historical game-log aggregates against official season totals for every season/type and every player where both endpoints exist; disclose missing, exact-match and per-field rates separately.
- Before reviewing external historical results, fix a seeded stratified sample by season, position/unknown, contract event/no event and eligibility status. Aim at 30 distinct player-seasons per season (or census for sparse strata), then report strata, availability, denominators and discrepancies. This is an audit target, not a completed sample.
- Verify all available new in-season two-way events against dated team announcements and league transactions; sample non-events too. Distinguish event recall from accuracy of the at-risk population and distinguish players, player-seasons, events and repeated player-date rows.
- Reconstruct eligibility using applicable CBA and official service/contract evidence. Unknown status remains unknown; estimate sensitivity to inclusion/exclusion rather than mislabeling missing data.
- Resolve natural expiration, conversion date, overlap, orphan waiver, ten-day contract, assignment and tracker coverage. Compare official roster snapshots by date where available. Unverified historic deadlines must not be replaced by future last signing date in a prospective predictor.

## 2. Point-in-time audit

Run:
`python -m pipeline.validation.point_in_time_audit --per-season 2`

This read-only diagnostic compares full-history and date-truncated contract spells and vacancy features. Increase to all landmarks before release. Differences require adjudication; truncated data are not automatically correct. Extend to every predictive feature, including calendar, profile, priors, training transforms and official service-year eligibility. Inputs must use only information published by the actual cutoff (date-level records without publication times are a limitation). Outcome construction may use later records, but not predictive features or cohort inclusion. Test append-only snapshots and event timestamps. Any material future dependence blocks promotion of the revised model.

## 3. Prediction reproducibility

The production exporter writes why-probability.json, containing actual M2 raw inputs, imputed/clipped design values, scaler means/scales, standardized values, coefficients, intercept, logit terms, raw probability and final monotonic consistency adjustment. The sum of the logit terms plus the intercept must reproduce the raw probability within 1e-10. The intercept reference is not the observed historical base rate. Do not convert logit contributions to additive probability percentage points without a separately defined attribution method. Explain missing data and uncertainty. A stale explanation must never be shown for a new forecast.

Publish the feature dictionary, preprocessing parameters, signed snapshot/model identifiers and a reproducible inference example. Corrected data must create a new version/snapshot, not overwrite live history.

## 4. v1.1 validation

- Freeze candidate specifications and acceptance thresholds before comparing new results. Use rolling season validation for development; 2025-26 can only be a reused diagnostic test for v1.1. Preserve 2026-27 as prospective validation, and do not claim completed-season results until outcomes mature.
- Report contract cohort/eligibility changes, per-season missingness, clustered uncertainty (player or player-season), calibration, Brier/BSS, AUC and early-season subgroup results.
- Evaluate probabilities after the exact publication post-processing, not merely the raw targets. Reconcile 7-day/30-day/season and contract/debut event nesting; check probability interval consistency.
- Review G League special free-throw rules against official TS/USG definitions; test alternative features without modifying v1.0.
- Run perturbation tests: one disputed rebound/assist, plausible contract status and open-slot alternatives, cutoff date and uncertain eligibility. Publish sensitivity of Lee's estimate.
- Retain v1.0 with an explicit provisional/independent-audit-pending label. Do not promote v1.1 solely because it improves previously seen test data. A prospective season and external review are required for the stronger validation claim.

## 5. Simulator gate

A simulator is research-only until it recreates the current published probability from unmodified inputs and recomputes every affected team/player/rolling variable from complete, coherent box scores. Do not infer unknown team possessions or a future contract-market state as fact. Distinguish a conditional hypothetical from an actual prediction. No fake scenarios or invented numbers.

## 6. Release report

Publish sources, dates, raw audit denominators, discrepancy list, corrections, tests run, failures, data gaps, exact model version, pre/post correction results and unresolved limitations. Data Lab must label internal checks and external publisher checks distinctly. Do not describe planned tests as passed.
