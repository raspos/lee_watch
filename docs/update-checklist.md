# 갱신 점검 순서

자동 갱신(GitHub Actions `update-and-deploy`, 매일 11:40·18:40 UTC)이 기본이다. 수동 확인 순서:

1. Actions 실행 결과 확인 — `Collect, predict ...` 단계 실패 시 대부분 stats.gleague.nba.com 접속 문제다. 같은 실행을 반복하지 말고 로그의 HTTP 코드를 먼저 본다.
2. `web/public/data/latest.json` — `data_date`, `last_game`, `model.status`, `consistency_violations`.
3. 이현중 최근 경기 기록을 G리그 공식 기록(stats.gleague.nba.com/player/1631253)과 대조한다.
4. 후보 순위표에 이미 NBA 계약을 맺은 선수가 남아 있지 않은지 확인한다(`callup-board.json` → `signed`).
5. `data/predictions/predictions.csv`는 추가만 된다(테스트 `test_prediction_log_is_append_only`).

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
