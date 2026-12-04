# 데이터 사전

## 원자료 (data/raw, git 제외 — 수집 시 캐시)

| 경로 | 출처 | 내용 |
|---|---|---|
| `gamelog_gl/P_{season}_{type}.json` | stats.gleague.nba.com `leaguegamelog` LeagueID=20 | G리그 선수별 경기 기록. type = RegularSeason / Showcase(팁오프·쇼케이스컵) / Playoffs |
| `gamelog_gl/T_*.json` | 같은 API, PlayerOrTeam=T | 팀별 경기 기록(USG%·리바운드 점유율·포제션 계산용) |
| `gamelog_nba/P_*.json` | 같은 호스트, LeagueID=00 | NBA 선수별 경기 기록 2005-06~(데뷔·NBA 경력 계산) |
| `movement/NBA_Player_Movement.json` | stats.nba.com/js/data/playermovement | NBA 공식 선수 이동 기록 2015-07~ (계약·방출·트레이드·전환) |
| `pages/nba-call-ups-*.html` | gleague.nba.com | 시즌별 공식 콜업 목록(선수·G리그 팀·NBA 팀·날짜·유형) |
| `pages/twowayplayers.html` | gleague.nba.com/twowayplayers | 현재 투웨이 계약 선수 90명 |
| `bios/{id}.json` | `commonplayerinfo` | 생년월일·신장·체중·포지션·드래프트·국적 |
| `biostats/{season}_{type}.json` | `leaguedashplayerbiostats` | 시즌 나이(생년월일 누락 시 보조) |
| `index/*.json` | `playerindex` Historical=1 | 전체 선수 색인(포지션·드래프트·국적) |
| `shots/*.json` | `shotchartdetail` | 이현중 슛 좌표(LOC_X·LOC_Y, 0.1피트) |
| `schedule/*.json` | `scheduleleaguev2` | G리그 일정 |
| `photos/kba/*` | 대한민국농구협회 갤러리 | 이현중 국가대표 사진(파일명에 선수명) |

모든 원자료 옆에 `.meta.json`(원문 URL, 수집 시각 UTC, 바이트 수)을 남긴다.

## 고정 과거 자료 (data/historical, git 포함)

완료 시즌(2017-18~2025-26 G리그, 2005-06~2025-26 NBA) 경기 기록, 선수 신상, 시즌 나이. 매일 갱신 때는 현재 시즌만 새로 받는다.

## 처리 자료 (data/processed)

| 표 | 단위 | 주요 열 |
|---|---|---|
| `gl_games` | 선수×경기 | 기본 기록 + 팀 합계(T_*), 상대 리바운드, 포제션, `game_type`(regular/showcase/playoffs) |
| `movement` | 이동 사건 | `event`: sign_two_way / sign_ten_day / sign_standard / sign_rest_of_season / sign_rookie_scale / sign_exhibit10 / extension / claim / convert / waive / trade, `resign` |
| `contract_spells` | 계약 구간 | start, end, kind. 방출로 닫힘. 10일 계약은 10일, 투웨이·정식은 시즌 말(이후 NBA 출전 시 연장). 체결 기록 없는 방출은 `unseen_signing` |
| `callups` | 공식 콜업 | 공식 목록 + PLAYER_ID 매칭(이름 철자 차이 8건 수동 별칭) |
| `signing_events` | 계약 사건 | `new` = 전날 계약 상태가 아닌 선수의 체결(재계약 제외) |
| `calendar` | 시즌 | G리그 첫·마지막 경기, NBA 정규시즌 끝, 투웨이 정원, 마감일과 근거(rule/empirical) |
| `snapshots` | 선수×시즌×관측일 | 관측일 이전 경기만으로 만든 변수, 결과(tw7/tw30/twS/any7/any30/anyS/debutS), `at_risk`, `left_gl` |

## 주요 변수 정의

- TS% = PTS / (2 × (FGA + 0.44 × FTA))
- eFG% = (FGM + 0.5 × 3PM) / FGA
- USG% = (FGA + 0.44 FTA + TOV) × (팀 출전시간/5) / (출전시간 × (팀 FGA + 0.44 팀 FTA + 팀 TOV))
- ORB% / DRB% = 리바운드 × (팀 출전시간/5) / (출전시간 × (팀 공격(수비) 리바운드 + 상대 수비(공격) 리바운드))
- `fg3_eb` = (3PM + μ·k) / (3PA + k), μ = 0.354, k = 246 (2017-18~2020-21 선수-시즌 50시도 이상에서 적률법 추정)
- `ft_eb` = 같은 방식, μ = 0.750, k = 25
- `twoway_eligible_approx` = 직전 시즌까지 NBA 정규시즌 출전 시즌 수 ≤ 3 (공식 YOS 근사)
- `open_slots` = 30 × 정원 − 관측일에 유효한 투웨이 계약 구간 수
- 나이 = (관측일 − 생년월일)/365.25. 생년월일이 없으면 시즌 나이 + (관측일 − 2월 1일)/365.25

## 공개 JSON (web/public/data)

`latest.json`, `lee-games.json`, `lee-probability.json`, `lee-profile.json`, `callup-board.json`, `comparable-players.json`, `nba-rosters.json`, `model-report.json`, `data-status.json`, `photos.json`, `databrew-card.json`. 모형이 검증을 통과하기 전에는 확률 필드가 모두 `null` 이다.

## 예측 기록 (data/predictions/predictions.csv, 추가만 가능)

generated_at, data_date, player_id, model_version, pred_type(`live`/`reconstructed`/`research`), twS·anyS(+90% 구간), debutS, tw7, tw30, any7, any30, rank_tw, n_pool.

## 정의 보완 (2026-12-04)

| 변수 | 정의 | 주의 |
|---|---|---|
| `has_prev_gl` | **직전 시즌** G리그 정규시즌·쇼케이스 출전 기록이 있으면 1 | 이현중은 2022-23에 뛰었지만 직전 시즌(2025-26)에는 기록이 없어 0이다. 오류가 아니라 정의 때문이다. 전체 G리그 경력은 `gl_seasons_prior`(이현중 1)로 따로 들어간다. 장기 공백 뒤 복귀를 따로 나타내는 변수는 v1.0에 없다. |
| `gl_seasons_prior` | 이번 시즌 전까지 G리그에서 뛴 시즌 수 | |
| `open_slots` | 30개 구단 × 투웨이 정원 − 그날 '투웨이 계약 중'으로 재구성된 선수 수 | v1.0 재구성은 계약 전환(ContractConverted) 139건 중 투웨이로의 전환 104건을 투웨이로 세지 않는다. 그래서 2026-12-04에 공식 트래커는 공석 0개(90/90), 모형 입력은 12개다. `docs/twoway-slots-audit.json` 참고. |
| `twoway_eligible_approx` | 직전 시즌까지 NBA 정규시즌 출전 시즌 수 ≤ 3 | 공식 서비스 연수가 아니라 근사다. 단체협약상 자격은 서비스 연수 기준이며, 확인할 수 없는 경우를 UNKNOWN으로 따로 두지 않는다(한계). |
