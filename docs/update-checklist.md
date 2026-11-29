# 갱신 점검 순서

자동 갱신(GitHub Actions `update-and-deploy`, 매일 11:40·18:40 UTC)이 기본이다. 수동 확인 순서:

1. Actions 실행 결과 확인 — `Collect, predict ...` 단계 실패 시 대부분 stats.gleague.nba.com 접속 문제다. 같은 실행을 반복하지 말고 로그의 HTTP 코드를 먼저 본다.
2. `web/public/data/latest.json` — `data_date`, `last_game`, `model.status`, `consistency_violations`.
3. 이현중 최근 경기 기록을 G리그 공식 기록(stats.gleague.nba.com/player/1631253)과 대조한다.
4. 후보 순위표에 이미 NBA 계약을 맺은 선수가 남아 있지 않은지 확인한다(`callup-board.json` → `signed`).
5. `data/predictions/predictions.csv`는 추가만 된다(테스트 `test_prediction_log_is_append_only`).
6. DATA LAB:
   - `web/public/data/lab/why.json`의 `data_date`가 `latest.json`과 같고, `reproduction.published_matches`가 true인지 본다(테스트 `test_why_reproduces_published_probability`). 다르면 화면이 설명을 숨긴다.
   - `lab/sim-gate.json`의 `ok`가 false면 시뮬레이터가 숨겨진다. 배포 단계 로그의 `Simulator release gate`를 본다.
7. 감사 재실행(월 1회 또는 의심이 생길 때. 결과를 보기 전에 표본 계획을 커밋한다):
   - `python -m pipeline.validation.independent_audit`: 시즌 합계 전수 대조, 콜업, 동명이인, 자유투 규칙
   - `python -m pipeline.validation.external_bbref`: Basketball-Reference 계약 사건 전수 대조(거래 페이지를 5초 간격으로 받는다)
   - `python -m pipeline.validation.pit_ab`: 미래 정보 A/B(약 1시간)
   - `python -m pipeline.validation.summary`
   - RealGM은 자동 접속 차단이 뜨면 우회하지 않는다.

로컬 실행:

```
python -m pipeline.update            # 수집 → 처리 → 스냅샷 → 예측 → 내보내기 → 공유 이미지
cd web && npm run build
```

## 하지 않는 것

- 매 경기 모형 재학습. 재학습은 `docs/model-protocol.md` 절차와 새 버전 번호로만 한다.
- `models/calibration/final_test.json` 재실행(`production final`은 한 번만 실행되도록 막혀 있다).
- 공개된 `live` 예측값 수정.

## 시즌 전환 때 고칠 값

`CURRENT`(collectors·cleaners·features·models·update 다섯 곳), `status.REGIME`에 새 시즌 정원·마감일, `callups.CALLUP_PAGES`에 새 시즌 주소, `LEE_WATCH_LAUNCH`.
