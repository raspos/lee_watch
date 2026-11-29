# 이현중 WATCH — ROAD TO THE NBA

**NBA까지, 한 경기씩.** 이현중의 NBA 도전을 매 경기 기록하고, 2017-18시즌 이후 G리그에서 NBA 계약이 없던 선수 전원의 계약 성공·실패 기록으로 학습한 **NBA CALL-UP MODEL**로 NBA 입성 확률을 추정하는 DataBrew SPORTS 프로젝트.

- 공개 주소: https://raspos.github.io/lee_watch/
- 검증 프로토콜(모형 학습 전 커밋): [docs/model-protocol.md](docs/model-protocol.md)
- 연구보고서: [docs/model-report.md](docs/model-report.md)
- DATA LAB 사전 등록: [docs/datalab-protocol.md](docs/datalab-protocol.md), [docs/audit-v1.1-protocol.md](docs/audit-v1.1-protocol.md)
- 데이터 사전 / 감사 / 한계: [docs/data-dictionary.md](docs/data-dictionary.md), [docs/data-audit.md](docs/data-audit.md), [docs/limitations.md](docs/limitations.md)
- 갱신 점검: [docs/update-checklist.md](docs/update-checklist.md)

## 구조

```
pipeline/collectors   공식 API·페이지 수집(캐시·재시도·호출 간격 1초)
pipeline/cleaners     처리 DB(build_db), 완료 시즌 고정(freeze)
pipeline/features     계약 구간 재구성(status), 관측일 스냅샷(snapshots)
pipeline/models       후보 비교(train), 최종 테스트·운영 모형(production), 연구(research)
pipeline/validation   데이터 감사(audit), 독립 재계산(independent_audit), 외부 대조(external_*), 미래 정보 A/B(pit_ab), 민감도(sensitivity), DATA LAB 요약(summary)
pipeline/publishing   사이트 JSON(export), 사진 아카이브(photos), 공유 이미지(og)
pipeline/update.py    매일 자동 갱신(모형 재학습 없음)
web/                  React + TypeScript + Vite + ECharts
data/historical       완료 시즌 고정 자료(git 포함)
data/predictions      예측 기록(추가만)
models/artifacts      고정된 운영 모형
```

이 프로젝트는 NBA, NBA G리그, 구단, 선수와 관계없는 독립 데이터 기록이다.
