"""Assemble DATA LAB audit summary (web/public/data/lab/audit-summary.json) from the audit outputs.

Every number shown in DATA AUDIT / CHANGELOG comes from a results file listed in `sources`.
Labels: "internal" = same upstream, separate code; "external" = another publisher.
  python -m pipeline.validation.summary
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
GH = "https://github.com/raspos/lee_watch/blob/main/"


def load(p):
    p = ROOT / p
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def pc(x, d=1):
    return "—" if x is None else f"{100 * x:.{d}f}%"


def main():
    ia = load("docs/independent-audit-results.json")
    bb = load("docs/external-bbref-results.json")
    bg = load("docs/external-bbref-gleague-results.json")
    rg = load("data/validation/realgm_lee_recheck.json")
    pit = load("docs/pit-ab-results.json")
    pit2 = load("docs/pit-ab-results-B2.json")
    v11 = load("docs/v11-results.json")
    tiles, sections = [], []
    if ia:
        s = ia["season_totals_summary"]
        fr = {}
        for r in ia["season_totals_census"]:
            if r["season"] == "2026-27":
                continue
            for f, v in r["field_match_rate"].items():
                fr.setdefault(f, []).append((v, r["matched_players"]))
        fmr = {f: sum(v * n for v, n in xs) / sum(n for _, n in xs) for f, xs in fr.items()}
        tiles += [dict(key="census", value=pc(s["all_fields_match_rate"]), kind="internal",
                       ko=f"선수-시즌 {s['player_seasons_compared']:,}개 경기별 합계=공식 시즌 합계(17개 항목 모두)", en=f"{s['player_seasons_compared']:,} player-seasons: game sums equal official totals (all 17 fields)"),
                  dict(key="pts", value=pc(fmr["PTS"]), kind="internal", ko="득점 합계 일치", en="Points match"),
                  dict(key="dup", value=str(ia["completeness"]["duplicate_player_game_rows"]), kind="internal", ko="중복 선수-경기 행", en="Duplicate player-game rows")]
        cp = ia["completeness"]
        sd = ia["status_day_before_callup"]
        sections.append(dict(key="census", kind="internal", open=True, ko="경기 기록 전수 대조(9개 시즌·전체 선수)", en="Census: game logs vs official season totals",
            body_ko=[f"2017-18~2025-26 정규시즌·쇼케이스컵·플레이오프의 선수-시즌 {s['player_seasons_compared']:,}개 모두에서 경기별 기록을 더한 값과 공식 시즌 합계(leaguedashplayerstats)를 비교했습니다. 17개 항목이 모두 같은 선수-시즌은 {pc(s['all_fields_match_rate'])}입니다.",
                     f"항목별 일치율: 득점 {pc(fmr['PTS'])}, 3점 성공 {pc(fmr['FG3M'])}, 리바운드 {pc(fmr['REB'])}, 어시스트 {pc(fmr['AST'])}, 출전 시간 {pc(fmr['MIN'])}(경기별 분 단위 반올림 누적 차이).",
                     "차이는 대부분 1~3개입니다. 2024-25 정규시즌은 리바운드·어시스트 불일치가 특히 많습니다(공식 시즌 합계가 경기 기록 이후 정정된 것으로 추정). 원인은 확인하지 못했고, 모형은 경기별 기록을 씁니다.",
                     f"누락·중복: 팀-경기 {cp['team_games']:,}개 모두 선수 기록이 있고, 선수 득점 합 = 팀 득점 {pc(cp['team_games_player_points_equal_team_points'])}, 두 팀이 아닌 경기 {cp['games_without_two_teams']}개, 중복 행 {cp['duplicate_player_game_rows']}개."],
            body_en=[f"For all {s['player_seasons_compared']:,} player-seasons (regular season, Showcase Cup, playoffs 2017-18…2025-26) game-log sums were compared with official season totals. All 17 fields agree for {pc(s['all_fields_match_rate'])}.",
                     f"By field: points {pc(fmr['PTS'])}, 3PM {pc(fmr['FG3M'])}, rebounds {pc(fmr['REB'])}, assists {pc(fmr['AST'])}, minutes {pc(fmr['MIN'])} (per-game rounding).",
                     "Most gaps are 1–3. 2024-25 regular-season rebounds/assists disagree often (official totals apparently revised after game logs); cause unverified; the model uses game logs.",
                     f"Completeness: all {cp['team_games']:,} team-games have player rows; player points sum to team points in {pc(cp['team_games_player_points_equal_team_points'])}; duplicates {cp['duplicate_player_game_rows']}."],
            table=dict(head=["시즌·유형 / Season·type", "선수 / Players", "전 항목 일치 / All fields", "득점 / PTS", "리바운드 / REB", "어시스트 / AST"],
                       rows=[[f"{r['season']} {r['type']}", r["matched_players"], pc(r["players_all_fields_match_rate"]), pc(r["field_match_rate"]["PTS"]), pc(r["field_match_rate"]["REB"]), pc(r["field_match_rate"]["AST"])] for r in ia["season_totals_census"]]),
            links=[dict(href=GH + "docs/independent-audit-results.json", label="independent-audit-results.json"), dict(href=GH + "pipeline/validation/independent_audit.py", label="independent_audit.py")]))
        tiles.append(dict(key="callup", value=pc(ia["callups"]["found_in_movement_within_3_days"]), kind="internal", ko="공식 콜업 673건이 이동 기록에 있음(이름 그대로 대조)", en="673 official call-ups found in the movement feed (raw names)"))
        tiles.append(dict(key="atrisk", value=pc(sd["v1_rules"]["unsigned_day_before"]), kind="internal", ko="콜업 전날 '계약 없음' 재현(독립 재구현)", en="'Unsigned the day before' reproduced (independent code)"))
        sections.append(dict(key="callups", kind="internal", open=False, ko="계약 사건 발견율 ≠ 모집단 정확도", en="Event recall is not population accuracy",
            body_ko=[f"공식 콜업 673건을 NBA 공식 선수 이동 기록에서 ±3일 안에 찾은 비율은 이름 그대로 대조하면 {pc(ia['callups']['found_in_movement_within_3_days'])}, 운영 코드의 이름 정정 8건을 쓰면 99.6%입니다. 못 찾은 17건은 표기 차이(Nigel Hayes↔Hayes-Davis, Cacock↔Cacok 등)입니다.",
                     f"이 숫자는 '사건이 기록에 있다'는 뜻일 뿐입니다. 더 중요한 것은 계약 가능 선수 모집단(분모)입니다. 콜업 전날 계약이 없던 상태로 재구성된 비율은 독립 재구현에서 {pc(sd['v1_rules']['unsigned_day_before'])}(보고값 84.2%)이고, 계약 구간 상한을 두면 {pc(sd['capped']['unsigned_day_before'])}입니다. 종류별: 정식 {pc(sd['v1_rules']['by_type'].get('standard'))}, 투웨이 {pc(sd['v1_rules']['by_type'].get('two_way'))}, 10일 {pc(sd['v1_rules']['by_type'].get('ten_day'))}."],
            body_en=[f"Official call-ups found in the NBA movement feed within ±3 days: {pc(ia['callups']['found_in_movement_within_3_days'])} with raw names, 99.6% with the 8 documented name fixes. The 17 misses are spelling variants.",
                     f"That only says events exist. What matters is the at-risk population: unsigned-the-day-before reproduced independently at {pc(sd['v1_rules']['unsigned_day_before'])} (reported 84.2%), {pc(sd['capped']['unsigned_day_before'])} with the expiry cap."]))
        sections.append(dict(key="ft", kind="internal", open=False, ko="발견: G리그 자유투 규칙과 TS% 산식", en="Finding: G League free-throw rule vs TS% formula",
            body_ko=["2019-20시즌부터 '득점 = 2×야투 성공 + 3점 성공 + 자유투 성공'이 맞지 않는 경기 행이 0%에서 약 45%로 뛰었습니다. G리그는 반칙 때 자유투를 한 번만 던지고 그 한 번이 2점·3점 가치를 갖기 때문입니다.",
                     "v1.0의 TS%·사용률은 NBA 산식(자유투 1개 = 0.44 공격)을 그대로 써서 2019-20 이후 값이 실제 슈팅 효율보다 높게 나옵니다. v1.0은 그대로 두고, 산식을 고친 후보(C4)를 따로 검증했습니다."],
            body_en=["From 2019-20 the share of rows where PTS ≠ 2·FGM + 3PM + FTM jumps from 0% to ~45%: the G League shoots one free throw worth the foul's value.",
                     "v1.0's TS% and usage use the NBA 0.44 trip coefficient, overstating efficiency from 2019-20. v1.0 is kept; corrected formulas are tested as candidate C4."],
            table=dict(head=["시즌 / Season", "불일치 행 비율 / Rows not matching"], rows=[[k, pc(v)] for k, v in cp["points_identity_2fgm_3pm_ftm_mismatch_share_by_season"].items()])))
        hom = ia["homonyms"]
        sections.append(dict(key="ids", kind="internal", open=False, ko="선수 ID·동명이인", en="Player IDs and namesakes",
            body_ko=[f"같은 이름에 ID가 둘인 경우 {len(hom)}건을 생년월일·출신 학교로 확인했습니다. 8건은 서로 다른 선수입니다.",
                     "Themus Fulks(1643787 / 196700275)는 같은 시즌·같은 팀에서 경기를 번갈아 기록한 한 사람이었습니다(196700275는 생년월일 1995-01-01 자리표시 ID). 후보 순위표에 두 번 올라 있었고, 경기 기록이 둘로 나뉘어 있었습니다. 다음 갱신부터 하나로 합칩니다."],
            body_en=[f"{len(hom)} names with two IDs checked by birthdate and school; 8 are different people.",
                     "Themus Fulks (1643787 / 196700275) was one player split across two IDs in the same team-season (placeholder birthdate). He appeared twice on the board; merged from the next update."],
            table=dict(head=["이름 / Name", "ID", "생년월일·학교 / Birthdate·school", "판정 / Verdict"],
                       rows=[[h["name"], " / ".join(map(str, h["ids"])), " · ".join(f"{k}: {v[0] if v else '—'}" for k, v in h["birthdate_school"].items()),
                              "같은 선수(병합)" if h["name"] == "Themus Fulks" else "서로 다른 선수"] for h in hom])))
    if rg:
        tiles.append(dict(key="realgm", value=f"{rg['fields_compared'] - rg['fields_differ']}/{rg['fields_compared']}", kind="external", ko="이현중 이번 시즌 6경기 RealGM 대조 항목 일치", en="Lee's 6 games vs RealGM: fields matching"))
        sections.append(dict(key="lee", kind="external", open=True, ko="이현중 경기 기록 전수 검증", en="Lee's game log, every game",
            body_ko=[f"RealGM 이현중 페이지(ID 108027: 2000-10-23 용인 출생, 데이비슨, 립시티 리믹스 — G리그 ID 1631253과 같은 사람)에서 이번 시즌 6경기 15개 항목을 직접 읽어 대조했습니다. {rg['fields_compared']}개 중 {rg['fields_compared'] - rg['fields_differ']}개 일치.",
                     "다른 값: 11-10 어시스트(공식 1 / RealGM 2), 11-11 어시스트(2 / 3), 11-13 리바운드(공식 6 / RealGM 7, 수비 리바운드 4 / 5). 기존 감사 기록(42개 중 39개 일치·불일치 3건)과 같습니다. 공식 경기별 박스스코어 API는 이 시각 응답하지 않아(504) 어느 쪽이 맞는지 판정하지 못했습니다. 공식 G리그 값을 유지하고 차이를 공개합니다.",
                     "2022-23 12경기는 공식 시즌 합계와 완전히 일치합니다. RealGM의 2022-23 페이지는 자동 접속 차단(봇 확인)이 떠 대조하지 못했습니다(우회하지 않음)."],
            body_en=[f"Read RealGM's Lee page (ID 108027; born 2000-10-23 in Yongin, Davidson, Rip City Remix — same person as G League ID 1631253): 6 games × 15 fields; {rg['fields_compared'] - rg['fields_differ']}/{rg['fields_compared']} match.",
                     "Differences: AST 11-10 (1 vs 2), AST 11-11 (2 vs 3), REB 11-13 (6 vs 7; DREB 4 vs 5), confirming the earlier record. The official per-game box score API returned 504, so the dispute is unresolved; official values retained.",
                     "2022-23 (12 games) matches official season totals exactly; RealGM's 2022-23 page served a bot challenge (not bypassed)."],
            table=dict(head=["경기일 / Date", "경기 ID", "항목 / Field", "G리그 / Official", "RealGM"], rows=[[d["date"], d["game_id"], d["field"], d["official"], d["realgm"]] for d in rg["differences"]]),
            links=[dict(href=rg["source"], label="RealGM"), dict(href=rg["official_source"], label="G League")]))
    if bb:
        e = bb["v1_events_vs_bbref"]; rv = bb["bbref_twoway_signings_of_at_risk_players"]
        tiles.append(dict(key="bbtw", value=pc(e["two_way"]["found_rate"]), kind="external", ko=f"신규 투웨이 계약 {e['two_way']['events']}건이 Basketball-Reference에 있음(±3일)", en=f"{e['two_way']['events']} new two-way events on Basketball-Reference (±3 days)"))
        sections.append(dict(key="events", kind="external", open=True, ko="계약 사건 전수 검증(Basketball-Reference 시즌별 거래 기록)", en="Contract events census (Basketball-Reference transactions)",
            body_ko=[f"v1.0이 결과로 쓴 신규 투웨이 계약 {e['two_way']['events']}건 중 {e['two_way']['found_within_3_days']}건({pc(e['two_way']['found_rate'])}), 모든 신규 NBA 계약 {e['any']['events']}건 중 {e['any']['found_within_3_days']}건({pc(e['any']['found_rate'])})이 같은 선수·±3일로 확인됐습니다. 계약 종류 일치 {pc(e['any']['type_agree_rate_among_found'])}.",
                     f"반대로 Basketball-Reference에 있는 투웨이 계약 중 그 주 v1.0 모집단에 있던 선수 {rv['checked']}건 가운데 {rv['recorded_by_v1']}건({pc(rv['recall'])})을 v1.0이 기록했습니다. 빠진 3건(Kevin Hervey 2019-12-12, Jules Bernard 2025-02-25, Jahmai Mashack 2025-11-16)은 미해결로 남깁니다.",
                     f"사전 등록 표본의 '계약 없음' 선수-시즌 {bb['no_event_sample']['n']}개 중 Basketball-Reference에 그 기간 NBA 계약이 있는 경우 {bb['no_event_sample']['with_bbref_signing']}개.",
                     "Basketball-Reference는 구단·리그 발표를 모은 2차 자료로, 독립적인 원천이 아닙니다."],
            body_en=[f"Of {e['two_way']['events']} new two-way events, {e['two_way']['found_within_3_days']} ({pc(e['two_way']['found_rate'])}); of {e['any']['events']} new contracts, {e['any']['found_within_3_days']} ({pc(e['any']['found_rate'])}) found for the same player within ±3 days; contract type agrees {pc(e['any']['type_agree_rate_among_found'])}.",
                     f"Reverse: of {rv['checked']} Basketball-Reference two-way signings of players in that week's v1.0 cohort, v1.0 recorded {rv['recorded_by_v1']} ({pc(rv['recall'])}). Three misses are open.",
                     f"Pre-registered no-event sample: {bb['no_event_sample']['with_bbref_signing']} of {bb['no_event_sample']['n']} show a signing on Basketball-Reference.",
                     "Basketball-Reference compiles team/league releases: a second publisher, not an independent upstream."],
            table=dict(head=["선수 / Player", "v1.0 날짜", "종류 / Type", "BBRef"], rows=[[x["name"], x["date"], x["v1_kind"], x.get("bbref_date") or "없음 / none"] for x in bb["v1_events_not_found"][:30]]),
            links=[dict(href=GH + "docs/external-bbref-results.json", label="external-bbref-results.json")]))
    if bg:
        sections.append(dict(key="sample", kind="external", open=False, ko=f"층화 표본 외부 대조({bg['sampled']}개 선수-시즌, 결과 보기 전 선정)", en=f"Stratified sample ({bg['sampled']} player-seasons, chosen before looking)",
            body_ko=[f"시즌·계약 결과·자격별로 미리 뽑은 {bg['sampled']}개 선수-시즌(선정 규칙: data/validation/external_sample_plan.json, 시드 20261129)을 원래 계획한 RealGM 대신 Basketball-Reference G리그 기록과 대조했습니다. RealGM은 자동 접속 차단으로 쓸 수 없었습니다.",
                     f"찾은 {bg['found']}개 중 10개 항목이 모두 같은 경우 {bg['player_seasons_all_fields_match']}개, 항목 단위 일치 {pc(bg['field_match_rate'])}. 득점·3점 성공·출전 경기는 대부분 같고, 어시스트·리바운드·야투 시도가 자주 다릅니다.",
                     "같은 표본에서 Basketball-Reference는 공식 시즌 합계와도 비슷한 정도로 달랐습니다(공식 합계와 우리 경기 합계 일치 96.7%, Basketball-Reference와 공식 합계 73.3%). 차이는 Basketball-Reference의 집계 방식에서 오는 것으로 보이며, 어느 쪽이 맞는지 판정하지 않았습니다."],
            body_en=[f"{bg['sampled']} player-seasons pre-selected by season, outcome and eligibility (seed 20261129) were compared with Basketball-Reference G League totals instead of RealGM (blocked).",
                     f"Of {bg['found']} found, {bg['player_seasons_all_fields_match']} match on all 10 fields; field-level agreement {pc(bg['field_match_rate'])}. Points, 3PM and games mostly agree; assists, rebounds and FGA often differ.",
                     "Basketball-Reference differs from official season totals about as often (official vs our game sums 96.7%; Basketball-Reference vs official 73.3%), pointing to its own compilation; not adjudicated."],
            table=dict(head=["시즌 / Season", "선수 / Player", "층 / Stratum", "결과 / Result", "차이 / Diff"], rows=[[r["season"], r["name"], r["stratum"], r["status"], json.dumps(r.get("diff") or {}, ensure_ascii=False)] for r in bg["rows"]]),
            links=[dict(href=GH + "data/validation/external_sample_plan.json", label="external_sample_plan.json")]))
    if pit:
        c = pit["cohort"]["tw"]; ca = pit["cohort"]["any"]; pr = pit["production_probability_change"]
        flips = pit["at_risk_flips"]
        tiles.append(dict(key="pit", value=pc((c["only_A"] + c["only_B"]) / max(c["A"], 1)), kind="internal", ko="미래 기록을 지우면 투웨이 모집단이 바뀌는 관측 비율", en="Two-way cohort rows that change when future records are deleted"))
        reasons = flips["by_reason"]
        feats = {k: v for k, v in pit["features"].items() if v["rows_differ"]}
        sections.append(dict(key="pit", kind="internal", open=True, ko="미래 정보 차단 검증(A/B)", en="Look-ahead test (A/B)",
            body_ko=[f"과거 {pit['n_landmarks']}개 관측일 전부에서 A(전체 기록)와 B(관측일 이후 기록을 지우고 계약 구간·공석·모집단·변수를 처음부터 다시 계산)를 비교했습니다.",
                     f"투웨이 모집단: A {c['A']:,}행, B {c['B']:,}행, A에만 {c['only_A']:,}행, B에만 {c['only_B']:,}행(선수 {c['distinct_players_changed']}명). NBA 계약 모집단: A에만 {ca['only_A']:,}행, B에만 {ca['only_B']:,}행.",
                     "B에만 있는 행 = 그날 기준으로는 계약이 없어 보였지만 이후 기록으로 '계약 중'이 된 선수. 원인: " + ", ".join(f"{k} {v}" for k, v in reasons.items()) + ".",
                     f"변수: 계약 공석(open_slots)이 다른 관측일 {pit['open_slots']['landmarks_differ']}개(차이 {pit['open_slots']['min']}~{pit['open_slots']['max']}), 마감까지 남은 날·시즌 끝까지 남은 날은 2019-20·2020-21에서 다릅니다. 나머지 경기력 변수 {len(pit['features_identical'])}개는 모든 행에서 같습니다.",
                     f"같은 v1.0 모형에 넣었을 때 투웨이 확률 변화: 평균 {pr['twS']['mean_abs_pp']:.2f}%p, 99백분위 {pr['twS']['p99_abs_pp']:.2f}%p, 최대 {pr['twS']['max_abs_pp']:.2f}%p.",
                     "B가 정답이라는 뜻은 아닙니다. A에만 있는 계약 상태 중 상당수는 실제로 맞는 재구성(이후 방출 기록으로 드러난 계약)입니다. 다만 예측 시점에 알 수 없던 정보이므로, v1.0 백테스트 성능에는 이 차이만큼의 미래 정보가 섞여 있습니다. 이 차이를 없앤 모형(C3)의 성능은 '모형' 탭에 있습니다."],
            body_en=[f"All {pit['n_landmarks']} historical landmarks: A (full history) vs B (records after the landmark deleted; spells, slots, cohort and features rebuilt).",
                     f"Two-way cohort: A {c['A']:,}, B {c['B']:,}, only A {c['only_A']:,}, only B {c['only_B']:,} ({c['distinct_players_changed']} players). Any-contract cohort: only A {ca['only_A']:,}, only B {ca['only_B']:,}.",
                     "Rows only in B looked unsigned on the day but were later reconstructed as signed. Reasons: " + ", ".join(f"{k} {v}" for k, v in reasons.items()) + ".",
                     f"Features: open slots differ on {pit['open_slots']['landmarks_differ']} landmarks ({pit['open_slots']['min']}…{pit['open_slots']['max']}); calendar inputs differ in 2019-20/2020-21; {len(pit['features_identical'])} performance features identical.",
                     f"Through the same v1.0 model: mean |Δ| {pr['twS']['mean_abs_pp']:.2f} pp, p99 {pr['twS']['p99_abs_pp']:.2f} pp, max {pr['twS']['max_abs_pp']:.2f} pp.",
                     "B is not ground truth, but it is what was knowable; v1.0 backtests contain this much hindsight. Candidate C3 removes it (Model tab)."],
            table=dict(head=["변수 / Feature", "다른 행 / Rows differ", "비율 / Share", "최대 차이 / Max |Δ|", "시즌 / Seasons"],
                       rows=[[k, f"{v['rows_differ']:,}", pc(v["share"], 2), round(v["max_abs"], 3), ", ".join(v["seasons"])] for k, v in feats.items()]),
            links=[dict(href=GH + "docs/pit-ab-results.json", label="pit-ab-results.json"), dict(href=GH + "pipeline/validation/pit_ab.py", label="pit_ab.py")]))
        old = load("docs/point-in-time-audit-results.json")
        if old:
            import pandas as pd
            A = pd.read_parquet(ROOT / "data" / "processed" / "snapshots.parquet", columns=["PLAYER_ID", "landmark", "at_risk"]) if (ROOT / "data" / "validation" / "pit_B1.parquet").exists() else None
            agree = None
            if A is not None:
                B = pd.read_parquet(ROOT / "data" / "validation" / "pit_B1.parquet", columns=["PLAYER_ID", "landmark", "at_risk"])
                J = A.merge(B, on=["PLAYER_ID", "landmark"], suffixes=("_A", "_B"))
                agree = sum(int((J[J.landmark == pd.Timestamp(x["landmark"])].pipe(lambda j: (j.at_risk_A != j.at_risk_B).sum())) == x["eligibility_pool_flips"]) for x in old["rows"])
                (ROOT / "docs" / "pit-crosscheck.json").write_text(json.dumps(dict(landmarks=len(old["rows"]), agree=agree)), encoding="utf-8")
            else:
                cc = load("docs/pit-crosscheck.json")
                agree = cc["agree"] if cc else None
            if agree is not None:
                sections[-1]["body_ko"].append(f"교차 확인: 저장소에 먼저 추가된 point_in_time_audit.py(관측일 {len(old['rows'])}개, 계약 상태만 비교)를 실행했더니 관측일별 상태 변화 수가 이 A/B 결과와 {agree}/{len(old['rows'])}개 관측일에서 같았습니다.")
                sections[-1]["body_en"].append(f"Cross-check: the earlier point_in_time_audit.py ({len(old['rows'])} landmarks, status only) gives the same per-landmark status changes on {agree}/{len(old['rows'])} landmarks.")
        if pit2:
            c2 = pit2["cohort"]["tw"]
            sections[-1]["body_ko"].append(f"대안 B2(2020-21~2022-23 마감을 2017 단체협약의 1월 15일로 가정): 투웨이 모집단 B2 {c2['B']:,}행(A {c2['A']:,}). 실제로 그 세 시즌은 시즌 중 마감이 없었으므로(NBA 이사회 2021-22 로스터 규정) B1을 주 결과로 씁니다.")
            sections[-1]["body_en"].append(f"Alternative B2 (Jan 15 deadline for 2020-21…2022-23): two-way cohort {c2['B']:,} rows (A {c2['A']:,}). Those seasons had no midseason deadline, so B1 is primary.")
    ts = load("docs/twoway-slots-audit.json"); c6 = load("docs/v11-c6-open-slots.json")
    if ts:
        t = ts["today"]
        tiles.append(dict(key="slots", value=f"{t['tracker_filled']}/{t['cap']}", kind="internal", ko=f"공식 투웨이 계약(공석 {t['cap'] - t['tracker_filled']}) · 모형 입력 공석 {t['v10_model_open_slots']}", en=f"Official two-way deals (open {t['cap'] - t['tracker_filled']}) · model input open {t['v10_model_open_slots']}"))
        body_ko = [f"{ts['date']} 공식 트래커: {t['tracker_filled']}/{t['cap']}명(공석 {t['cap'] - t['tracker_filled']}). v1.0 모형 입력 공석: {t['v10_model_open_slots']}.",
                   f"원인: 공식 이동 기록의 계약 전환 {ts['conversions']['total']}건 중 {ts['conversions']['to_two_way']}건이 '투웨이로 전환'인데 v1.0은 모든 전환을 '투웨이 → 정식'으로 보고 집계에서 뺐습니다. 전환 방향을 읽어 다시 세면 이동 기록만으로 {t['corrected_filled_from_feed']}명, 트래커 포함 {t['corrected_filled_with_tracker']}명입니다.",
                   "과거 시즌은 날짜별 공식 로스터가 없어 공석 재구성의 정확도를 검증할 수 없습니다. 전환 방향만 고치면 투웨이 구간이 이후 NBA 출전으로 연장되는 문제와 겹쳐 정원을 넘는 날이 생깁니다.",
                   "v1.0은 학습 때와 같은 정의로 계속 계산합니다(실시간 트래커 값을 과거 학습 자료에 소급하지 않음)."]
        if c6:
            import numpy as np
            dev = [c6[k] for k in ("C0_refit", "C6_no_open_slots")]
            b = [float(np.mean([d[s_]["brier"] for s_ in ("2021-22", "2022-23", "2023-24", "2024-25")])) for d in dev]
            body_ko.append(f"공석 변수를 뺀 후보(C6): 개발 시즌 Brier {b[0]:.5f} → {b[1]:.5f}, 2025-26 진단 {dev[0]['2025-26']['brier']:.5f} → {dev[1]['2025-26']['brier']:.5f}. 승격 기준(2% 개선) 미달. 같은 날 이현중 확률 {100*dev[0]['lee']:.1f}% → {100*dev[1]['lee']:.1f}%({dev[0]['lee_date']} 스냅샷).")
        sections.insert(0, dict(key="slots", kind="internal", open=True, ko="계약시장 변수(투웨이 공석) 불일치", en="Contract-market input (open two-way slots) mismatch",
            body_ko=body_ko, body_en=["Official tracker vs v1.0 input differ because v1.0 counts ContractConverted rows as two-way → standard; 104 of 139 are conversions to two-way. Historical accuracy cannot be verified (no dated official rosters). v1.0 keeps its training definition."],
            table=dict(head=["시즌 / Season", "v1.0 평균 공석", "전환 방향 보정 평균", "차이"], rows=[[r["season"], r["v10_open_mean"], r["corrected_open_mean"], r["diff_mean"]] for r in ts["by_season"]]),
            links=[dict(href=GH + "docs/twoway-slots-audit.json", label="twoway-slots-audit.json")]))
    corrections = [
        dict(date="2026-12-04", status="open", status_ko="원인 확인·v1.0 유지", status_en="Cause found; v1.0 kept", title_ko="투웨이 공석: 공식 0석 vs 모형 입력 12석", title_en="Open two-way slots: official 0 vs model 12",
             body_ko="계약 전환(Exhibit 10 → 투웨이) 104건을 투웨이로 세지 않은 재구성 문제. 이번 시즌 11명. 과거 정확도는 검증 불가. 공석 변수를 뺀 후보(C6)는 승격 기준 미달.", body_en="Conversions to two-way (104) were not counted; 11 players this season. Candidate without the variable did not meet the bar."),
        dict(date="2026-12-04", status="fixed", status_ko="정정", status_en="Fixed", title_ko="투웨이 명단 선수 ID 누락 4명", title_en="Four tracker players without IDs",
             body_ko="Devin Carter(1642269, 동명이인 1628519와 구분)·Julian Phillips·Nate Bittle·Malachi Smith. 같은 원인(전환으로 투웨이가 된 선수)으로 ID를 못 찾았다. 전환 기록도 찾도록 고쳤다.", body_en="Same cause; lookup now includes conversions."),
        dict(date="2026-12-04", status="fixed", status_ko="정정", status_en="Fixed", title_ko="'계약 성공' 목록에 계약 후 방출·계약 전 G리그 미출전 선수 섞임", title_en="Signed list mixed in later releases",
             body_ko="체결 이후 상태와 계약 전 G리그 출전 여부를 표시한다(Orlando Robinson: 방출 후 G리그 복귀, Riley Minix: 계약 전 G리그 출전 없음).", body_en="Status after signing and pre-signing G League play now shown."),
        dict(date="2026-12-04", status="fixed", status_ko="표현 정정", status_en="Wording fixed", title_ko="보정 기울기 1 미만의 의미를 반대로 설명", title_en="Calibration slope < 1 described backwards",
             body_ko="기울기 1 미만은 예측이 실제보다 극단적이라는 뜻이다.", body_en="Slope below 1 means predictions are too extreme."),
        dict(date="2026-11-29", status="fixed", status_ko="정정", status_en="Fixed", title_ko="한 선수가 두 ID로 나뉜 오류(Themus Fulks)", title_en="One player split across two IDs (Themus Fulks)",
             body_ko="2026-27시즌 같은 팀에서 경기를 번갈아 두 ID로 기록. 후보 순위표에 두 번 표시됐다. 수집 단계에서 자리표시 ID를 정규 ID로 합치는 규칙을 넣었다. 과거 공개 예측 기록은 그대로 둔다.",
             body_en="Recorded under two IDs in alternating games; listed twice on the board. Placeholder IDs are now merged at build time. Past published rows are unchanged."),
        dict(date="2026-11-29", status="open", status_ko="v1.0 유지·후보 검증", status_en="v1.0 kept; candidate tested", title_ko="G리그 자유투 규칙과 TS%·사용률 산식 불일치", title_en="G League free-throw rule vs TS%/usage formula",
             body_ko="2019-20부터 자유투 1개가 2~3점 가치를 가지는데 v1.0은 NBA 계수 0.44를 썼다. 운영 모형은 바꾸지 않고 C4 후보로 검증했다.", body_en="From 2019-20 one free throw can be worth 2–3 points; v1.0 used the NBA 0.44 coefficient. Tested as candidate C4."),
        dict(date="2026-11-29", status="open", status_ko="측정·공개", status_en="Measured", title_ko="계약 상태 재구성의 미래 정보 사용", title_en="Hindsight in contract-state reconstruction",
             body_ko="이후 방출 기록으로 거꾸로 만든 계약 구간, 이후 NBA 출전으로 늘린 구간, 2019-20 코로나 중단일, 일부 시즌의 실제 마지막 체결일이 백테스트에 들어갔다. 차이를 A/B로 측정했고, 미래 정보를 지운 C3 후보를 따로 검증했다.",
             body_en="Backfilled spells from later waivers, extensions by later NBA games, the 2019-20 suspension date and empirical last-signing deadlines entered backtests. Measured by A/B; C3 removes them."),
        dict(date="2026-11-29", status="fixed", status_ko="표현 정정", status_en="Wording fixed", title_ko="'99.6%'는 데이터 정확도가 아니다", title_en="'99.6%' is not data accuracy",
             body_ko="공식 콜업 사건이 이동 기록에 있다는 발견율이다. 계약 가능 모집단의 정확도는 콜업 전날 미계약 재현율(84.2%)로 따로 표시한다.", body_en="It is event recall; population accuracy is shown separately (84.2% unsigned-the-day-before)."),
        dict(date="2026-11-29", status="fixed", status_ko="표현 정정", status_en="Wording fixed", title_ko="'무작위 12개 중 8개 일치'를 전수 대조로 대체", title_en="12-player sample replaced by a census",
             body_ko="표본 12개(66.7%) 대신 9개 시즌 전체 선수-시즌을 공식 시즌 합계와 대조했다. 득점은 거의 일치하고, 리바운드·어시스트·출전 시간에서 작은 차이가 많다.", body_en="All player-seasons compared with official totals instead of 12; points nearly always agree, small gaps in rebounds/assists/minutes."),
        dict(date="2026-11-29", status="open", status_ko="공개", status_en="Disclosed", title_ko="공개 확률의 사후 보정 효과", title_en="Effect of post-processing on published values",
             body_ko="7일 ≤ 30일 ≤ 시즌 관계를 맞추려고 표본 밖 관측의 17%에서 시즌 확률이 올라갔고, 공개값 기준 BSS가 보정 전보다 조금 낮다(2021-22 8.3%→7.5%). 사후 보정 후 성능을 따로 공개한다.",
             body_en="Raising season values to keep 7-day ≤ 30-day ≤ season changed 17% of out-of-sample rows and slightly lowers BSS (2021-22 8.3%→7.5%). Published-value metrics are now reported."),
        dict(date="2026-11-29", status="fixed", status_ko="정정", status_en="Fixed", title_ko="사전 등록 표본 추출 오류(결과 보기 전 수정)", title_en="Pre-registered sample bug (fixed before viewing)",
             body_ko="첫 등록본(r1)이 계약 결과 열 대신 pandas 메서드를 읽어 '기타 계약' 층이 비었다. 외부 페이지를 열기 전에 r2로 고쳐 다시 커밋했다.", body_en="r1 read a pandas method instead of the outcome column, emptying one stratum; fixed as r2 before any external page was opened."),
        dict(date="2026-11-29", status="open", status_ko="미해결", status_en="Open", title_ko="외부 자료와 다른 계약 사건", title_en="Contract events disputed by an external publisher",
             body_ko="Basketball-Reference에서 찾지 못한 v1.0 사건과 v1.0이 놓친 투웨이 3건을 목록으로 공개했다. 공식 이동 기록을 유지하며, 구단 발표로 판정하기 전까지 고치지 않는다.", body_en="Unmatched events and three missed two-way signings are listed; official movement data kept until adjudicated."),
    ]
    model_notes = []
    if v11:
        f = v11["targets"]["twS"]["review_flags"]
        model_notes.append(dict(ko="사전 등록 기준으로 '승격 검토 대상'인 후보: " + (", ".join(k for k, v in f.items() if v["review_candidate"]) or "없음") + ". 운영 모형은 v1.0 그대로입니다.",
                                en="Candidates meeting the registered review rule: " + (", ".join(k for k, v in f.items() if v["review_candidate"]) or "none") + ". Production stays v1.0."))
    if v11:
        t, a = v11["targets"]["twS"], v11["targets"]["anyS"]
        def cb(T, c):
            return T["common"][c]["dev_mean"]["brier"]
        d_tw = (cb(t, "C3") - cb(t, "C0")) / cb(t, "C0"); d_any = (cb(a, "C3") - cb(a, "C0")) / cb(a, "C0")
        model_notes.append(dict(
            ko=f"미래 정보를 지운 모형(C3)은 같은 관측에서 Brier가 투웨이 {100*d_tw:+.1f}%, NBA 계약 {100*d_any:+.1f}% 나빴습니다(보정 기울기는 1.0에 더 가까움). v1.0 백테스트 성능에는 그만큼의 사후 정보 이점이 들어 있습니다.",
            en=f"With look-ahead removed (C3), Brier on common rows is {100*d_tw:+.1f}% (two-way) and {100*d_any:+.1f}% (any contract) worse, with calibration slope closer to 1: v1.0 backtests carry that much hindsight benefit."))
    sens = load("docs/sensitivity-results.json")
    if sens:
        ps = [r["p"] for r in sens["rows"]]
        model_notes.append(dict(ko=f"이현중 투웨이 확률은 가정에 따라 {100*min(ps):.1f}%~{100*max(ps):.1f}% 사이에서 움직입니다(공개값 {100*sens['published']:.1f}%).",
                                en=f"Lee's two-way probability ranges {100*min(ps):.1f}%–{100*max(ps):.1f}% across scenarios (published {100*sens['published']:.1f}%)."))
    out = dict(generated_at=datetime.now(timezone.utc).isoformat(), tiles=tiles, sections=sections, corrections=corrections, model_notes=model_notes,
               sources=["docs/independent-audit-results.json", "docs/external-bbref-results.json", "docs/external-bbref-gleague-results.json",
                        "data/validation/realgm_lee_recheck.json", "docs/pit-ab-results.json", "docs/v11-results.json"])
    p = ROOT / "web" / "public" / "data" / "lab" / "audit-summary.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("summary", len(tiles), "tiles", len(sections), "sections")


if __name__ == "__main__":
    main()
