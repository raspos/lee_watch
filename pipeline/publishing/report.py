"""Generate docs/model-report.md — NBA CALL-UP MODEL 1.0 Initial Research Report.

Uses the unstripped values held by the pipeline (snapshots / predictions), so it must be run
after the final test. If the model did not pass, Lee's probability is reported as withheld.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from pipeline.models.production import predict_current

ROOT = Path(__file__).resolve().parents[2]
PROC = ROOT / "data" / "processed"
CAL = ROOT / "models" / "calibration"
WEB = ROOT / "web" / "public" / "data"
TN = {"twS": "시즌 내 투웨이", "tw30": "30일 내 투웨이", "tw7": "7일 내 투웨이", "anyS": "시즌 내 NBA 계약(모든 형태)",
      "any30": "30일 내 NBA 계약", "any7": "7일 내 NBA 계약", "debutS": "시즌 내 NBA 데뷔(경험 없는 선수)"}


def f(x, d=4):
    return "—" if x is None or (isinstance(x, float) and pd.isna(x)) else f"{x:.{d}f}"


def pc(x, d=1):
    return "—" if x is None or pd.isna(x) else f"{100 * x:.{d}f}%"


def table(rows, cols):
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def main():
    pop = json.loads((PROC / "population.json").read_text(encoding="utf-8"))
    audit = json.loads((ROOT / "docs" / "data-audit-results.json").read_text(encoding="utf-8"))["checks"]
    res = json.loads((PROC / "research.json").read_text(encoding="utf-8"))
    dev = pd.read_csv(CAL / "dev_summary.csv")
    sel = json.loads((CAL / "selection.json").read_text())
    final = json.loads((CAL / "final_test.json").read_text())
    comps = json.loads((WEB / "comparable-players.json").read_text(encoding="utf-8"))
    cal = pd.read_parquet(PROC / "calendar.parquet")
    preds, viol = predict_current()
    today = preds.landmark.max()
    lp = preds[(preds.PLAYER_ID == 1631253) & (preds.landmark == today)]
    latest = preds[preds.landmark == today]
    passed = final["targets"]["twS"]["passes"]
    L = []
    L.append("# NBA CALL-UP MODEL 1.0 — Initial Research Report\n")
    L.append(f"작성 기준일: {pd.Timestamp(today).date()} · 모형 버전 1.0.0 · 검증 프로토콜: `docs/model-protocol.md`(모형 학습 전 커밋)\n")
    L.append("## 1. 전체 데이터 수집 현황\n")
    L.append(f"- G리그 시즌: {', '.join(pop['seasons'])} (2026-27은 실시간 예측 대상)")
    L.append(f"- G리그 선수 {pop['gl_players']:,}명, 선수-시즌 {pop['gl_player_seasons']:,}개, 선수-경기 {pop['gl_player_games']:,}행 (정규시즌·쇼케이스/팁오프·플레이오프)")
    L.append(f"- NBA 공식 선수 이동 기록 2015-07~ , 공식 콜업 목록 {audit['official_callups']}건(시즌별 공식 합계와 전부 일치)")
    L.append(f"- 공식 콜업의 이동 기록 확인율 {pc(audit['callups_found_in_movement_feed'])}, 이현중 시즌 합계 공식 기록 일치: {all(o.get('match') for o in audit['lee_vs_official'])}")
    L.append(f"- 무작위 선수-시즌 {len(audit['random_sample_vs_official'])}개 공식 시즌 합계 완전 일치율 {pc(audit['random_sample_match_rate'], 0)} (불일치는 득점·리바운드 1~3개)")
    L.append(f"- 생년월일 기반 나이 사용 비율(관측 행 기준) {pc(audit['age_from_birthdate_share'])}\n")
    L.append("## 2. 시즌별 G리그 선수 수 (NBA 계약 없는 관측 선수)\n")
    L.append(table([[r["season"], r["players"], r["rows"], pop["events_by_season"].get(r["season"], 0), pop["twoway_events_by_season"].get(r["season"], 0)] for r in pop["by_season"]],
                   ["시즌", "선수", "관측 행", "신규 NBA 계약", "신규 투웨이(자격자)"]))
    L.append("\n## 3. 시즌별 투웨이 계약 체결자 수\n")
    L.append(table([[s, v.get("sign_two_way", 0), v.get("sign_ten_day", 0), v.get("sign_standard", 0) + v.get("sign_rest_of_season", 0)] for s, v in sorted(res["signings_by_season"].items())],
                   ["시즌", "투웨이", "10일", "정식·잔여시즌"]))
    L.append("\n(G리그 출전 선수가 G리그 시즌 중 새로 맺은 계약. 재계약 제외)\n")
    L.append("## 4. 계약 자격이 있는 선수의 계약률\n")
    L.append(f"관측 단위(선수-시즌, 시즌 42일 이후 첫 관측일, 5경기 이상): {res['n']:,}개 중 NBA 계약 {res['events_any']}개({pc(res['events_any'] / res['n'])}), 투웨이 {res['events_tw']}개.\n")
    L.append(f"계약 없이 끝난 선수-시즌 {pop['no_contract_player_seasons']:,}개, 계약 없이 G리그 출전이 21일 이상 끊긴(이탈) 선수-시즌 {pop['left_gl_without_contract']:,}개.\n")

    def rt(key, title):
        L.append(f"### {title}\n")
        L.append(table([[r["group"], r["n"], r["events"], pc(r["rate"]), f"{pc(r['lo'])}–{pc(r['hi'])}"] for r in res[key]], ["집단", "n", "계약", "계약률", "90% 구간"]))
        L.append("")
    L.append("## 5. 계약 성공·실패 집단 비교\n")
    rt("pts36_quintile", "36분당 득점 5분위")
    rt("ts_quintile", "TS% 5분위")
    L.append(f"득점 상위 10명(시즌별, 20분 이상) 계약률 {pc(res['top_scorers']['rate'])}(n={res['top_scorers']['n']}). 계약 못 한 선수 평균 {res['top_scorers']['mean_age_unsigned']:.1f}세, 계약한 선수 {res['top_scorers']['mean_age_signed']:.1f}세.\n")
    L.append("## 6. 나이별 계약률\n"); rt("age", "나이")
    L.append("## 7. 포지션별 계약률\n"); rt("position", "포지션")
    L.append("## 8. 슈팅 효율과 계약률\n"); rt("three_point_profile", "3점 정확도(보정) × 36분당 시도"); rt("tall_shooter", "장신 슈터")
    L.append("## 9. 공격 점유율과 계약률\n"); rt("usage_efficiency", "USG% × TS% (중앙값 기준)")
    L.append("저점유·고효율 선수가 유리하다는 통념과 달리, 이 자료에서는 고점유·고효율 집단의 계약률이 가장 높다. 상관관계이며 인과가 아니다.\n")
    L.append("## 10. 투웨이 계약 정원 확대 효과\n"); rt("slot_era", "투웨이 자격자의 시즌 내 투웨이 계약률")
    L.append("정원 확대(2023-24) 전후 비교는 같은 시기의 다른 변화(마감일 3월 4일, 2021-22 하드십 등)와 섞여 있다.\n")
    L.append("## 11. 후보 모형별 백테스트 (walk-forward 2021-22~2024-25 평균)\n")
    L.append(table([[TN[r.target], r.model, f(r.brier), f(r.bss, 3), f(r.logloss), f(r.auc, 3), f(r.prauc, 3), f(r.cal_int, 2), f(r.cal_slope, 2), f(r.p20, 3), f(r.r20, 3)]
                    for r in dev.itertuples()], ["목표", "모형", "Brier", "BSS", "LogLoss", "AUC", "PR-AUC", "보정 절편", "보정 기울기", "P@20", "R@20"]))
    L.append("\n### 하위 집단별 성능 (투웨이·시즌, 선정 모형 M2, walk-forward 4개 시즌)\n")
    from sklearn.metrics import brier_score_loss, roc_auc_score
    dp = pd.read_parquet(CAL / "dev_preds_twS.parquet")
    dp["grp_exp"] = (dp.nba_games_prior > 0).map({True: "NBA 경험 있음", False: "NBA 경험 없음"})
    dp["grp_pos"] = dp.POSITION.fillna("?").str.split("-").str[0]
    dp["grp_age"] = pd.cut(dp.age, [0, 23, 26, 50], labels=["≤23", "24-26", "27+"]).astype(str)
    dp["grp_time"] = (dp.days_since_start < 60).map({True: "초반(60일 미만)", False: "후반(60일 이상)"})
    rows = []
    for col, lab in [("grp_exp", "신규/기존"), ("grp_pos", "포지션"), ("grp_age", "나이"), ("grp_time", "시즌 시점")]:
        for k, g in dp.groupby(col):
            if len(g) < 200 or g.y.sum() < 5:
                continue
            rows.append([lab, k, len(g), int(g.y.sum()), pc(g.M2.mean()), pc(g.y.mean()), f(brier_score_loss(g.y, g.M2)),
                         f(brier_score_loss(g.y, g.M0)), f(roc_auc_score(g.y, g.M2), 3)])
    L.append(table(rows, ["구분", "집단", "n", "사건", "평균 예측", "실제", "Brier M2", "Brier M0", "AUC"]))
    L.append("\nM0 기초율, M1 유사 선수 50명, M2 L2 로지스틱(상호작용 9개), M3 LightGBM, M4 CatBoost, M5 주간 이산시간 생존, M6 경쟁 위험(계약/이탈/유지), M7 앙상블.\n")
    L.append("## 12. 최종 모형 선정 이유\n")
    L.append("사전 규칙: BSS>0, 보정 기울기 0.7~1.3, |보정 절편|<0.5를 통과한 후보 중 Brier 최저, 차이 0.0005 미만이면 더 단순한 모형.\n")
    L.append(table([[TN[k], v or "없음(공개 안 함)"] for k, v in sel.items()], ["목표", "선정"]))
    L.append("")
    L.append(f"## 13. 확률 보정 결과 — 최종 테스트 {final['test_season']} (1회 실행, {final['run_at'][:10]})\n")
    rows = []
    for k, v in final["targets"].items():
        m = v.get("model") or {}
        rows.append([TN[k], v["selected"], f(m.get("brier")), f(v["M0"]["brier"]), f(m.get("bss"), 3), f(m.get("auc"), 3), f(m.get("cal_intercept"), 2), f(m.get("cal_slope"), 2), "통과" if v["passes"] else "미통과"])
    L.append(table(rows, ["목표", "모형", "Brier", "M0 Brier", "BSS", "AUC", "보정 절편", "보정 기울기", "판정"]))
    c = final["targets"]["twS"].get("calibration") or []
    if c:
        L.append("\n투웨이(시즌) 예측 구간별 실제 계약률:\n")
        L.append(table([[x["b"], x["n"], pc(x["pred"]), pc(x["obs"])] for x in c], ["예측 구간", "n", "평균 예측", "실제"]))
    L.append(f"\n확률 논리 관계 위반률(단조 보정 전): " + ", ".join(f"{k} {pc(v)}" for k, v in viol.items()) + "\n")
    L.append("## 14. 이현중의 최초 검증된 예측 확률\n")
    if passed and len(lp):
        x = lp.iloc[0]
        L.append(f"- 기준일 {pd.Timestamp(today).date()} (팁오프 대회 6경기 후)")
        L.append(f"- 시즌 내 투웨이 계약 {pc(x.twS)} (90% 구간 {pc(x.twS_lo)}–{pc(x.twS_hi)})")
        L.append(f"- 시즌 내 NBA 계약(모든 형태) {pc(x.anyS)} (90% 구간 {pc(x.anyS_lo)}–{pc(x.anyS_hi)})")
        L.append(f"- NBA 정규시즌 데뷔 출전 {pc(x.debutS)}")
        L.append(f"- 30일 내 투웨이 {pc(x.tw30)}, 7일 내 투웨이 {pc(x.tw7)}\n")
        L.append("## 15. 이현중의 예측 순위\n")
        rk = latest.twS.rank(ascending=False, method="min")[lp.index[0]]
        rk2 = latest.anyS.rank(ascending=False, method="min")[lp.index[0]]
        L.append(f"- 투웨이: 자격 있는 계약 후보 {int(latest.twS.notna().sum())}명 중 {int(rk)}위")
        L.append(f"- NBA 계약: 계약 후보 {int(latest.anyS.notna().sum())}명 중 {int(rk2)}위\n")
    else:
        L.append("검증 미통과 — 확률을 공개하지 않는다.\n")
    L.append("## 16. 유사 선수 분석\n")
    L.append(f"같은 시점(시즌 {comps['as_of_days']}일째 ±10일) NBA 계약이 없던 과거 선수-시즌 {comps['pool']}개 중 표준화 거리 기준 상위 10명:\n")
    L.append(table([[p["name"], p["season"], p["team"], f(p["age"], 1), f(p["pts36"], 1), f(p["fg3"], 3), f(p["ts"], 3), "투웨이" if p["twS"] else ("NBA 계약" if p["anyS"] else "없음"), p["nba_games_after"]] for p in comps["players"][:10]],
                   ["선수", "시즌", "팀", "나이", "PTS/36", "3P%", "TS%", "그 시즌 계약", "이후 NBA 경기"]))
    top = comps["players"]
    for k in (10, 20, 50):
        t = top[:k]
        L.append(f"\n- 상위 {k}명: 그 시즌 투웨이 {sum(p['twS'] for p in t)}명, NBA 계약 {sum(p['anyS'] for p in t)}명, 이후 NBA 출전 {sum(p['nba_games_after'] > 0 for p in t)}명")
    L.append("\n## 17. 데이터 및 모형의 한계\n")
    L.append("`docs/limitations.md` 참조. 요약: 계약 상태 재구성(공식 콜업의 84%만 전날 '계약 없음'으로 재현), 투웨이 자격은 NBA 출전 시즌 수로 근사, 2020-21~2022-23 마감일은 경험값, 선발·온오프 등 세부 지표 부재, 7·30일 확률은 기초율과 차이가 작음, 관측 자료의 상관관계는 인과가 아님.\n")
    (ROOT / "docs" / "model-report.md").write_text("\n".join(L), encoding="utf-8")
    print("report written; twS passed:", passed)


if __name__ == "__main__":
    main()


def write_audit(a):
    L = ["# 데이터 감사 결과", "", "`python -m pipeline.validation.audit` 실행 결과(`docs/data-audit-results.json`)를 정리했다.", ""]
    L.append(table([
        ["동일 경기·선수 중복 행", a["duplicate_player_games"], "0이어야 함"],
        ["한 ID에 여러 이름", a["player_ids_with_multiple_names"], "0이어야 함"],
        ["한 이름에 여러 ID(동명이인)", len(a["names_with_multiple_ids"]), "ID 기준 병합으로 분리: " + ", ".join(a["names_with_multiple_ids"])],
        ["관측일 이후 경기가 변수에 들어간 행", a["leak_last_game_on_or_after_landmark"], "표본 3,000행 + 테스트 전체 검사"],
        ["나이 누락 행 비율", pc(a["missing_age_rows_share"], 3), ""],
        ["생년월일 기반 나이 비율", pc(a["age_from_birthdate_share"]), ""],
        ["포지션 누락 비율", pc(a["position_missing_share"]), ""],
        ["공식 콜업 건수", a["official_callups"], "시즌별 공식 합계와 일치"],
        ["공식 콜업이 이동 기록에 있는 비율(±3일)", pc(a["callups_found_in_movement_feed"]), ""],
        ["공식 콜업이 전날 '계약 없음'으로 재구성되는 비율", pc(a["callups_at_risk_day_before_share"]), "연속 10일 계약 제외"],
        ["체결 기록 없는 방출 비율", pc(a["orphan_waive_share"]), "계약 시작일 추정"],
        ["공식 투웨이 명단 행", a["twoway_tracker_rows"], "현재 시즌 계약 상태에 반영"],
        ["무작위 선수-시즌 공식 합계 완전 일치율", pc(a["random_sample_match_rate"], 0), "불일치는 득점·리바운드 1~3개"],
    ], ["점검", "결과", "비고"]))
    L.append("\n## 이현중 기록 대조 (NBA G리그 공식 시즌 합계)\n")
    for o in a["lee_vs_official"]:
        if "official" in o:
            L.append(f"- {o['season']} {o['type']}: 공식 {o['official']} / 재계산 {o['rebuilt']} → {'일치' if o['match'] else '불일치'}")
    L.append("\n## 무작위 표본 (GP, PTS, REB, 3PM)\n")
    L.append(table([[z["player_id"], z["season"], z["rebuilt"], z["official"], "일치" if z["match"] else "차이"] for z in a["random_sample_vs_official"]],
                   ["선수 ID", "시즌", "재계산", "공식", "판정"]))
    (ROOT / "docs" / "data-audit.md").write_text("\n".join(L), encoding="utf-8")
