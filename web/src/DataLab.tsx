import React, { useMemo, useState } from "react";
import { tr, useData, useLang, pct, num, fmtDate, Lang } from "./lib";
import type { Latest } from "./types";
import Chart, { C } from "./components/Chart";
// @ts-ignore plain JS module shared with the Node release gate
import { features as simFeatures, predict as simPredict, addDays } from "./lib/model.js";

/* ------------------------------------------------------------------ types (loose: JSON from pipeline) */
type Factor = { key: string; ko: string; en: string; features: string[]; logit_shapley: number; prob_shapley: number; logit_main: number };
type Why = {
  data_date: string; model_version: string; published_twS: number; intercept: number; reference_probability: number; logit: number; raw_probability: number;
  interval: { lo: number; hi: number; method: string };
  reproduction: { numpy_raw: number; sklearn_raw: number; abs_diff: number; published: number; chain_value: number; published_matches: boolean; tw30_raw: number; tw7_published: number };
  factors: Factor[]; shapley_check: { sum_logit: number; expected_logit: number; sum_prob: number; expected_prob: number };
  features: { feature: string; group: string; parents: string[] | null; raw: number | null; missing: boolean; clipped: boolean; prepared: number; mean: number; scale: number; z: number; coef: number; term: number }[];
  shooting_adjustment: { stat: string; made: number; attempts: number; raw: number; league_mean: number; prior_strength: number; adjusted: number; difference: number; weight_on_own: number }[];
  lay: { historical: { rate: number; lo: number; hi: number; signed: number; player_seasons: number; window_days: number[] };
         comparison: { feature: string; ko: string; en: string; lee: number; median: number; percentile: number; n: number }[]; model: { p: number; lo: number; hi: number } };
};
type CalRow = { band: string; rows: number; players: number; player_seasons: number; player_seasons_signed: number; pred: number; obs: number; obs_lo: number; obs_hi: number };
type Backtest = {
  twS: { calibration: CalRow[]; by_split: Record<string, { rows: number; player_seasons: number; players: number; mean_pred: number; obs: number }> };
  anyS: { calibration: CalRow[] };
  post_processing: { rule: string; rows: number; rows_changed: number; max_change_pp: number; calibration_published: CalRow[];
    by_season: { season: string; raw: Metric; published: Metric; rows_changed: number }[] };
  similar: { band: number[]; player_seasons: number; signed: number; rate: number; lo: number; hi: number; mean_pred: number; examples: { name: string; season: string; date: string; p: number; signed: number }[] };
  final_test: Record<string, Metric | null>;
};
type Metric = { brier: number; bss: number; auc: number | null; mean_pred?: number; obs?: number; rows?: number; cal_slope?: number };
type Summary = any;

export const LAB_TABS: { key: string; ko: string; en: string }[] = [
  { key: "audit", ko: "데이터 검증", en: "Data audit" },
  { key: "why", ko: "이 숫자의 이유", en: "Why this number" },
  { key: "model", ko: "모형", en: "Model" },
  { key: "backtest", ko: "과거 성능", en: "Backtest" },
  { key: "calibration", ko: "확률 보정", en: "Calibration" },
  { key: "simulator", ko: "시뮬레이터", en: "Simulator" },
  { key: "download", ko: "내려받기", en: "Download" },
  { key: "changelog", ko: "정정 기록", en: "Changelog" },
  { key: "method", ko: "방법론", en: "Method" },
];

const pp1 = (v: number | null | undefined, d = 1) => (v == null || Number.isNaN(v) ? "—" : `${v > 0 ? "+" : v < 0 ? "−" : "±"}${Math.abs(v * 100).toFixed(d)}%p`);
const sgn = (v: number, d = 3) => `${v > 0 ? "+" : v < 0 ? "−" : "±"}${Math.abs(v).toFixed(d)}`;
const fixed = (v: number | null | undefined, d = 4) => (v == null || Number.isNaN(v) ? "—" : Number(v).toFixed(d));
const Badge = ({ kind, lang }: { kind: "internal" | "external" | "pending"; lang: Lang }) => (
  <span className={`badge b-${kind}`}>{kind === "internal" ? tr(lang, "자체 점검", "Internal check") : kind === "external" ? tr(lang, "외부 매체 대조", "External publisher") : tr(lang, "미완료", "Not done")}</span>
);

/* ------------------------------------------------------------------ factor chart */
function FactorChart({ factors, unit, lang, top = 14 }: { factors: Factor[]; unit: "prob" | "logit"; lang: Lang; top?: number }) {
  const rows = [...factors].sort((a, b) => Math.abs(unit === "prob" ? b.prob_shapley : b.logit_shapley) - Math.abs(unit === "prob" ? a.prob_shapley : a.logit_shapley)).slice(0, top).reverse();
  const val = (f: Factor) => (unit === "prob" ? 100 * f.prob_shapley : f.logit_shapley);
  const option = {
    animation: false,
    grid: { left: 150, right: 56, top: 8, bottom: 28 },
    xAxis: { type: "value", axisLabel: { formatter: unit === "prob" ? "{value}%p" : "{value}" }, splitLine: { lineStyle: { color: C.grid } } },
    yAxis: { type: "category", data: rows.map((f) => (lang === "ko" ? f.ko : f.en)), axisTick: { show: false }, axisLine: { show: false }, axisLabel: { color: C.ink2 } },
    tooltip: { trigger: "item", formatter: (p: any) => `${p.name}: ${unit === "prob" ? `${p.value > 0 ? "+" : ""}${p.value.toFixed(2)}%p` : `${p.value > 0 ? "+" : ""}${p.value.toFixed(3)}`}` },
    series: [{
      type: "bar", barWidth: 14,
      data: rows.map((f) => ({ value: val(f), itemStyle: { color: val(f) >= 0 ? C.tw : C.any, borderRadius: val(f) >= 0 ? [0, 4, 4, 0] : [4, 0, 0, 4] } })),
      label: { show: true, position: "right", formatter: (p: any) => (unit === "prob" ? `${p.value > 0 ? "+" : ""}${p.value.toFixed(1)}` : `${p.value > 0 ? "+" : ""}${p.value.toFixed(2)}`), color: C.ink2, fontSize: 11 },
    }],
  };
  return <Chart option={option} height={Math.max(200, rows.length * 26 + 40)} label={tr(lang, "확률을 움직이는 요인", "What moves the probability")} />;
}

/* ------------------------------------------------------------------ main-page summary */
export function WhyCard({ latest }: { latest: Latest | null }) {
  const lang = useLang();
  const w = useData<Why>("lab/why.json");
  const ok = w && latest && w.data_date === latest.data_date && w.reproduction.published_matches;
  return (
    <section className="sec ivory" id="data-lab"><div className="wrap">
      <h2 className="sec-title"><span>WHY THIS NUMBER</span>{ok ? tr(lang, `왜 ${pct(w!.published_twS, 1)}인가?`, `Why ${pct(w!.published_twS, 1)}?`) : tr(lang, "이 숫자는 어떻게 나왔나", "Where this number comes from")}</h2>
      {ok ? <>
        <ol className="why-steps">
          <li><b>{pct(w!.lay.historical.rate, 1)}</b><span>{tr(lang, `과거 같은 시점 미계약 선수 ${w!.lay.historical.player_seasons.toLocaleString()}명의 실제 투웨이 계약률`, `Actual two-way rate of ${w!.lay.historical.player_seasons.toLocaleString()} unsigned players at this point in past seasons`)}</span></li>
          <li><b>{tr(lang, "과거 선수와 비교", "Versus past players")}</b><span>{[...w!.lay.comparison].sort((a, b) => Math.abs(b.percentile - 50) - Math.abs(a.percentile - 50)).slice(0, 5).map((c) => { const hi = c.percentile >= 50, v = Math.max(1, Math.round(hi ? 100 - c.percentile : c.percentile)); const nm = lang === "ko" ? c.ko : c.en; if (c.feature === "age") return tr(lang, `나이 ${hi ? "많은" : "어린"} 순 상위 ${v}%`, `${hi ? "older" : "younger"} than ${100 - v}%`); return `${nm} ${hi ? tr(lang, "상위", "top") : tr(lang, "하위", "bottom")} ${v}%`; }).join(" · ")}</span></li>
          <li><b>{pct(w!.published_twS, 1)}</b><span>{tr(lang, `통계 모형 추정 · 90% 구간 ${pct(w!.interval.lo)}–${pct(w!.interval.hi)}`, `Model estimate · 90% range ${pct(w!.interval.lo)}–${pct(w!.interval.hi)}`)}</span></li>
        </ol>
        <h3 className="mini">{tr(lang, "확률을 움직이는 요인", "What moves the probability")}</h3>
        <FactorChart factors={w!.factors} unit="prob" lang={lang} top={8} />
        <p className="note">{tr(lang, "주황: 확률을 올린 요인 · 파랑: 내린 요인 (%p)", "Orange raises, blue lowers (pp)")}</p>
        <p><a className="btn" href="#lab/why">{tr(lang, "계산 과정 · DATA LAB", "Full calculation · DATA LAB")}</a></p>
      </> : <p className="note">{tr(lang, "최신 예측과 같은 날짜·모형의 계산 근거가 아직 없습니다.", "No explanation matching the latest prediction yet.")}</p>}
    </div></section>
  );
}

/* ------------------------------------------------------------------ lab page */
export function LabPage({ tab, latest, method }: { tab: string; latest: Latest | null; method?: React.ReactNode }) {
  const lang = useLang();
  const active = LAB_TABS.find((t) => t.key === tab)?.key || "audit";
  return (
    <section className="sec ivory lab" id="lab"><div className="wrap">
      <p className="kicker-dark"><a href="#top" onClick={() => (location.hash = "")}>← {tr(lang, "메인으로", "Back to main")}</a></p>
      <h2 className="sec-title"><span>DATA LAB</span>{tr(lang, "꿈은 응원하되, 확률은 데이터에 맡긴다", "Cheer the dream, leave the odds to the data")}</h2>
      <nav className="lab-tabs" aria-label="DATA LAB">
        {LAB_TABS.map((t) => <a key={t.key} href={`#lab/${t.key}`} aria-current={active === t.key ? "page" : undefined}>{lang === "ko" ? t.ko : t.en}</a>)}
      </nav>
      {active === "audit" && <AuditTab />}
      {active === "why" && <WhyTab latest={latest} />}
      {active === "model" && <ModelTab />}
      {active === "backtest" && <BacktestTab />}
      {active === "calibration" && <CalibrationTab />}
      {active === "simulator" && <SimulatorTab latest={latest} />}
      {active === "download" && <DownloadTab />}
      {active === "changelog" && <ChangelogTab />}
      {active === "method" && <div className="lab-method">{method}</div>}
    </div></section>
  );
}

/* ------------------------------------------------------------------ DATA AUDIT */
function DailyChecks() {
  const lang = useLang();
  const c = useData<any>("checks.json");
  if (!c) return null;
  const bad = c.checks.filter((x: any) => !x.ok);
  return <details className="fold" open={bad.length > 0}>
    <summary>{tr(lang, `매일 자동 검증 ${c.n - bad.length}/${c.n} 통과`, `Daily checks ${c.n - bad.length}/${c.n} passed`)} <span className={`badge ${c.passed ? "b-done" : "b-pending"}`}>{c.passed ? tr(lang, "게시됨", "Published") : tr(lang, "게시 중단", "Held")}</span></summary>
    <p className="note">{tr(lang, `기준일 ${c.data_date} · 심각한 오류가 나오면 새 확률을 올리지 않고 마지막 검증본을 유지합니다.`, `As of ${c.data_date} · severe errors stop publication; the last validated data stays up.`)}</p>
    {bad.length > 0 && <div className="tscroll"><table className="perf small"><thead><tr><th>{tr(lang, "항목", "Check")}</th><th>{tr(lang, "수준", "Level")}</th><th>{tr(lang, "내용", "Detail")}</th></tr></thead>
      <tbody>{bad.map((x: any) => <tr key={x.key}><td>{x.key}</td><td>{x.severity === "severe" ? tr(lang, "심각", "Severe") : tr(lang, "경고", "Warning")}</td><td>{x.detail}</td></tr>)}</tbody></table></div>}
  </details>;
}

function AuditTab() {
  const lang = useLang();
  const s = useData<Summary>("lab/audit-summary.json");
  if (!s) return <p className="note">{tr(lang, "감사 결과를 불러오는 중", "Loading audit")}</p>;
  return <>
    <p className="lead">{tr(lang, "수집 프로그램과 따로 짠 감사 코드로 원자료를 다시 계산하고, 허용되는 외부 매체와 대조했습니다. 같은 원천(NBA G리그 기록)을 쓰는 매체끼리 숫자가 같다고 독립 검증이 되는 것은 아닙니다.", "A separate audit program recomputed the raw data and compared it with external publishers where permitted. Agreement between publishers that use the same upstream (NBA G League stats) is not independent verification.")}</p>
    <div className="method-tiles">
      {s.tiles.map((t: any) => <div className="tile" key={t.key}><b>{t.value}</b><span>{lang === "ko" ? t.ko : t.en}</span><Badge kind={t.kind} lang={lang} /></div>)}
    </div>
    <DailyChecks />
    {s.sections.map((sec: any) => (
      <details className="fold" key={sec.key} open={sec.open}>
        <summary>{lang === "ko" ? sec.ko : sec.en} <Badge kind={sec.kind} lang={lang} /></summary>
        {(lang === "ko" ? sec.body_ko : sec.body_en).map((p: string, i: number) => <p key={i}>{p}</p>)}
        {sec.table && <div className="tscroll"><table className="perf"><thead><tr>{sec.table.head.map((h: string) => <th key={h}>{h}</th>)}</tr></thead>
          <tbody>{sec.table.rows.map((r: any[], i: number) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody></table></div>}
        {sec.links && <p className="note">{sec.links.map((l: any) => <a key={l.href} href={l.href} target="_blank" rel="noreferrer">{l.label}</a>).reduce((a: any, b: any) => [a, " · ", b])}</p>}
      </details>
    ))}
    <p className="note">{tr(lang, "기준 시각", "Generated")} {s.generated_at?.slice(0, 16).replace("T", " ")} UTC</p>
  </>;
}

/* ------------------------------------------------------------------ WHY */
function WhyTab({ latest }: { latest: Latest | null }) {
  const lang = useLang();
  const w = useData<Why>("lab/why.json");
  const [unit, setUnit] = useState<"prob" | "logit">("prob");
  if (!w) return null;
  const stale = !latest || w.data_date !== latest.data_date || !w.reproduction.published_matches;
  if (stale) return <p className="pending-box">{tr(lang, "최신 공개 확률과 같은 입력값의 계산 근거가 아니어서 표시하지 않습니다.", "Hidden: this explanation does not match the latest published probability.")}</p>;
  const h = w.lay.historical;
  return <>
    <p className="lead">{tr(lang, `${fmtDate(w.data_date, lang, true)} 기준 공개 확률 ${pct(w.published_twS, 2)}이 어떻게 계산됐는지 그대로 보여줍니다.`, `Exactly how the ${pct(w.published_twS, 2)} published on ${fmtDate(w.data_date, lang, true)} was computed.`)}</p>
    <h3>{tr(lang, "쉽게 보기: 3단계", "In three steps")}</h3>
    <ol className="why-steps big">
      <li><b>{pct(h.rate, 1)}</b><span>{tr(lang, `① 과거 실제 계약률 — 2017-18~2025-26시즌 같은 시점(시즌 ${h.window_days[0]}~${h.window_days[1]}일째)에 투웨이 자격이 있고 계약이 없던 선수-시즌 ${h.player_seasons.toLocaleString()}개 중 ${h.signed}개(95% 구간 ${pct(h.lo, 1)}–${pct(h.hi, 1)})가 그 시즌 투웨이 계약을 맺었습니다.`, `① Historical rate — of ${h.player_seasons.toLocaleString()} eligible unsigned player-seasons at the same point of 2017-18…2025-26, ${h.signed} (95% CI ${pct(h.lo, 1)}–${pct(h.hi, 1)}) signed a two-way that season.`)}</span></li>
      <li><b>{tr(lang, "②", "②")}</b><span>{tr(lang, "이현중은 그 선수들과 이렇게 다릅니다.", "How Lee differs from them.")}
        <div className="tscroll"><table className="perf"><thead><tr><th>{tr(lang, "항목", "Stat")}</th><th>{tr(lang, "이현중", "Lee")}</th><th>{tr(lang, "비교 집단 중앙값", "Group median")}</th><th>{tr(lang, "백분위", "Percentile")}</th></tr></thead>
          <tbody>{w.lay.comparison.map((c) => <tr key={c.feature}><td>{lang === "ko" ? c.ko : c.en}</td><td>{fixed(c.lee, c.lee < 2 ? 3 : 1)}</td><td>{fixed(c.median, c.median < 2 ? 3 : 1)}</td><td>{num(c.percentile, 0)}</td></tr>)}</tbody></table></div></span></li>
      <li><b>{pct(w.published_twS, 1)}</b><span>{tr(lang, `③ 이 차이를 과거 자료로 학습한 통계 모형(L2 로지스틱 회귀)의 추정. 90% 구간 ${pct(w.interval.lo, 1)}–${pct(w.interval.hi, 1)}.`, `③ Estimate of a statistical model (L2 logistic regression) trained on past data. 90% range ${pct(w.interval.lo, 1)}–${pct(w.interval.hi, 1)}.`)}</span></li>
    </ol>
    <p className="note">{tr(lang, `①의 역사적 계약률(${pct(h.rate, 1)})과 모형의 기준점(절편, ${pct(w.reference_probability, 2)})은 다른 개념입니다. 기준점은 모든 입력이 학습 자료 평균인 가상의 선수에 대한 모형값입니다.`, `The historical rate in ① (${pct(h.rate, 1)}) and the model reference (intercept, ${pct(w.reference_probability, 2)}) differ: the reference is the model value for a hypothetical player at the training mean on every input.`)}</p>

    <h3>{tr(lang, "확률을 움직이는 요인", "What moves the probability")}</h3>
    <div className="seg" role="group">
      <button aria-pressed={unit === "prob"} onClick={() => setUnit("prob")}>{tr(lang, "확률(%p)", "Probability (pp)")}</button>
      <button aria-pressed={unit === "logit"} onClick={() => setUnit("logit")}>{tr(lang, "로그오즈", "Log-odds")}</button>
    </div>
    <FactorChart factors={w.factors} unit={unit} lang={lang} />
    <p className="note">{unit === "prob"
      ? tr(lang, `정확한 Shapley 분해: 요인 14개의 기여 합 ${pp1(w.shapley_check.sum_prob, 2)} = 공개 확률 ${pct(w.raw_probability, 2)} − 기준점 ${pct(w.reference_probability, 2)}. 상호작용 항은 두 요인이 같이 있을 때만 생기므로 둘에게 반씩 나뉩니다.`, `Exact Shapley decomposition: the 14 factor contributions sum to ${pp1(w.shapley_check.sum_prob, 2)} = ${pct(w.raw_probability, 2)} − reference ${pct(w.reference_probability, 2)}. Interaction terms are split equally between their two factors.`)
      : tr(lang, `로그오즈 단위(모형 내부의 직접 합): 합 ${sgn(w.shapley_check.sum_logit)} = z ${sgn(w.logit)} − 절편 ${sgn(w.intercept)}. 로그오즈 기여는 %p가 아닙니다.`, `Log-odds (the model's own additive scale): sum ${sgn(w.shapley_check.sum_logit)} = z ${sgn(w.logit)} − intercept ${sgn(w.intercept)}. Log-odds are not percentage points.`)}</p>

    <h3>{tr(lang, "슈팅 성공률 보정", "Shooting-rate adjustment")}</h3>
    <p>{tr(lang, "보정 성공률 = (실제 성공 + μ×k) ÷ (실제 시도 + k). μ는 과거 리그 평균, k는 과거 선수 간 실력 차이로 추정한 사전분포 강도(2017-18~2020-21 자료).", "Adjusted rate = (made + μ·k) / (attempts + k); μ is the historical league mean, k the prior strength estimated from between-player spread (2017-18…2020-21).")}</p>
    <div className="tscroll"><table className="perf"><thead><tr><th></th><th>{tr(lang, "성공/시도", "Made/att")}</th><th>{tr(lang, "실제", "Raw")}</th><th>μ</th><th>k</th><th>{tr(lang, "보정", "Adjusted")}</th><th>{tr(lang, "차이", "Diff")}</th><th>{tr(lang, "본인 기록 비중", "Own weight")}</th></tr></thead>
      <tbody>{w.shooting_adjustment.map((e) => <tr key={e.stat}><td>{e.stat === "fg3" ? tr(lang, "3점슛", "3PT") : tr(lang, "자유투", "FT")}</td><td>{e.made}/{e.attempts}</td><td>{pct(e.raw, 1)}</td><td>{pct(e.league_mean, 1)}</td><td>{num(e.prior_strength, 1)}</td><td>{pct(e.adjusted, 1)}</td><td>{pp1(e.difference)}</td><td>{pct(e.weight_on_own, 0)}</td></tr>)}</tbody></table></div>

    <details className="fold"><summary>{tr(lang, "전문가용: 실제 입력값·계수·계산 전체", "Expert: every input, coefficient and step")}</summary>
      <p><b>z = β₀ + Σ βᵢ·zᵢ</b>, <b>zᵢ = (xᵢ − 평균ᵢ) / 표준편차ᵢ</b>, <b>p = 1 / (1 + e^(−z))</b></p>
      <ol className="steps">
        <li>{tr(lang, "결측값: 학습 자료 중앙값으로 대체(표의 '결측').", "Missing: replaced with the training median ('missing').")}</li>
        <li>{tr(lang, "극단값: 학습 자료 1~99 백분위로 자름(표의 '잘림').", "Extremes: clipped to the training 1st–99th percentile ('clipped').")}</li>
        <li>{tr(lang, "상호작용 9개: 처리된 두 값의 곱.", "Nine interactions: product of the two processed values.")}</li>
        <li>{tr(lang, `절편 β₀ = ${fixed(w.intercept, 6)}, z = ${fixed(w.logit, 6)}, 모형 원확률 = ${fixed(w.raw_probability, 8)}`, `Intercept β₀ = ${fixed(w.intercept, 6)}, z = ${fixed(w.logit, 6)}, raw probability = ${fixed(w.raw_probability, 8)}`)}</li>
        <li>{tr(lang, `사후 보정: 공개값 = max(시즌 ${pct(w.raw_probability, 2)}, 30일 ${pct(w.reproduction.tw30_raw, 2)}, 7일 ${pct(w.reproduction.tw7_published, 2)}) = ${pct(w.reproduction.chain_value, 2)} → 공개 ${pct(w.published_twS, 2)}`, `Post-processing: published = max(season ${pct(w.raw_probability, 2)}, 30-day ${pct(w.reproduction.tw30_raw, 2)}, 7-day ${pct(w.reproduction.tw7_published, 2)}) = ${pct(w.reproduction.chain_value, 2)} → ${pct(w.published_twS, 2)}`)}</li>
        <li>{tr(lang, `재현 확인: numpy 독립 계산과 운영 코드 차이 ${w.reproduction.abs_diff.toExponential(1)}`, `Reproduction: numpy re-implementation vs production differs by ${w.reproduction.abs_diff.toExponential(1)}`)}</li>
      </ol>
      <div className="tscroll"><table className="perf small"><thead><tr>{[tr(lang, "변수", "Feature"), tr(lang, "실제값", "Raw"), tr(lang, "처리값", "Prepared"), tr(lang, "평균", "Mean"), tr(lang, "표준편차", "SD"), "z", "β", "β·z"].map((t) => <th key={t}>{t}</th>)}</tr></thead>
        <tbody>{w.features.map((f) => <tr key={f.feature}><td>{f.feature}{f.missing ? tr(lang, " (결측)", " (missing)") : ""}{f.clipped ? tr(lang, " (잘림)", " (clipped)") : ""}</td><td>{f.raw == null ? "—" : fixed(f.raw, 4)}</td><td>{fixed(f.prepared, 4)}</td><td>{fixed(f.mean, 4)}</td><td>{fixed(f.scale, 4)}</td><td>{fixed(f.z, 3)}</td><td>{fixed(f.coef, 4)}</td><td>{fixed(f.term, 4)}</td></tr>)}</tbody></table></div>
      <p><a href="./data/lab/why.json" download>why.json</a> · <a href="#lab/download">{tr(lang, "재현용 파일", "Reproduction files")}</a></p>
    </details>
  </>;
}

/* ------------------------------------------------------------------ MODEL */
function ModelTab() {
  const lang = useLang();
  const P = useData<any>("downloads/model_params.json");
  const v = useData<any>("lab/v11-results.json");
  const sens = useData<any>("lab/sensitivity-results.json");
  const s = useData<Summary>("lab/audit-summary.json");
  const rows = P ? P.twS.columns.map((c: string, i: number) => ({ c, b: P.twS.coef[i] })).sort((a: any, b: any) => Math.abs(b.b) - Math.abs(a.b)) : [];
  return <>
    <p className="lead">{tr(lang, "운영 모형 v1.0은 2026-11-28에 고정했고 다시 학습하지 않습니다. 계수는 학습으로 추정한 값이며 사람이 정한 가중치가 아닙니다.", "Production model v1.0 was frozen on 2026-11-28 and is not refitted. Coefficients are estimated, not hand-set weights.")}</p>
    <ul className="facts">
      <li>{tr(lang, "모형: L2 정규화 로지스틱 회귀(시즌 내 투웨이·NBA 계약·30일·데뷔), 7일 투웨이만 LightGBM", "Model: L2-regularized logistic regression (season two-way, any contract, 30-day, debut); 7-day two-way is LightGBM")}</li>
      <li>{tr(lang, `입력 변수 ${P?.twS.features.length ?? 56}개 + 상호작용 ${P?.twS.interactions.length ?? 9}개 · 규제 강도 C = ${P ? num(P.twS.C, 3) : "—"}`, `${P?.twS.features.length ?? 56} inputs + ${P?.twS.interactions.length ?? 9} interactions · C = ${P ? num(P.twS.C, 3) : "—"}`)}</li>
      <li>{tr(lang, "학습: 2017-18~2025-26 G리그에서 NBA 계약이 없던 선수 전원의 주간 관측(성공·실패 모두)", "Training: weekly observations of every unsigned G League player 2017-18…2025-26 (successes and failures)")}</li>
      <li>{tr(lang, "투웨이 모집단: 그날 NBA 계약이 없고, NBA 출전 시즌 수 ≤ 3(서비스 연수 근사), 마감 전", "Two-way population: unsigned that day, ≤ 3 NBA seasons played (service-year proxy), before the deadline")}</li>
    </ul>
    {rows.length > 0 && <details className="fold"><summary>{tr(lang, "투웨이(시즌) 모형 계수 전체", "All season two-way coefficients")}</summary>
      <div className="tscroll"><table className="perf small"><thead><tr><th>{tr(lang, "열", "Column")}</th><th>β</th></tr></thead><tbody>
        <tr><td>(intercept)</td><td>{fixed(P.twS.intercept, 5)}</td></tr>
        {rows.map((r: any) => <tr key={r.c}><td>{r.c}</td><td>{fixed(r.b, 5)}</td></tr>)}</tbody></table></div></details>}
    <h3>{tr(lang, "v1.1 후보 비교 (운영 모형은 바꾸지 않음)", "v1.1 candidates (production unchanged)")}</h3>
    {v ? <V11 v={v} lang={lang} /> : <p className="note">{tr(lang, "후보 비교 결과 없음", "No candidate results")}</p>}
    <h3>{tr(lang, "이현중 확률의 민감도", "Sensitivity of Lee's probability")}</h3>
    {sens ? <div className="tscroll"><table className="perf"><thead><tr><th>{tr(lang, "가정", "Scenario")}</th><th>{tr(lang, "투웨이 확률", "Two-way")}</th><th>{tr(lang, "현재 대비", "vs current")}</th></tr></thead>
      <tbody>{sens.rows.map((r: any) => <tr key={r.key}><td>{lang === "ko" ? r.ko : r.en}</td><td>{pct(r.p, 1)}</td><td>{pp1(r.p - sens.base)}</td></tr>)}</tbody></table></div>
      : <p className="note">—</p>}
    {sens?.note_ko && <p className="note">{lang === "ko" ? sens.note_ko : sens.note_en}</p>}
    {s?.model_notes && <ul className="facts">{s.model_notes.map((n: any, i: number) => <li key={i}>{lang === "ko" ? n.ko : n.en}</li>)}</ul>}
  </>;
}

function V11({ v, lang }: { v: any; lang: Lang }) {
  const names: Record<string, [string, string]> = { C0: ["v1.0", "v1.0"], C1: ["계약 상태 수정", "Contract-state fix"], C2: ["계약 자격 개선", "Eligibility fix"], C3: ["미래 정보 차단", "Look-ahead removed"], C4: ["슈팅 변수 개선", "FT-rule shooting"], C5: ["전부 반영", "All changes"] };
  const t = v.targets.twS;
  return <>
    <div className="tscroll"><table className="perf"><thead><tr><th>{tr(lang, "후보", "Candidate")}</th><th>{tr(lang, "모집단(선수-시즌)", "Cohort (player-seasons)")}</th><th>{tr(lang, "자기 모집단 Brier", "Own Brier")}</th><th>BSS</th><th>{tr(lang, "공통 관측 Brier", "Common Brier")}</th><th>AUC</th><th>{tr(lang, "보정 기울기", "Slope")}</th><th>{tr(lang, "2025-26 진단", "2025-26 diag.")}</th><th>{tr(lang, "검토 대상", "Review")}</th></tr></thead>
      <tbody>{Object.keys(t.own).map((c) => {
        const o = t.own[c].dev_mean, m = t.common[c]?.dev_mean, d = t.common[c]?.["2025-26"], f = t.review_flags[c];
        return <tr key={c}><td>{c} {lang === "ko" ? names[c]?.[0] : names[c]?.[1]}</td><td>{t.cohort_player_seasons[c]?.toLocaleString()}</td><td>{fixed(o?.brier, 5)}</td><td>{pct(o?.bss, 1)}</td><td>{fixed(m?.brier, 5)}</td><td>{fixed(m?.auc, 3)}</td><td>{fixed(m?.cal_slope, 2)}</td><td>{fixed(d?.brier, 5)}</td><td>{c === "C0" ? "—" : f?.review_candidate ? tr(lang, "예", "Yes") : tr(lang, "아니오", "No")}</td></tr>;
      })}</tbody></table></div>
    <p className="note">{tr(lang, `개발 시즌 2021-22~2024-25 순차 검증 평균. 공통 관측 ${t.common_rows?.toLocaleString()}행 기준 비교. 2025-26은 v1.0 결과를 이미 본 시즌이라 독립 최종 테스트가 아닌 재사용 진단입니다. 사전 등록 기준(공통 Brier 2% 이상 개선·기울기 0.8~1.2·진단 시즌 악화 없음)을 넘어도 2026-27 실제 결과 확인 전에는 운영 모형을 바꾸지 않습니다.`, `Mean over 2021-22…2024-25 walk-forward. Common comparison on ${t.common_rows?.toLocaleString()} rows. 2025-26 is a reused diagnostic, not an independent test. Even a candidate passing the registered rule is not promoted before 2026-27 outcomes.`)}</p>
  </>;
}

/* ------------------------------------------------------------------ BACKTEST */
function BacktestTab() {
  const lang = useLang();
  const b = useData<Backtest>("lab/backtest.json");
  if (!b) return null;
  const s = b.similar;
  const d = b.twS.by_split;
  return <>
    <p className="lead">{tr(lang, "모형을 만들 때 보지 않은 시즌에 예측을 내보고 실제 결과와 비교했습니다.", "Predictions were made for seasons the model had not seen, then compared with what happened.")}</p>
    <div className="method-tiles">
      <div className="tile"><b>{pct(s.rate, 0)}</b><span>{tr(lang, `과거 ${pct(s.band[0], 0)}~${pct(s.band[1], 0)}로 예측된 선수 ${s.player_seasons}명 중 실제 투웨이 계약`, `Signed among ${s.player_seasons} players once predicted ${pct(s.band[0], 0)}–${pct(s.band[1], 0)}`)}</span></div>
      <div className="tile"><b>{pct(s.lo, 0)}–{pct(s.hi, 0)}</b><span>{tr(lang, "같은 비율의 95% 구간", "95% interval")}</span></div>
      <div className="tile"><b>{num(b.final_test.twS?.auc ?? null, 3)}</b><span>{tr(lang, "2025-26 AUC (1이면 완벽, 0.5면 무작위)", "2025-26 AUC (1 perfect, 0.5 random)")}</span></div>
      <div className="tile"><b>{pct(b.final_test.twS?.bss ?? null, 1)}</b><span>{tr(lang, "2025-26 기초율 대비 개선(BSS)", "2025-26 skill vs base rate (BSS)")}</span></div>
      <div className="tile"><b>{pct(d.final?.mean_pred, 1)}</b><span>{tr(lang, "2025-26 평균 예측", "2025-26 mean predicted")}</span></div>
      <div className="tile"><b>{pct(d.final?.obs, 1)}</b><span>{tr(lang, "2025-26 실제 계약률", "2025-26 observed")}</span></div>
    </div>
    <h3>{tr(lang, "이현중과 비슷한 확률이었던 과거 선수", "Past players given a similar probability")}</h3>
    <p>{tr(lang, `표본 밖 예측에서 확률이 ${pct(s.band[0], 1)}~${pct(s.band[1], 1)}(현재 공개값 ±5%p)였던 선수-시즌 ${s.player_seasons}개(시즌마다 첫 관측만) 중 ${s.signed}개가 그 시즌 투웨이 계약을 맺었습니다. 평균 예측 ${pct(s.mean_pred, 1)} 대 실제 ${pct(s.rate, 1)}.`, `Among ${s.player_seasons} out-of-sample player-seasons predicted ${pct(s.band[0], 1)}–${pct(s.band[1], 1)} (first observation each), ${s.signed} signed a two-way. Mean predicted ${pct(s.mean_pred, 1)} vs observed ${pct(s.rate, 1)}.`)}</p>
    <details className="fold"><summary>{tr(lang, "선수 목록(확률 높은 순 40명)", "Players (top 40 by probability)")}</summary>
      <div className="tscroll"><table className="perf small"><thead><tr><th>{tr(lang, "선수", "Player")}</th><th>{tr(lang, "시즌", "Season")}</th><th>{tr(lang, "관측일", "Date")}</th><th>{tr(lang, "예측", "Pred.")}</th><th>{tr(lang, "결과", "Outcome")}</th></tr></thead>
        <tbody>{s.examples.map((e, i) => <tr key={i}><td>{e.name}</td><td>{e.season}</td><td>{e.date}</td><td>{pct(e.p, 1)}</td><td>{e.signed ? tr(lang, "투웨이 계약", "Two-way") : tr(lang, "계약 없음", "No two-way")}</td></tr>)}</tbody></table></div></details>
    <h3>{tr(lang, "공개 확률(사후 보정 후)의 성능", "Performance of the published (post-processed) probability")}</h3>
    <p>{tr(lang, `공개값은 7일 ≤ 30일 ≤ 시즌 관계를 지키도록 높이는 보정을 거칩니다. 표본 밖 ${b.post_processing.rows.toLocaleString()}행 중 ${b.post_processing.rows_changed.toLocaleString()}행(${pct(b.post_processing.rows_changed / b.post_processing.rows, 0)})이 보정으로 올라갔고 최대 ${num(b.post_processing.max_change_pp, 1)}%p였습니다.`, `Published values are raised so that 7-day ≤ 30-day ≤ season. ${b.post_processing.rows_changed.toLocaleString()} of ${b.post_processing.rows.toLocaleString()} out-of-sample rows (${pct(b.post_processing.rows_changed / b.post_processing.rows, 0)}) were raised, by up to ${num(b.post_processing.max_change_pp, 1)} pp.`)}</p>
    <div className="tscroll"><table className="perf"><thead><tr><th>{tr(lang, "시즌", "Season")}</th><th>{tr(lang, "보정 전 Brier", "Raw Brier")}</th><th>{tr(lang, "공개값 Brier", "Published Brier")}</th><th>{tr(lang, "보정 전 BSS", "Raw BSS")}</th><th>{tr(lang, "공개값 BSS", "Published BSS")}</th><th>AUC</th><th>{tr(lang, "보정된 행", "Rows raised")}</th></tr></thead>
      <tbody>{b.post_processing.by_season.map((r) => <tr key={r.season}><td>{r.season}</td><td>{fixed(r.raw.brier, 4)}</td><td>{fixed(r.published.brier, 4)}</td><td>{pct(r.raw.bss, 1)}</td><td>{pct(r.published.bss, 1)}</td><td>{fixed(r.raw.auc, 3)} → {fixed(r.published.auc, 3)}</td><td>{r.rows_changed.toLocaleString()}</td></tr>)}</tbody></table></div>
    <p className="note">{tr(lang, "Brier 점수는 0에 가까울수록 좋습니다. BSS는 '모든 선수에게 과거 평균 계약률을 주는 방식'보다 얼마나 나은지(0% 이상이면 더 나음)입니다.", "Brier: lower is better. BSS: improvement over giving everyone the historical average rate (above 0% is better).")}</p>
  </>;
}

/* ------------------------------------------------------------------ CALIBRATION */
function CalibrationTab() {
  const lang = useLang();
  const b = useData<Backtest>("lab/backtest.json");
  const [which, setWhich] = useState<"raw" | "pub" | "any">("raw");
  if (!b) return null;
  const bins = which === "raw" ? b.twS.calibration : which === "pub" ? b.post_processing.calibration_published : b.anyS.calibration;
  const color = which === "any" ? C.any : C.tw;
  const option = {
    animation: false,
    grid: { left: 54, right: 20, top: 16, bottom: 44 },
    xAxis: { type: "value", min: 0, max: 70, name: tr(lang, "평균 예측 확률", "Mean predicted"), nameLocation: "middle", nameGap: 30, axisLabel: { formatter: "{value}%" }, splitLine: { lineStyle: { color: C.grid } } },
    yAxis: { type: "value", min: 0, max: 70, name: tr(lang, "실제 계약률", "Observed"), axisLabel: { formatter: "{value}%" }, splitLine: { lineStyle: { color: C.grid } } },
    tooltip: { trigger: "item", formatter: (p: any) => p.seriesIndex === 2 ? `${bins[p.dataIndex].band}<br>${tr(lang, "예측", "pred")} ${p.value[0].toFixed(1)}% · ${tr(lang, "실제", "obs")} ${p.value[1].toFixed(1)}%<br>${bins[p.dataIndex].player_seasons} ${tr(lang, "선수-시즌", "player-seasons")} · ${bins[p.dataIndex].rows.toLocaleString()} ${tr(lang, "행", "rows")}` : "" },
    series: [
      { type: "line", data: [[0, 0], [70, 70]], symbol: "none", silent: true, lineStyle: { color: C.muted, type: "dashed", width: 1 } },
      { type: "custom", silent: true, data: bins.map((x) => [100 * x.pred, 100 * x.obs_lo, 100 * x.obs_hi]),
        renderItem: (_: any, api: any) => { const x = api.coord([api.value(0), api.value(1)]); const y = api.coord([api.value(0), api.value(2)]); return { type: "line", shape: { x1: x[0], y1: x[1], x2: y[0], y2: y[1] }, style: { stroke: color, lineWidth: 2, opacity: 0.5 } }; } },
      { type: "scatter", data: bins.map((x) => [100 * x.pred, 100 * x.obs]), symbolSize: 11, itemStyle: { color, borderColor: "#fff", borderWidth: 2 } },
    ],
  };
  return <>
    <p className="lead">{tr(lang, "10%라고 예측한 선수들은 실제로 10% 정도 계약했을까? 점이 점선 위에 있으면 예측이 맞은 것, 위로 벗어나면 과소 예측, 아래면 과대 예측입니다.", "Did players predicted at 10% sign about 10% of the time? On the dashed line = right; above = under-predicted; below = over-predicted.")}</p>
    <div className="seg" role="group">
      <button aria-pressed={which === "raw"} onClick={() => setWhich("raw")}>{tr(lang, "투웨이(보정 전)", "Two-way (raw)")}</button>
      <button aria-pressed={which === "pub"} onClick={() => setWhich("pub")}>{tr(lang, "투웨이(공개값)", "Two-way (published)")}</button>
      <button aria-pressed={which === "any"} onClick={() => setWhich("any")}>{tr(lang, "NBA 계약", "Any contract")}</button>
    </div>
    <Chart option={option} height={340} label={tr(lang, "예측 확률과 실제 계약률", "Predicted versus observed")} />
    <p className="note">{tr(lang, "세로선은 선수-시즌 단위 군집 부트스트랩 95% 구간(같은 선수를 매주 반복 관측하므로 행 수보다 실제 정보가 적습니다). 표본: 2021-22~2024-25 순차 검증 + 2025-26 최종 테스트(모두 표본 밖 예측).", "Vertical lines: 95% player-season cluster-bootstrap intervals (weekly repeated observations carry less information than the row count suggests). Sample: walk-forward 2021-22…2024-25 + 2025-26 final test (all out-of-sample).")}</p>
    <div className="tscroll"><table className="perf"><thead><tr><th>{tr(lang, "예측 구간", "Band")}</th><th>{tr(lang, "평균 예측", "Predicted")}</th><th>{tr(lang, "실제(행 기준)", "Observed (rows)")}</th><th>95%</th><th>{tr(lang, "행", "Rows")}</th><th>{tr(lang, "선수", "Players")}</th><th>{tr(lang, "선수-시즌", "Player-seasons")}</th><th>{tr(lang, "판정", "Verdict")}</th></tr></thead>
      <tbody>{bins.map((x) => { const v = x.obs_hi < x.pred ? tr(lang, "과대 예측", "Over") : x.obs_lo > x.pred ? tr(lang, "과소 예측", "Under") : tr(lang, "구간 안", "Within"); return <tr key={x.band}><td>{x.band}</td><td>{pct(x.pred, 1)}</td><td>{pct(x.obs, 1)}</td><td>{pct(x.obs_lo, 1)}–{pct(x.obs_hi, 1)}</td><td>{x.rows.toLocaleString()}</td><td>{x.players}</td><td>{x.player_seasons}</td><td>{v}</td></tr>; })}</tbody></table></div>
  </>;
}

/* ------------------------------------------------------------------ SIMULATOR */
const SIM_FIELDS: { k: string; ko: string; en: string }[] = [
  { k: "MIN", ko: "출전 시간(분)", en: "Minutes" }, { k: "FG2M", ko: "2점슛 성공", en: "2PM" }, { k: "FG2A", ko: "2점슛 시도", en: "2PA" },
  { k: "FG3M", ko: "3점슛 성공", en: "3PM" }, { k: "FG3A", ko: "3점슛 시도", en: "3PA" }, { k: "FTM", ko: "자유투 성공", en: "FTM" }, { k: "FTA", ko: "자유투 시도", en: "FTA" },
  { k: "FT_PTS", ko: "자유투 득점", en: "FT points" },
  { k: "OREB", ko: "공격 리바운드", en: "Off. reb" }, { k: "DREB", ko: "수비 리바운드", en: "Def. reb" }, { k: "AST", ko: "어시스트", en: "Assists" },
  { k: "STL", ko: "스틸", en: "Steals" }, { k: "BLK", ko: "블록", en: "Blocks" }, { k: "TOV", ko: "턴오버", en: "Turnovers" }, { k: "PF", ko: "파울", en: "Fouls" },
];

function SimulatorTab({ latest }: { latest: Latest | null }) {
  const lang = useLang();
  const ctx = useData<any>("lab/sim-context.json");
  const gate = useData<any>("lab/sim-gate.json");
  const [box, setBox] = useState<Record<string, number>>({ MIN: 32, FG2M: 2, FG2A: 4, FG3M: 3, FG3A: 7, FTM: 1, FTA: 1, FT_PTS: 1, OREB: 1, DREB: 5, AST: 3, STL: 1, BLK: 1, TOV: 1, PF: 3 });
  const [win, setWin] = useState<"exp" | "W" | "L">("exp");
  const res = useMemo(() => {
    if (!ctx || !gate?.ok) return null;
    const ng = ctx.next_game;
    const gameDate = ng?.date ? new Date(ng.date).toLocaleDateString("en-CA", { timeZone: "America/New_York" }) : ctx.latest_landmark;
    const L = addDays(gameDate, 1);
    const t = ctx.team_assumption;
    const FGM = box.FG2M + box.FG3M, FGA = box.FG2A + box.FG3A;
    const g = { GAME_DATE: gameDate, MIN: box.MIN, FGM, FGA, FG3M: box.FG3M, FG3A: box.FG3A, FTM: box.FTM, FTA: box.FTA, OREB: box.OREB, DREB: box.DREB, REB: box.OREB + box.DREB,
      AST: box.AST, STL: box.STL, BLK: box.BLK, TOV: box.TOV, PF: box.PF, PTS: 2 * box.FG2M + 3 * box.FG3M + box.FT_PTS, PLUS_MINUS: 0,
      TEAM_MIN: t.TEAM_MIN, T_FGA: t.T_FGA, T_FTA: t.T_FTA, T_TOV: t.T_TOV, T_OREB: t.T_OREB, T_DREB: t.T_DREB, OPP_OREB: t.OPP_OREB, OPP_DREB: t.OPP_DREB, T_FGM: t.T_FGM,
      WIN: win === "W" ? 1 : win === "L" ? 0 : ctx.team_win_pct };
    const now = simFeatures(ctx, ctx.games, ctx.latest_landmark);
    const after = simFeatures(ctx, [...ctx.games, g], L);
    const p0 = Math.max(simPredict(ctx.params.twS, now).p, simPredict(ctx.params.tw30, now).p, latest?.lee?.tw7 ?? 0);
    const pS = simPredict(ctx.params.twS, after).p, p30 = simPredict(ctx.params.tw30, after).p;
    const idle = simFeatures(ctx, ctx.games, L);
    const pIdle = simPredict(ctx.params.twS, idle).p, pIdle30 = simPredict(ctx.params.tw30, idle).p;
    return { gameDate, L, p0, pS, p30, pIdle, pts: g.PTS, bound: p30 > pS || pIdle30 > pIdle };
  }, [ctx, gate, box, win, latest]);
  if (!gate) return null;
  if (!gate.ok) return <p className="pending-box">{tr(lang, "현재 공개 확률을 정확히 재현하지 못해 시뮬레이터를 공개하지 않습니다.", "The simulator is withheld because it does not exactly reproduce the published probability.")}</p>;
  const invalid = box.FG2M > box.FG2A || box.FG3M > box.FG3A || box.FTM > box.FTA || box.MIN <= 0 || box.MIN > 53;
  return <>
    <p className="lead">{tr(lang, "다음 경기 기록을 가정해 넣으면, 실제 운영 모형(v1.0)으로 시즌 누적·최근 5경기·슈팅 보정 변수를 모두 다시 계산합니다. 실제 예측이 아닌 '조건부 가정' 결과입니다.", "Enter a hypothetical next-game line: the actual v1.0 model recomputes every cumulative, last-5 and shooting-adjusted input. A conditional what-if, not a forecast.")}</p>
    <p className="note">{tr(lang, `재현 검증: 이번 시즌 ${gate.days_checked}일치 공개값을 브라우저 계산으로 다시 만들어 최대 오차 ${Number(gate.max_probability_abs_diff).toExponential(1)}. 오늘 입력 그대로면 ${pct(gate.recomputed, 2)} = 공개 ${pct(gate.published, 2)}.`, `Gate: recomputed ${gate.days_checked} published days in the browser code, max error ${Number(gate.max_probability_abs_diff).toExponential(1)}. Unchanged inputs give ${pct(gate.recomputed, 2)} = published ${pct(gate.published, 2)}.`)}</p>
    <div className="sim-grid">
      {SIM_FIELDS.map((f) => <label key={f.k}><span>{lang === "ko" ? f.ko : f.en}</span>
        <input type="number" inputMode="numeric" min={0} max={f.k === "MIN" ? 53 : 60} value={box[f.k]} onChange={(e) => setBox({ ...box, [f.k]: Math.max(0, Number(e.target.value) || 0) })} /></label>)}
      <label><span>{tr(lang, "경기 결과", "Result")}</span><select value={win} onChange={(e) => setWin(e.target.value as any)}>
        <option value="exp">{tr(lang, "가정 없음(팀 승률 반영)", "No assumption (team win %)")}</option><option value="W">{tr(lang, "승", "Win")}</option><option value="L">{tr(lang, "패", "Loss")}</option></select></label>
    </div>
    {invalid ? <p className="pending-box">{tr(lang, "성공 수가 시도 수보다 많거나 출전 시간이 범위를 벗어났습니다.", "Made exceeds attempts, or minutes are out of range.")}</p> : res && <div className="sim-out">
      <div><span>{tr(lang, "현재 공개값", "Published now")}</span><b>{pct(res.p0, 1)}</b></div>
      <div><span>{tr(lang, `가정 경기 후 (${res.pts}득점)`, `After the what-if game (${res.pts} pts)`)}</span><b>{res.bound ? "—" : pct(res.pS, 1)}</b></div>
      <div><span>{tr(lang, "변화", "Change")}</span><b>{res.bound ? "—" : pp1(res.pS - res.p0)}</b></div>
    </div>}
    {!invalid && res && !res.bound && <p className="note">{tr(lang, `경기를 뛰지 않고 날짜만 ${fmtDate(res.L, lang)}로 지나면 ${pct(res.pIdle, 1)}입니다. 경기 기록 자체의 효과는 ${pp1(res.pS - res.pIdle)}.`, `With no game and only the date moving to ${fmtDate(res.L, lang)}: ${pct(res.pIdle, 1)}. Effect of the game line itself: ${pp1(res.pS - res.pIdle)}.`)}</p>}
    {res?.bound && <p className="pending-box">{tr(lang, "이 가정에서는 30일 확률이 시즌 확률보다 커져 사후 보정이 작동합니다. 7일 확률(LightGBM)은 브라우저에서 다시 계산할 수 없어 공개값을 정확히 재현할 수 없으므로 표시하지 않습니다.", "Here the 30-day value exceeds the season value, so post-processing binds; the 7-day LightGBM value cannot be recomputed in the browser, so no number is shown.")}</p>}
    <details className="fold"><summary>{tr(lang, "적용한 가정", "Assumptions")}</summary>
      <ul className="facts">
        <li>{tr(lang, `경기일 ${res?.gameDate ?? "—"}(다음 일정), 관측일은 그 다음 날 ${res?.L ?? "—"}. 나이·마감까지 남은 날 등 날짜 변수도 함께 이동.`, `Game date ${res?.gameDate ?? "—"} (next scheduled), landmark the next day ${res?.L ?? "—"}; age and calendar inputs advance.`)}</li>
        <li>{tr(lang, "팀·상대 기록(팀 출전시간·야투 시도·리바운드 등)은 이번 시즌 립시티 리믹스 경기 평균으로 둠. 사용률·리바운드 점유율·어시스트 비율 계산에 쓰입니다.", "Team and opponent totals = Rip City Remix season averages so far (used for usage, rebound and assist rates).")}</li>
        <li>{tr(lang, "득실 마진(+/−)은 0으로 둠. 투웨이 공석 수·계약 상태 등 시장 변수는 최신 기준일 그대로.", "Plus-minus set to 0; open two-way slots and other market inputs stay at the latest date.")}</li>
        <li>{tr(lang, "G리그는 자유투를 한 번만 던지고 그 한 번이 2점·3점이 될 수 있어 '자유투 득점'을 따로 입력합니다.", "The G League shoots a single free throw worth up to 3 points, so free-throw points are entered separately.")}</li>
      </ul></details>
  </>;
}

/* ------------------------------------------------------------------ DOWNLOAD */
const FILES: { f: string; ko: string; en: string }[] = [
  { f: "downloads/reproduce.py", ko: "예측 재현 Python 코드(numpy만 사용)", en: "Python reproduction script (numpy only)" },
  { f: "downloads/model_params.json", ko: "운영 모형 v1.0 전체 파라미터(중앙값·자르기 범위·표준화·계수·절편)", en: "All v1.0 parameters (medians, clip bounds, scaler, coefficients, intercepts)" },
  { f: "downloads/lee_latest_input.json", ko: "이현중 최신 예측 입력값", en: "Lee's latest model inputs" },
  { f: "downloads/model_coefficients.csv", ko: "회귀계수 표(CSV)", en: "Coefficient table (CSV)" },
  { f: "downloads/lee_feature_snapshots.csv", ko: "이현중 날짜별 예측 변수", en: "Lee's feature snapshots by date" },
  { f: "downloads/published_predictions.csv", ko: "과거 공개 예측값 전체(추가만 하는 기록)", en: "Every published prediction (append-only log)" },
  { f: "downloads/population_by_season.csv", ko: "시즌별 모집단 통계", en: "Population by season" },
  { f: "downloads/new_contract_events.csv", ko: "신규 계약 사건(선수 ID·날짜·종류)", en: "New-contract events (player ID, date, type)" },
  { f: "downloads/final_test.json", ko: "최종 테스트(2025-26) 결과", en: "Final test (2025-26)" },
  { f: "downloads/dev_summary.csv", ko: "순차 검증(2021-22~2024-25) 후보 모형 비교", en: "Walk-forward candidate comparison" },
  { f: "lab/backtest.json", ko: "보정 도표·사후 보정 성능·비슷한 확률 선수", en: "Calibration, post-processing, similar players" },
  { f: "lab/why.json", ko: "현재 확률 계산 과정 전체", en: "Full calculation of the current probability" },
  { f: "lab/audit-summary.json", ko: "데이터 감사 요약", en: "Data audit summary" },
];
function DownloadTab() {
  const lang = useLang();
  return <>
    <p className="lead">{tr(lang, "같은 입력으로 같은 결과가 나오는지 직접 확인할 수 있습니다. 원천 경기 기록은 NBA·G리그 이용 조건상 재배포하지 않고, 수집 코드와 가공 방식, 파생 통계를 공개합니다.", "Check that the same inputs give the same result. Raw league box scores are not redistributed (NBA / G League terms); collection code, processing and derived statistics are published.")}</p>
    <pre className="code">python reproduce.py model_params.json lee_latest_input.json</pre>
    <ul className="dl">{FILES.map((x) => <li key={x.f}><a href={`./data/${x.f}`} download>{x.f.split("/").pop()}</a><span>{lang === "ko" ? x.ko : x.en}</span></li>)}</ul>
    <p className="note"><a href="https://github.com/raspos/lee_watch" target="_blank" rel="noreferrer">GitHub: raspos/lee_watch</a> · {tr(lang, "수집·가공 코드는 pipeline/, 감사 코드는 pipeline/validation/", "collection code in pipeline/, audit code in pipeline/validation/")}</p>
  </>;
}

/* ------------------------------------------------------------------ CHANGELOG */
function ChangelogTab() {
  const lang = useLang();
  const s = useData<Summary>("lab/audit-summary.json");
  return <>
    <p className="lead">{tr(lang, "발견한 오류와 정정, 모형 변경을 모두 남깁니다. 과거 공개 예측값은 고치지 않고 영구 보존합니다.", "Every error found, correction and model change. Past published predictions are never revised.")}</p>
    {s?.corrections?.map((c: any, i: number) => <div className="corr" key={i}><b>{c.date} · {lang === "ko" ? c.title_ko : c.title_en}</b><p>{lang === "ko" ? c.body_ko : c.body_en}</p><span className={`badge b-${c.status}`}>{lang === "ko" ? c.status_ko : c.status_en}</span></div>)}
    <p className="note"><a href="https://github.com/raspos/lee_watch/blob/main/docs/changelog.md" target="_blank" rel="noreferrer">docs/changelog.md</a> · <a href="https://github.com/raspos/lee_watch/blob/main/docs/datalab-protocol.md" target="_blank" rel="noreferrer">{tr(lang, "사전 등록 프로토콜", "Pre-registered protocol")}</a></p>
  </>;
}
