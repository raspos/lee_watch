import { useContext, useEffect, useMemo, useState } from "react";
import { LangCtx, Lang, tr, useData, useLang, pct, pp, num, rate3, fmtDate, Face, Photo, PhotoImg, PhotoCredit, GL_HEAD } from "./lib";
import type { Latest, Game, ProbFile, Board, Comps, Rosters, Profile, Report, RateRow } from "./types";
import Chart, { C } from "./components/Chart";
import Court from "./components/Court";

type Photos = { items: Photo[]; missing_eras: { era: string; note_ko: string }[] };

export default function App() {
  const [lang, setLang] = useState<Lang>(() => (localStorage.getItem("lw-lang") as Lang) || (navigator.language.startsWith("ko") ? "ko" : "en"));
  useEffect(() => { localStorage.setItem("lw-lang", lang); document.documentElement.lang = lang; }, [lang]);
  const latest = useData<Latest>("latest.json");
  const games = useData<{ games: Game[] }>("lee-games.json");
  const prob = useData<ProbFile>("lee-probability.json");
  const board = useData<Board>("callup-board.json");
  const comps = useData<Comps>("comparable-players.json");
  const rosters = useData<Rosters>("nba-rosters.json");
  const profile = useData<Profile>("lee-profile.json");
  const report = useData<Report>("model-report.json");
  const photos = useData<Photos>("photos.json");
  const ph = (id: string) => photos?.items.find((p) => p.id === id || p.id.includes(id));
  const nat = photos?.items.filter((p) => p.era === "national") || [];
  return (
    <LangCtx.Provider value={{ lang, setLang }}>
      <TopBar />
      <Hero latest={latest} head={ph("gleague-headshot")} />
      <main>
        <Trend latest={latest} prob={prob} games={games?.games || []} />
        <DataLab latest={latest} report={report} />
        <LastNext latest={latest} games={games?.games || []} />
        <Journey games={games?.games || []} banner={nat[0]} />
        <Compete profile={profile} latest={latest} photo={nat[5]} />
        <WhoMadeIt comps={comps} photo={nat[9]} />
        <CallupBoard board={board} />
        <OpenDoors rosters={rosters} />
        <LongRoad profile={profile} photos={photos} />
        <Formula report={report} photo={nat[3]} />
        <Method report={report} latest={latest} photos={photos} />
      </main>
      <Footer latest={latest} />
    </LangCtx.Provider>
  );
}

/* ------------------------------------------------------------------ top bar */
function TopBar() {
  const { lang, setLang } = useContext(LangCtx);
  return (
    <header className="topbar">
      <a href="#top" className="brand" onClick={() => window.scrollTo({ top: 0 })}>
        <span className="brand-ko">이현중 WATCH</span><span className="brand-en">ROAD TO THE NBA</span>
      </a>
      <nav className="topnav">
        <a href="#journey">{tr(lang, "도전일기", "Journey")}</a>
        <a href="#board">{tr(lang, "후보 순위", "Board")}</a>
        <a href="#doors">{tr(lang, "계약시장", "Market")}</a>
        <a href="#data-lab">{tr(lang, "검증센터", "Data lab")}</a>
        <a href="#method">{tr(lang, "방법론", "Method")}</a>
      </nav>
      <div className="lang">
        <button aria-pressed={lang === "ko"} onClick={() => setLang("ko")}>KO</button>
        <button aria-pressed={lang === "en"} onClick={() => setLang("en")}>EN</button>
      </div>
    </header>
  );
}

/* ------------------------------------------------------------------ hero */
function Hero({ latest, head }: { latest: Latest | null; head?: Photo }) {
  const lang = useLang();
  const l = latest?.lee;
  const validated = latest?.model.status === "validated";
  const delta = l && l.prev_twS !== null && l.twS !== null ? l.twS - l.prev_twS : null;
  return (
    <section className="hero" id="top">
      <div className="hero-photo">
        <img src={head?.files["1600"] || GL_HEAD(1631253)} alt={tr(lang, "이현중 립시티 리믹스 공식 프로필 사진", "Hyunjung Lee official Rip City Remix headshot")} fetchPriority="high" />
      </div>
      <div className="hero-copy">
        <p className="kicker">DataBrew SPORTS · WATCH</p>
        <ol className="phases" aria-label={tr(lang, "도전 단계", "Phases")}>
          {["THE CHASE", "THE CALL", "THE DEBUT", "THE NEXT STEP"].map((ph, i) => (
            <li key={ph} className={latest?.phase === ph ? "on" : ""}><span>{i + 1}</span>{ph}</li>
          ))}
        </ol>
        <h1><span className="h1-ko">이현중 WATCH</span><span className="h1-en">ROAD TO THE NBA</span></h1>
        <p className="tagline">{tr(lang, "NBA까지, 한 경기씩.", "One game at a time, to the NBA.")}</p>
        <div className="scoreboard">
          <div className="sb-label">{tr(lang, "이번 시즌 투웨이 계약 확률", "Two-way contract probability this season")}</div>
          {validated && l?.twS != null ? (
            <>
              <div className="sb-number">{(l.twS * 100).toFixed(1)}<span>%</span></div>
              <div className="sb-meta">
                <span className={delta == null ? "" : delta >= 0 ? "up" : "down"}>
                  {delta == null ? "—" : `${delta >= 0 ? "▲" : "▼"} ${Math.abs(delta * 100).toFixed(1)}%p`}
                  <small> {tr(lang, "직전 대비", "vs previous")}</small>
                </span>
                <span>{tr(lang, "90% 구간", "90% range")} {pct(l.twS_lo)}–{pct(l.twS_hi)}</span>
                <span>{tr(lang, `계약 후보 ${l.n_tw}명 중 ${l.rank_tw}위`, `#${l.rank_tw} of ${l.n_tw} candidates`)}</span>
              </div>
            </>
          ) : (
            <div className="sb-pending">{tr(lang, "모형 검증 중", "Model under validation")}</div>
          )}
          <div className="sb-sub">
            <div><b>{validated ? pct(l?.anyS) : "—"}</b><span>{tr(lang, "NBA 계약(모든 형태)", "Any NBA contract")}</span></div>
            <div><b>{validated ? pct(l?.debutS) : "—"}</b><span>{tr(lang, "NBA 데뷔 출전(참고치)", "NBA debut (indicative)")}</span></div>
            <div><b>{validated ? pct(l?.tw30, 1) : "—"}</b><span>{tr(lang, "30일 내 투웨이", "Two-way in 30 days")}</span></div>
          </div>
          <p className="note inv">{tr(lang, "통계 모형 추정치 · 데이터 독립 검증 미완료", "Model estimate · independent data audit pending")} · <a href="#data-lab">{tr(lang, "계산 근거와 검증 결과", "How we calculate and validate")}</a></p>
          <div className="sb-foot">
            {tr(lang, "최신 경기", "Latest game")} {fmtDate(latest?.last_game, lang)} · {tr(lang, "기준일", "As of")} {fmtDate(latest?.data_date, lang)} · MODEL {latest?.model.version}
          </div>
        </div>
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ trend */
function Trend({ latest, prob, games }: { latest: Latest | null; prob: ProbFile | null; games: Game[] }) {
  const lang = useLang();
  const validated = latest?.model.status === "validated";
  const option = useMemo(() => {
    if (!prob) return null;
    const h = prob.history.filter((x) => x.twS != null);
    const dates = h.map((x) => x.date);
    const gameDates = new Set(games.map((g) => g.date.slice(0, 10)));
    return {
      animation: false,
      grid: { left: 44, right: 16, top: 28, bottom: 36 },
      tooltip: {
        trigger: "axis", backgroundColor: "#141414", borderWidth: 0, textStyle: { color: "#f6f2e9", fontFamily: "Pretendard Variable" },
        formatter: (ps: any[]) => {
          const i = ps[0].dataIndex; const x = h[i];
          const g = games.find((gg) => gg.date.slice(0, 10) === dates[i - 1] || gg.date.slice(0, 10) === dates[i]);
          return `<b>${fmtDate(x.date, lang, true)}</b><br/>${tr(lang, "투웨이", "Two-way")} <b>${pct(x.twS, 1)}</b> <span style="opacity:.7">(${pct(x.lo)}–${pct(x.hi)})</span><br/>${tr(lang, "NBA 계약", "NBA contract")} <b>${pct(x.anyS, 1)}</b><br/><span style="opacity:.7">${x.type === "live" ? tr(lang, "공개 예측", "Published") : tr(lang, "출시 전 재현값", "Reconstructed")}</span>${g && gameDates.has(dates[i - 1] || "") ? "" : ""}`;
        },
      },
      xAxis: { type: "category", data: dates, boundaryGap: false, axisLine: { lineStyle: { color: C.grid } }, axisTick: { show: false },
        axisLabel: { color: C.muted, formatter: (v: string) => fmtDate(v, lang), hideOverlap: true } },
      yAxis: { type: "value", min: 0, max: (v: any) => Math.min(1, Math.ceil((v.max + 0.05) * 10) / 10), splitNumber: 4,
        axisLabel: { color: C.muted, formatter: (v: number) => `${Math.round(v * 100)}%` }, splitLine: { lineStyle: { color: C.grid } } },
      series: [
        { type: "line", data: h.map((x) => x.lo), stack: "band", lineStyle: { opacity: 0 }, symbol: "none", silent: true },
        { type: "line", data: h.map((x) => (x.hi != null && x.lo != null ? x.hi - x.lo : null)), stack: "band", lineStyle: { opacity: 0 }, symbol: "none", areaStyle: { color: "rgba(217,72,15,0.14)" }, silent: true },
        { name: tr(lang, "투웨이 계약", "Two-way"), type: "line", data: h.map((x) => x.twS), color: C.tw, lineStyle: { width: 2.5 }, symbol: "circle", symbolSize: (_: any, p: any) => (gameDates.has(dates[p.dataIndex - 1] || "") ? 8 : 0), showSymbol: true,
          endLabel: { show: true, formatter: tr(lang, "투웨이", "Two-way"), color: C.ink, fontWeight: 600 },
          markLine: { symbol: "none", silent: true, lineStyle: { color: C.muted, type: "dashed" }, label: { color: C.ink2, fontSize: 11, formatter: "{b}" },
            data: prob.events.filter((e) => dates.includes(e.date.slice(0, 10))).slice(0, 3).map((e) => ({ xAxis: e.date.slice(0, 10), name: lang === "ko" ? e.ko : e.en })) } },
        { name: tr(lang, "NBA 계약", "NBA contract"), type: "line", data: h.map((x) => x.anyS), color: C.any, lineStyle: { width: 2 }, symbol: "none",
          endLabel: { show: true, formatter: tr(lang, "NBA 계약", "NBA deal"), color: C.ink, fontWeight: 600 } },
      ],
    };
  }, [prob, games, lang]);
  return (
    <section className="sec light" id="trend">
      <div className="wrap">
        <h2 className="sec-title"><span>THE ODDS</span>{tr(lang, "확률의 역사", "Probability history")}</h2>
        {validated && option ? (
          <>
            <div className="legend-row">
              <span><i className="sw" style={{ background: C.tw }} />{tr(lang, "투웨이 계약 확률", "Two-way probability")}</span>
              <span><i className="sw band" />{tr(lang, "90% 구간", "90% range")}</span>
              <span><i className="sw" style={{ background: C.any }} />{tr(lang, "NBA 계약(모든 형태)", "Any NBA contract")}</span>
              <span><i className="dotmk" />{tr(lang, "경기 다음 날", "Day after a game")}</span>
            </div>
            <Chart option={option} height={300} label={tr(lang, "이현중 계약 확률 추이", "Lee contract probability trend")} />
            <p className="note">
              {prob?.launch
                ? tr(lang, `${fmtDate(prob.launch, lang, true)} 이전 값은 출시 전 과거 데이터로 재현한 값이고, 이후 값은 공개 당시 예측값입니다.`,
                    `Values before ${fmtDate(prob.launch, lang, true)} are reconstructed from past data; later values are as published.`)
                : tr(lang, "출시 전 값은 과거 데이터로 재현한 값입니다.", "Pre-launch values are reconstructed from past data.")}
            </p>
          </>
        ) : <Pending />}
      </div>
    </section>
  );
}

type AuditReport = {
  audit_version: string; independent: boolean; source: string;
  external_lee_check?: { checked_on: string; through: string; source: string; official_source: string; matched_fields: number; total_fields: number; rows: { date: string; differences: { field: string; official: number; external: number }[] }[] };
  checks: {
    duplicate_player_games: number; official_callups: number; callups_found_in_movement_feed: number;
    callups_at_risk_day_before_share: number; callups_at_risk_by_type: Record<string, number>;
    random_sample_match_rate: number; leak_last_game_on_or_after_landmark: number;
    lee_vs_official: { season: string; type: string; match?: boolean; official?: Record<string, number>; rebuilt?: Record<string, number> }[];
    random_sample_vs_official: { player_id: number; season: string; rebuilt: number[]; official: number[] | null; match: boolean }[];
  };
};
type Explanation = {
  data_date: string; model_version: string; status: string; intercept: number; reference_probability: number;
  logit: number; raw_probability: number; published_probability: number; consistency_adjustment: number;
  groups: { key: string; ko: string; en: string; logit: number }[];
  features: { feature: string; raw: number | null; prepared: number; training_mean: number; training_scale: number; standardized: number; coefficient: number; logit_contribution: number }[];
};

function DataLab({ latest, report }: { latest: Latest | null; report: Report | null }) {
  const lang = useLang();
  const audit = useData<AuditReport>("audit-report.json");
  const exp = useData<Explanation>("why-probability.json");
  const p = latest?.lee?.twS;
  const x = exp?.status === "available" && exp.data_date === latest?.data_date &&
    exp.model_version === latest?.model.version && p != null &&
    Math.abs(exp.published_probability - p) < 0.0001 ? exp : null;
  const fin = report?.final?.targets.twS;
  const bins = fin?.calibration || [];
  const c = audit?.checks;
  const match = c?.random_sample_vs_official.filter(a => a.match).length;
  const option = bins.length ? {
    animation: false,
    grid: { left: 54, right: 20, top: 16, bottom: 40 },
    xAxis: { type: "value", min: 0, max: 100, axisLabel: { formatter: "{value}%" }, name: tr(lang, "평균 예측 확률", "Predicted"), nameLocation: "middle", nameGap: 28 },
    yAxis: { type: "value", min: 0, max: 100, axisLabel: { formatter: "{value}%" }, name: tr(lang, "실제 계약률", "Observed") },
    tooltip: { trigger: "item", formatter: (v: any) => v.seriesIndex === 1 ? `${v.value[0].toFixed(1)}% → ${v.value[1].toFixed(1)}% · n=${v.value[2]}` : "" },
    series: [
      { type: "line", data: [[0,0],[100,100]], symbol: "none", silent: true, lineStyle: { color: C.muted, type: "dashed" } },
      { type: "scatter", data: bins.map(b => [100*b.pred,100*b.obs,b.n]), symbolSize: 10, itemStyle: { color: C.tw } },
    ],
  } : null;
  return <section className="sec ivory" id="data-lab"><div className="wrap">
    <h2 className="sec-title"><span>DATA LAB</span>{tr(lang, "이 숫자를 믿을 수 있을까?", "Can we trust this number?")}</h2>
    <p className="lead">{tr(lang, "현재 수치는 v1.0 운영 모형의 추정치입니다. 과거 성능 검증과 원자료의 독립 검증은 별개입니다.", "The current estimate comes from the v1.0 production model. Historical model testing and independent source verification are separate.")}</p>
    <div className="two">
      <div>
        <h3>{tr(lang, "왜 지금 이 확률인가", "Why this probability?")}</h3>
        <p>{tr(lang, "과거 미계약 G리그 선수들의 경기력·경력·계약시장 자료를 학습한 L2 로지스틱 회귀 모형입니다. 슈팅 성공률은 시도량을 반영해 보정합니다.", "L2 logistic regression learned from the performance, experience and contract market of previously unsigned G League players. Shooting rates are adjusted for attempts.")}</p>
        <p><b>z = β₀ + Σ βᵢxᵢ</b> · <b>p = 1 / (1 + exp(−z))</b></p>
        <p className="note">{tr(lang, "x는 결측값 대체·범위 제한·상호작용 생성 후 표준화한 입력값입니다. 계수는 학습에서 추정되며 임의 가중치가 아닙니다.", "Inputs are imputed, clipped, expanded with interactions and standardized. Coefficients are learned, not hand-assigned.")}</p>
        {x ? <>
          <p><b>{pct(x.published_probability, 1)}</b> · {tr(lang, "절편 기준", "Intercept reference")} {pct(x.reference_probability, 1)} · z = {num(x.logit, 4)}</p>
          <div className="tscroll"><table className="perf"><thead><tr><th>{tr(lang, "요인", "Factor")}</th><th>{tr(lang, "로그오즈 기여", "Log-odds contribution")}</th></tr></thead><tbody>{x.groups.map(g => <tr key={g.key}><td>{lang === "ko" ? g.ko : g.en}</td><td>{g.logit > 0 ? "+" : ""}{num(g.logit, 4)}</td></tr>)}</tbody></table></div>
          <p className="note">{tr(lang, "절편은 표준화 입력이 모두 0일 때의 모형 기준점이며 실제 역사적 계약률이 아닙니다. 기여도는 확률 %p가 아닌 로그오즈 단위입니다.", "The intercept reference sets all standardized inputs to zero; it is not a historical signing rate. Contributions are in log-odds, not percentage points.")}</p>
          <p className="note">{tr(lang, "모형 원확률", "Raw model probability")} {pct(x.raw_probability, 4)} · {tr(lang, "일관성 보정", "Consistency adjustment")} {pp(x.consistency_adjustment, 4)}</p>
          <details className="fold"><summary>{tr(lang, "전체 입력값·계수·계산 근거", "All inputs, coefficients and calculation")}</summary>
            <div className="tscroll"><table className="perf"><thead><tr>{["Feature","Raw","Prepared","Mean","Scale","Standardized","β","βx"].map(t => <th key={t}>{t}</th>)}</tr></thead><tbody>{x.features.map(f => <tr key={f.feature}><td>{f.feature}</td>{[f.raw,f.prepared,f.training_mean,f.training_scale,f.standardized,f.coefficient,f.logit_contribution].map((v,i) => <td key={i}>{num(v, 5)}</td>)}</tr>)}</tbody></table></div>
            <p><a href="./data/why-probability.json" download>{tr(lang, "계산 근거 JSON 다운로드", "Download calculation JSON")}</a></p>
          </details>
        </> : <p className="note">{tr(lang, "최신 예측과 동일한 입력값·모형 버전의 계산 근거 파일이 아직 제공되지 않았습니다.", "The calculation file matching this prediction and model version is not yet available.")}</p>}
      </div>
      <div>
        <h3>{tr(lang, "과거 예측은 얼마나 정확했나", "How accurate were past predictions?")}</h3>
        {fin?.model && <p><b>AUC {num(fin.model.auc,3)}</b> · Brier {num(fin.model.brier,4)} · BSS {pct(fin.model.bss,1)}</p>}
        {option && <Chart option={option} height={270} label={tr(lang, "예측 확률과 실제 계약률", "Predicted versus observed rates")} />}
        <p className="note">{tr(lang, "점선은 예측과 실제가 같은 경우입니다. 최종 테스트의 관측 단위는 선수×관측일이며 동일 선수가 반복 포함됩니다. 일관성 사후 보정 전 성능입니다.", "The diagonal is perfect agreement. The final test uses repeated player-date observations. Metrics are before consistency post-processing.")}</p>
        {bins.length > 0 && <details className="fold"><summary>{tr(lang, "확률 구간별 검증표", "Calibration by probability band")}</summary><div className="tscroll"><table className="perf"><thead><tr><th>{tr(lang,"구간","Band")}</th><th>{tr(lang,"평균 예측","Predicted")}</th><th>{tr(lang,"실제 계약률","Observed")}</th><th>n</th></tr></thead><tbody>{bins.map(b => <tr key={b.b}><td>{b.b}</td><td>{pct(b.pred,1)}</td><td>{pct(b.obs,1)}</td><td>{b.n}</td></tr>)}</tbody></table></div></details>}
      </div>
    </div>
    <h3>{tr(lang, "원자료 검증 현황", "Source data audit")}</h3>
    {c ? <>
      <p className="note">{tr(lang, "v1.0 초기 자체 점검 결과입니다. 현재 경기 데이터의 실시간 독립 검증 결과가 아닙니다.", "Initial v1.0 internal checks, not a live independent audit of current games.")}</p>
      <div className="method-tiles">
        <Tile v={pct(c.callups_found_in_movement_feed,1)} k={tr(lang,"공식 콜업 사건 발견율","Official call-up match rate")} />
        <Tile v={pct(c.callups_at_risk_day_before_share,1)} k={tr(lang,"콜업 전날 미계약 상태 재현율","Pre-call-up unsigned status")} />
        <Tile v={`${match}/${c.random_sample_vs_official.length}`} k={tr(lang,"표본 시즌 합계 완전 일치","Exact season-total matches")} />
        <Tile v={String(c.duplicate_player_games)} k={tr(lang,"중복 선수-경기 행","Duplicate player-game rows")} />
      </div>
      <p className="note">{tr(lang,"콜업 사건이 기록에 존재한다는 것과 계약 가능 선수 모집단이 정확하다는 것은 다릅니다. 전체 모집단의 독립 출처 대조·공식 서비스 연수·미래정보 차단 검증은 미완료입니다.","Finding a call-up in the feed is not the same as reconstructing an accurate eligible population. Independent cross-checks, service years and full look-ahead tests are pending.")}</p>
      <details className="fold"><summary>{tr(lang,"이현중 기록 대조 및 불일치 표본","Lee totals and mismatching samples")}</summary>
        <div className="tscroll"><table className="perf"><thead><tr><th>{tr(lang,"시즌","Season")}</th><th>{tr(lang,"공식 GP / PTS / REB / 3PM / 3PA","Official GP / PTS / REB / 3PM / 3PA")}</th><th>{tr(lang,"재계산","Rebuilt")}</th></tr></thead><tbody>{c.lee_vs_official.map(o => <tr key={o.season+o.type}><td>{o.season} · {o.type}</td><td>{["gp","pts","reb","fg3m","fg3a"].map(k=>o.official?.[k] ?? "—").join(" / ")}</td><td>{["gp","pts","reb","fg3m","fg3a"].map(k=>o.rebuilt?.[k] ?? "—").join(" / ")}</td></tr>)}</tbody></table></div>
        <p className="note">{tr(lang,"불일치 표본의 단위: 경기 / 득점 / 리바운드 / 3점 성공","Mismatch columns: games / points / rebounds / threes made")}</p>
        <div className="tscroll"><table className="perf"><thead><tr><th>ID</th><th>{tr(lang,"시즌","Season")}</th><th>{tr(lang,"공식","Official")}</th><th>{tr(lang,"재계산","Rebuilt")}</th></tr></thead><tbody>{c.random_sample_vs_official.filter(o=>!o.match).map(o => <tr key={o.player_id+o.season}><td>{o.player_id}</td><td>{o.season}</td><td>{o.official?.join(" / ") ?? "—"}</td><td>{o.rebuilt.join(" / ")}</td></tr>)}</tbody></table></div>
      </details>
      {audit?.external_lee_check && <details className="fold" open>
        <summary>{tr(lang,"외부 매체 교차 대조: 이현중 첫 6경기","External publisher cross-check: Lee's first six games")}</summary>
        <p>{audit.external_lee_check.matched_fields}/{audit.external_lee_check.total_fields} {tr(lang,"개 항목 일치","fields match")} · {audit.external_lee_check.checked_on}</p>
        <div className="tscroll"><table className="perf"><thead><tr><th>{tr(lang,"경기일","Game date")}</th><th>{tr(lang,"항목","Field")}</th><th>G League</th><th>RealGM</th></tr></thead><tbody>{audit.external_lee_check.rows.flatMap(o=>o.differences.map(d=><tr key={o.date+d.field}><td>{o.date}</td><td>{d.field === "ast" ? tr(lang,"어시스트","Assists") : d.field === "reb" ? tr(lang,"리바운드","Rebounds") : d.field}</td><td>{d.official}</td><td>{d.external}</td></tr>))}</tbody></table></div>
        <p className="note">{tr(lang,"외부 매체와 다른 세 항목을 확인했습니다. 공식 G리그 기록을 유지하며 불일치는 공개합니다. 두 제공자의 원천 데이터 독립성 및 차이 원인은 확인되지 않았습니다.","Three values differ from the external publisher. Official G League figures are retained; discrepancies are disclosed. Upstream independence and causes are unverified.")}</p>
        <p><a href={audit.external_lee_check.official_source} target="_blank" rel="noreferrer">G League</a> · <a href={audit.external_lee_check.source} target="_blank" rel="noreferrer">RealGM</a></p>
      </details>}
      <p><a href="./data/audit-report.json" download>{tr(lang,"자체 감사 결과 JSON 다운로드","Download internal audit JSON")}</a> · <a href={audit?.source} target="_blank" rel="noreferrer">{tr(lang,"원본 감사 결과","Original audit evidence")}</a></p>
    </> : <p className="note">{tr(lang,"감사 자료를 불러오지 못했습니다.","Audit data unavailable.")}</p>}
    <p className="note"><a href="https://github.com/raspos/lee_watch/blob/main/docs/model-protocol.md" target="_blank" rel="noreferrer">{tr(lang,"사전 검증 프로토콜","Validation protocol")}</a> · <a href="https://github.com/raspos/lee_watch/blob/main/docs/model-report.md" target="_blank" rel="noreferrer">{tr(lang,"연구보고서","Research report")}</a> · <a href="https://github.com/raspos/lee_watch/blob/main/docs/limitations.md" target="_blank" rel="noreferrer">{tr(lang,"알려진 한계","Known limitations")}</a></p>
  </div></section>;
}

function Pending() {
  const lang = useLang();
  return <div className="pending-box">{tr(lang, "모형 검증 중 — 검증을 통과하기 전에는 확률을 공개하지 않습니다.", "Model under validation — probabilities are withheld until it passes.")}</div>;
}

/* ------------------------------------------------------------------ last & next */
function LastNext({ latest, games }: { latest: Latest | null; games: Game[] }) {
  const lang = useLang();
  const g = games[games.length - 1];
  const nx = latest?.next_games?.[0];
  return (
    <section className="sec light tight">
      <div className="wrap two">
        {g && (
          <div className="card-dark">
            <div className="cd-kicker">{tr(lang, "최근 경기", "LAST GAME")} · GAME {String(g.n).padStart(2, "0")}</div>
            <div className="cd-title">{fmtDate(g.date, lang)} {g.home ? "vs" : "@"} {g.opp_name}</div>
            <div className="cd-score">{g.wl} {g.team_pts}–{g.opp_pts}</div>
            <div className="statline">
              <Stat v={g.pts} k={tr(lang, "득점", "PTS")} /><Stat v={g.reb} k={tr(lang, "리바운드", "REB")} /><Stat v={g.ast} k={tr(lang, "어시스트", "AST")} />
              <Stat v={`${g.fg3m}/${g.fg3a}`} k="3PT" /><Stat v={g.min} k={tr(lang, "분", "MIN")} />
            </div>
          </div>
        )}
        {nx && (
          <div className="card-dark next">
            <div className="cd-kicker">{tr(lang, "다음 경기", "NEXT GAME")}</div>
            <div className="cd-title">{new Date(nx.date).toLocaleString(lang === "ko" ? "ko-KR" : "en-US", { month: "short", day: "numeric", weekday: "short", hour: "numeric", minute: "2-digit", timeZone: "Asia/Seoul" })} <small>{tr(lang, "한국 시간", "KST")}</small></div>
            <div className="cd-score small">{nx.away === "RCR" ? `@ ${nx.home_name}` : `vs ${nx.away_name}`}</div>
            {latest?.lee && <div className="cd-foot">{tr(lang, `투웨이 계약 마감까지 ${latest.lee.days_to_deadline}일`, `${latest.lee.days_to_deadline} days to the two-way deadline`)}</div>}
          </div>
        )}
      </div>
    </section>
  );
}
const Stat = ({ v, k }: { v: string | number; k: string }) => <div className="stat"><b>{v}</b><span>{k}</span></div>;

/* ------------------------------------------------------------------ journey */
function Journey({ games, banner }: { games: Game[]; banner?: Photo }) {
  const lang = useLang();
  const [open, setOpen] = useState<number | null>(null);
  return (
    <section className="sec dark" id="journey">
      <div className="wrap">
        <h2 className="sec-title inv"><span>JOURNEY</span>{tr(lang, "이현중의 도전일기", "The Journey")}</h2>
        <p className="lead inv">{tr(lang, "2026-27시즌 모든 경기. 오르면 오른 대로, 내리면 내린 대로.", "Every game of 2026-27 — up or down, as it happened.")}</p>
        <div className="games">
          {[...games].reverse().map((g) => (
            <article className="game" key={g.game_id}>
              <header>
                <div className="g-no">GAME {String(g.n).padStart(2, "0")}</div>
                <div className="g-when">{fmtDate(g.date, lang)} · {g.home ? "vs" : "@"} {g.opp_name}</div>
                <div className={`g-res ${g.wl === "W" ? "w" : "l"}`}>{g.wl} {g.team_pts}–{g.opp_pts}</div>
              </header>
              <h3 className="g-head">{lang === "ko" ? g.headline_ko : g.headline_en}</h3>
              <div className="statline light">
                <Stat v={g.pts} k={tr(lang, "득점", "PTS")} /><Stat v={g.reb} k={tr(lang, "리바", "REB")} /><Stat v={g.ast} k={tr(lang, "어시", "AST")} />
                <Stat v={`${g.fg3m}/${g.fg3a}`} k="3PT" /><Stat v={g.min} k={tr(lang, "분", "MIN")} />
              </div>
              <footer>
                {g.tw_post != null && <div className="g-prob">
                  <span className="g-prob-v">{pct(g.tw_post, 1)}</span>
                  <span className={`g-delta ${g.d_tw == null ? "" : g.d_tw >= 0 ? "up" : "down"}`}>{pp(g.d_tw)}</span>
                  <span className="g-prob-k">{tr(lang, "경기 후 투웨이 확률", "Two-way odds after")}</span>
                </div>}
                <p className="g-why">{why(g, lang)}</p>
                <button className="more" onClick={() => setOpen(open === g.n ? null : g.n)} aria-expanded={open === g.n}>
                  {open === g.n ? tr(lang, "접기", "Close") : tr(lang, "상세 기록", "Details")}
                </button>
              </footer>
              {open === g.n && (
                <div className="g-detail">
                  <table className="mini">
                    <tbody>
                      <tr><th>FG</th><td>{g.fgm}/{g.fga}</td><th>FT</th><td>{g.ftm}/{g.fta}</td></tr>
                      <tr><th>TS%</th><td>{rate3(g.ts)}</td><th>+/−</th><td>{g.pm > 0 ? "+" : ""}{g.pm}</td></tr>
                      <tr><th>{tr(lang, "공/수 리바", "OREB/DREB")}</th><td>{g.oreb}/{g.dreb}</td><th>STL/BLK</th><td>{g.stl}/{g.blk}</td></tr>
                      <tr><th>TOV</th><td>{g.tov}</td><th>PF</th><td>{g.pf}</td></tr>
                    </tbody>
                  </table>
                  {g.contrib && g.contrib.length > 0 && (
                    <div className="contrib">
                      <div className="contrib-t">{tr(lang, "확률 변화 요인", "What moved the odds")}</div>
                      {g.contrib.slice(0, 5).map((c) => (
                        <div className="cbar" key={c.key}>
                          <span className="cbar-k">{lang === "ko" ? c.ko : c.en}</span>
                          <span className="cbar-track"><i className={c.logit >= 0 ? "pos" : "neg"} style={{ width: `${Math.min(100, Math.abs(c.pp ?? 0) * 8)}%` }} /></span>
                          <span className="cbar-v">{c.pp == null ? "—" : `${c.pp > 0 ? "+" : ""}${c.pp.toFixed(1)}`}</span>
                        </div>
                      ))}
                    </div>
                  )}
                  {g.shots.length > 0 && <Court shots={g.shots} />}
                  {g.pred_type === "reconstructed" && <p className="note inv">{tr(lang, "출시 전 과거 데이터 기반 재현값", "Reconstructed before launch")}</p>}
                </div>
              )}
            </article>
          ))}
        </div>
        {banner && (
          <figure className="banner">
            <PhotoImg p={banner} sizes="(max-width: 900px) 100vw, 900px" />
            <PhotoCredit p={banner} lang={lang} />
          </figure>
        )}
      </div>
    </section>
  );
}

function why(g: Game, lang: Lang) {
  if (g.tw_post == null) return "";
  if (g.tw_pre == null) return tr(lang, "시즌 첫 경기 — 이 경기부터 확률 계산이 시작됩니다.", "Season opener — the odds start here.");
  // sentence level: fold recent / season / shooting sample / interactions into one "performance" group
  const PERF = new Set(["recent", "season", "shooting_sample", "interaction"]);
  const agg: Record<string, { ko: string; en: string; pp: number }> = {};
  for (const c of g.contrib || []) {
    if (c.pp == null) continue;
    const k = PERF.has(c.key) ? "perf" : c.key;
    const lab = k === "perf" ? { ko: "경기력", en: "Performance" } : { ko: c.ko, en: c.en };
    agg[k] = { ...lab, pp: (agg[k]?.pp || 0) + c.pp };
  }
  const top = Object.values(agg).sort((a, b) => Math.abs(b.pp) - Math.abs(a.pp));
  const up = top.find((c) => c.pp > 0.05); const dn = top.find((c) => c.pp < -0.05);
  const a = `${pct(g.tw_pre, 1)} → ${pct(g.tw_post, 1)}.`;
  const parts: string[] = [];
  if (up) parts.push(tr(lang, `올린 요인: ${up.ko}`, `Up: ${up.en.toLowerCase()}`));
  if (dn) parts.push(tr(lang, `내린 요인: ${dn.ko}`, `Down: ${dn.en.toLowerCase()}`));
  return `${a} ${parts.join(" · ")}`;
}

/* ------------------------------------------------------------------ competitiveness */
function Compete({ profile, latest, photo }: { profile: Profile | null; latest: Latest | null; photo?: Photo }) {
  const lang = useLang();
  if (!profile) return null;
  const rows = profile.competitiveness;
  const posLabel = profile.pos_group === "Guard" ? tr(lang, "가드", "guards") : profile.pos_group === "Forward" ? tr(lang, "포워드", "forwards") : profile.pos_group;
  return (
    <section className="sec light" id="compete">
      <div className="wrap split">
        <div>
          <h2 className="sec-title"><span>THE EDGE</span>{tr(lang, "G리그 안에서의 경쟁력", "Where he stands")}</h2>
          <p className="lead">{tr(lang, `이번 시즌 G리그 전체 선수와 같은 포지션(${posLabel}) 선수 사이 백분위.`, `Percentile among all G League players this season and among ${posLabel}.`)}</p>
          <div className="pctl">
            <div className="pctl-head"><span /><span>{tr(lang, "전체", "All")}</span><span>{posLabel}</span></div>
            {rows.map((r) => (
              <div className="pctl-row" key={r.key}>
                <span className="pctl-k">{lang === "ko" ? r.ko : r.en}<small>{r.key.includes("fg3") || r.key === "ts" || r.key === "usg" ? rate3(r.value) : num(r.value, 1)}</small></span>
                <Bar v={r.pct_all} n={r.n_all} q={r.qualified} />
                <Bar v={r.pct_pos} n={r.n_pos} q={r.qualified} />
              </div>
            ))}
          </div>
          {latest?.lee && latest.model.status === "validated" && (
            <p className="note">{tr(lang, `NBA 계약 확률 순위: 계약 후보 ${latest.lee.n_any}명 중 ${latest.lee.rank_any}위`, `NBA contract odds rank: #${latest.lee.rank_any} of ${latest.lee.n_any}`)}</p>
          )}
          <details className="fold"><summary>{tr(lang, "비교 기준", "Comparison basis")}</summary>
            <p>{tr(lang, "출전 60분 이상 선수(3점슛 성공률은 시도 15개 이상). 턴오버는 적을수록 높은 백분위. 종합 능력치는 만들지 않습니다.", "Players with 60+ minutes (15+ 3PA for 3P%). Fewer turnovers = higher percentile. No composite rating is made.")}</p>
            <p>{rows.map((r) => `${lang === "ko" ? r.ko : r.en}: n=${r.n_all}/${r.n_pos}`).join(" · ")}</p>
          </details>
        </div>
        {photo && <figure className="side-photo"><PhotoImg p={photo} sizes="(max-width: 900px) 100vw, 420px" /><PhotoCredit p={photo} lang={lang} /></figure>}
      </div>
    </section>
  );
}
function Bar({ v, n, q }: { v: number | null; n: number; q: boolean }) {
  return (
    <span className="pbar" title={`n=${n}`}>
      <span className="pbar-track"><i style={{ width: `${v ?? 0}%`, opacity: q ? 1 : 0.4 }} /></span>
      <b>{v == null ? "—" : Math.round(v)}</b>
    </span>
  );
}

/* ------------------------------------------------------------------ comparables */
function WhoMadeIt({ comps, photo }: { comps: Comps | null; photo?: Photo }) {
  const lang = useLang();
  const [k, setK] = useState(10);
  if (!comps) return null;
  const top = comps.players.slice(0, k);
  const tw = top.filter((p) => p.twS).length, any = top.filter((p) => p.anyS).length;
  const nba = top.filter((p) => p.nba_games_after > 0).length, settled = top.filter((p) => p.settled).length;
  const days = top.filter((p) => p.days_to_contract != null).map((p) => p.days_to_contract!) ;
  const med = days.length ? days.sort((a, b) => a - b)[Math.floor(days.length / 2)] : null;
  return (
    <section className="sec ivory" id="who">
      <div className="wrap">
        <h2 className="sec-title"><span>WHO MADE IT?</span>{tr(lang, "먼저 그 길을 걸었던 선수들", "Those who walked this road")}</h2>
        <p className="lead">{tr(lang, `2017-18시즌 이후 같은 시점(시즌 ${comps.as_of_days}일째 무렵)에 NBA 계약이 없던 G리그 선수 ${comps.pool}명 중 통계적으로 가장 가까운 선수들.`,
          `Statistically closest G League players without an NBA contract at the same point of the season (around day ${comps.as_of_days}), from ${comps.pool} since 2017-18.`)}</p>
        <div className="seg" role="tablist">
          {[10, 20, 50].map((n) => <button key={n} aria-pressed={k === n} onClick={() => setK(n)}>{tr(lang, `상위 ${n}명`, `Top ${n}`)}</button>)}
        </div>
        <div className="tiles">
          <Tile v={`${tw}/${k}`} k={tr(lang, "그 시즌 투웨이 계약", "Signed two-way that season")} />
          <Tile v={`${any}/${k}`} k={tr(lang, "그 시즌 NBA 계약", "Any NBA deal that season")} />
          <Tile v={`${nba}/${k}`} k={tr(lang, "이후 NBA 출전", "Played in the NBA later")} />
          <Tile v={`${settled}/${k}`} k={tr(lang, "NBA 82경기 이상", "82+ NBA games")} />
          <Tile v={med == null ? "—" : tr(lang, `${med}일`, `${med} d`)} k={tr(lang, "계약까지 걸린 기간(중앙값)", "Median days to deal")} />
          <Tile v={`${k - any}/${k}`} k={tr(lang, "그 시즌 계약 실패", "No deal that season")} />
        </div>
        <div className="comp-grid">
          {top.map((p) => (
            <div className={`comp ${p.anyS ? "made" : ""}`} key={`${p.id}-${p.season}`}>
              <Face id={p.id} name={p.name} size={56} />
              <div className="comp-body">
                <div className="comp-name">{p.name}</div>
                <div className="comp-meta">{p.season} · {p.team} · {num(p.age, 1)}{tr(lang, "세", "y")}</div>
                <div className="comp-stats">{num(p.pts36, 1)} PTS/36 · 3P {rate3(p.fg3)} · TS {rate3(p.ts)}</div>
              </div>
              <div className="comp-out">
                {p.twS ? <span className="tag tw">{tr(lang, "투웨이", "Two-way")}</span> : p.anyS ? <span className="tag any">{tr(lang, "NBA 계약", "NBA deal")}</span> : <span className="tag no">{tr(lang, "계약 없음", "No deal")}</span>}
                {p.nba_games_after > 0 && <span className="comp-nba">NBA {p.nba_games_after}{tr(lang, "경기", "g")}</span>}
              </div>
            </div>
          ))}
        </div>
        {photo && <figure className="banner light"><PhotoImg p={photo} sizes="100vw" /><PhotoCredit p={photo} lang={lang} /></figure>}
      </div>
    </section>
  );
}
const Tile = ({ v, k }: { v: string; k: string }) => <div className="tile"><b>{v}</b><span>{k}</span></div>;

/* ------------------------------------------------------------------ board */
const FILTERS: { key: string; ko: string; en: string; f: (p: any) => boolean }[] = [
  { key: "all", ko: "전체", en: "All", f: () => true },
  { key: "G", ko: "가드", en: "Guards", f: (p) => (p.pos || "").startsWith("G") || (p.pos || "").includes("Guard") },
  { key: "F", ko: "포워드", en: "Forwards", f: (p) => (p.pos || "").includes("F") },
  { key: "C", ko: "센터", en: "Centers", f: (p) => (p.pos || "").includes("C") },
  { key: "tall", ko: "장신 슈터", en: "Tall shooters", f: (p) => (p.ht ?? 0) >= 79 && (p.fg3a36 ?? 0) >= 6 },
  { key: "undrafted", ko: "미드래프트", en: "Undrafted", f: (p) => p.drafted === 0 },
  { key: "nonba", ko: "NBA 경력 없음", en: "No NBA games", f: (p) => p.nba_g === 0 },
  { key: "u25", ko: "25세 이하", en: "Age ≤25", f: (p) => (p.age ?? 99) <= 25 },
];
function CallupBoard({ board }: { board: Board | null }) {
  const lang = useLang();
  const [flt, setFlt] = useState("all");
  const [limit, setLimit] = useState(20);
  const [team, setTeam] = useState("");
  const [sel, setSel] = useState<number | null>(null);
  if (!board) return null;
  const f = FILTERS.find((x) => x.key === flt)!.f;
  const key: "anyS" | "twS" = board.players.some((p) => p.anyS != null) ? "anyS" : "twS";
  const ranked = board.players.filter((p) => p[key] != null).sort((a, b) => (b[key] ?? 0) - (a[key] ?? 0));
  const list = ranked.filter(f).filter((p) => !team || p.team === team);
  const teams = Array.from(new Set(board.players.map((p) => p.team))).sort();
  return (
    <section className="sec light" id="board">
      <div className="wrap">
        <h2 className="sec-title"><span>THE CALL-UP BOARD</span>{tr(lang, "G리그 NBA 입성 후보 순위", "G League call-up board")}</h2>
        <p className="lead">{tr(lang, `NBA 계약이 없는 G리그 선수 ${board.n_pool}명에게 같은 모형을 적용했습니다. 순서는 NBA 계약 확률.`, `The same model applied to all ${board.n_pool} G League players without an NBA contract, ranked by NBA-contract odds.`)}</p>
        {list.length === 0 && flt === "all" && !team ? <Pending /> : null}
        <div className="filters">
          <div className="chips">{FILTERS.map((x) => <button key={x.key} aria-pressed={flt === x.key} onClick={() => setFlt(x.key)}>{lang === "ko" ? x.ko : x.en}</button>)}</div>
          <select value={team} onChange={(e) => setTeam(e.target.value)} aria-label={tr(lang, "구단", "Team")}>
            <option value="">{tr(lang, "모든 구단", "All teams")}</option>
            {teams.map((t) => <option key={t} value={t}>{t}</option>)}
          </select>
        </div>
        <div className="board">
          <div className="brow bhead">
            <span>#</span><span>{tr(lang, "선수", "Player")}</span><span className="hide-s">{tr(lang, "나이", "Age")}</span>
            <span>{tr(lang, "투웨이", "Two-way")}</span><span>{tr(lang, "NBA 계약", "NBA deal")}</span><span className="hide-s">{tr(lang, "7일 변화", "7-day")}</span>
          </div>
          {list.slice(0, limit).map((p, i) => (
            <div key={p.id}>
            <div className={`brow ${p.id === 1631253 ? "lee" : ""}`} onClick={() => setSel(sel === p.id ? null : p.id)} role="button" tabIndex={0}
                 onKeyDown={(e) => e.key === "Enter" && setSel(sel === p.id ? null : p.id)} aria-expanded={sel === p.id}>
              <span className="rank">{ranked.indexOf(p) + 1}</span>
              <span className="who"><Face id={p.id} name={p.name} size={40} /><span><b>{p.name}</b><small>{p.team} · {p.pos || "—"} · {p.gp}{tr(lang, "경기", "g")}</small></span></span>
              <span className="hide-s">{num(p.age, 1)}</span>
              <span className="pv">{p.tw_eligible ? pct(p.twS, 1) : <small className="muted">{tr(lang, "자격 밖", "n/a")}</small>}</span>
              <span className="pv strong">{pct(p.anyS, 1)}</span>
              <span className={`hide-s ${p.d_any == null ? "" : p.d_any >= 0 ? "up" : "down"}`}>{pp(p.d_any)}</span>
            </div>
            {sel === p.id && (
              <div className="bdetail">
                <Face id={p.id} name={p.name} size={72} />
                <dl>
                  <div><dt>{tr(lang, "나이", "Age")}</dt><dd>{num(p.age, 1)}</dd></div>
                  <div><dt>{tr(lang, "신장", "Height")}</dt><dd>{p.ht ? `${Math.floor(p.ht / 12)}-${p.ht % 12}` : "—"}</dd></div>
                  <div><dt>PTS/36</dt><dd>{num(p.pts36, 1)}</dd></div>
                  <div><dt>TS%</dt><dd>{rate3(p.ts)}</dd></div>
                  <div><dt>3P%</dt><dd>{rate3(p.fg3)}</dd></div>
                  <div><dt>3PA/36</dt><dd>{num(p.fg3a36, 1)}</dd></div>
                  <div><dt>{tr(lang, "NBA 통산 경기", "NBA games")}</dt><dd>{p.nba_g}</dd></div>
                  <div><dt>{tr(lang, "드래프트", "Drafted")}</dt><dd>{p.drafted === 1 ? tr(lang, "지명", "Yes") : p.drafted === 0 ? tr(lang, "미지명", "No") : "—"}</dd></div>
                  <div><dt>{tr(lang, "30일 내 투웨이", "Two-way 30d")}</dt><dd>{pct(p.tw30, 1)}</dd></div>
                  <div><dt>{tr(lang, "투웨이 90% 구간", "Two-way 90%")}</dt><dd>{pct(p.twS_lo)}–{pct(p.twS_hi)}</dd></div>
                </dl>
              </div>
            )}
            </div>
          ))}
        </div>
        <div className="seg center">
          {[20, 50, 1000].map((n) => <button key={n} aria-pressed={limit === n} onClick={() => setLimit(n)}>{n === 1000 ? tr(lang, "전체", "All") : tr(lang, `상위 ${n}`, `Top ${n}`)}</button>)}
        </div>
        {board.signed.length > 0 && (
          <div className="signed">
            <h3>{tr(lang, "이번 시즌 NBA 계약에 성공한 G리그 선수", "Signed from the G League this season")}</h3>
            {board.signed.map((s) => (
              <div className="srow" key={`${s.id}-${s.date}`}><Face id={s.id} name={s.name} size={32} nbaFirst /><b>{s.name}</b><span>{fmtDate(s.date, lang)}</span><small>{s.desc}</small></div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ open doors */
function OpenDoors({ rosters }: { rosters: Rosters | null }) {
  const lang = useLang();
  if (!rosters) return null;
  const open = rosters.teams.reduce((a, t) => a + t.open, 0);
  const teams = [...rosters.teams].sort((a, b) => Number(b.highlight) - Number(a.highlight));
  return (
    <section className="sec dark" id="doors">
      <div className="wrap">
        <h2 className="sec-title inv"><span>OPEN DOORS</span>{tr(lang, `NBA로 향하는 ${rosters.total_slots}개의 문`, `${rosters.total_slots} doors to the NBA`)}</h2>
        <p className="lead inv">{tr(lang, `30개 구단 × 투웨이 ${rosters.slots_per_team}자리. 현재 ${rosters.filled}자리 계약 중, ${open}자리 공석.`,
          `30 teams × ${rosters.slots_per_team} two-way slots. ${rosters.filled} filled, ${open} open.`)}</p>
        <p className="note inv">{tr(lang, "이현중은 NBA 계약이 없는 G리그 선수라 포틀랜드뿐 아니라 30개 구단 모두와 계약할 수 있습니다.", "As a G League player without an NBA contract, Lee can sign with any of the 30 teams — not only Portland.")}</p>
        <div className="doors">
          {teams.map((t) => (
            <div className={`door ${t.highlight ? "hl" : ""}`} key={t.team}>
              <div className="door-team">{t.team}<small>{t.gl_team}</small></div>
              <div className="slots">
                {Array.from({ length: t.slots }).map((_, i) => {
                  const p = t.players[i];
                  return (
                    <div className={`slot ${p ? (p.status === "new" ? "new" : "on") : "open"}`} key={i} title={p ? `${p.name}${p.signed ? " · " + p.signed : ""}` : tr(lang, "공석", "Open")}>
                      {p ? <span>{p.name.split(" ").slice(-1)[0]}</span> : <span>{tr(lang, "공석", "OPEN")}</span>}
                    </div>
                  );
                })}
              </div>
              {t.recent.length > 0 && <div className="door-recent">{fmtDate(t.recent[0].date, lang)} {t.recent[0].desc}</div>}
            </div>
          ))}
        </div>
        <div className="legend-row inv">
          <span><i className="slotk on" />{tr(lang, "계약 중", "Signed")}</span>
          <span><i className="slotk new" />{tr(lang, "최근 30일 신규", "New (30 days)")}</span>
          <span><i className="slotk open" />{tr(lang, "공석", "Open")}</span>
        </div>
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ long road */
function LongRoad({ profile, photos }: { profile: Profile | null; photos: Photos | null }) {
  const lang = useLang();
  if (!profile || !photos) return null;
  const nat = photos.items.filter((p) => p.era === "national");
  const used = new Set<string>();
  const pick = (item: Profile["timeline"][number], idx: number): Photo | undefined => {
    if (item.photo) return photos.items.find((p) => p.id === item.photo);
    if (item.era === "national") {
      const cand = nat.filter((p) => p.date.slice(0, 7) === item.date.slice(0, 7) && !used.has(p.id));
      const p = cand[idx % Math.max(cand.length, 1)] || nat.find((x) => !used.has(x.id));
      if (p) used.add(p.id);
      return item.date.startsWith("2025") ? p : undefined;
    }
    return undefined;
  };
  return (
    <section className="sec ivory" id="road">
      <div className="wrap">
        <h2 className="sec-title"><span>THE LONG ROAD</span>{tr(lang, "이현중의 농구 인생", "The long road")}</h2>
        <ol className="road">
          {profile.timeline.map((t, i) => {
            const p = pick(t, i);
            const s = t.stat_season ? profile.seasons.find((x) => x.season === t.stat_season) : undefined;
            return (
              <li key={i} className={`stop ${p ? "has-photo" : ""}`}>
                <div className="stop-date">{t.date.replace(/-/g, ".")}</div>
                <div className="stop-body">
                  <p>{lang === "ko" ? t.ko : t.en}</p>
                  {s && <p className="stop-stat">{s.team_name} · {s.gp}{tr(lang, "경기", "g")} · {s.pts} PTS · {s.reb} REB · 3P {rate3(s.fg3)} · TS {rate3(s.ts)}</p>}
                  {p && <figure className="stop-photo"><PhotoImg p={p} sizes="(max-width: 700px) 100vw, 600px" /><PhotoCredit p={p} lang={lang} /></figure>}
                  <span className="src">{t.sources.map((u, j) => <a key={j} href={u} target="_blank" rel="noreferrer">{tr(lang, "출처", "src")}{t.sources.length > 1 ? j + 1 : ""}</a>)}</span>
                </div>
              </li>
            );
          })}
        </ol>
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ formula (research) */
const G_EN: Record<string, string> = {
  "고점유·고효율": "High usage · high eff.", "고점유·저효율": "High usage · low eff.", "저점유·고효율": "Low usage · high eff.", "저점유·저효율": "Low usage · low eff.",
  "하위 20%": "Bottom 20%", "20-40%": "20–40%", "40-60%": "40–60%", "60-80%": "60–80%", "상위 20%": "Top 20%",
  "정확도↑·시도↑": "Accurate · high volume", "정확도↑·시도↓": "Accurate · low volume", "정확도↓·시도↑": "Less accurate · high volume", "정확도↓·시도↓": "Less accurate · low volume",
  "해외 국적·NBA 경험 없음": "Non-US · no NBA games", "미국 국적·NBA 경험 없음": "US · no NBA games", "NBA 경험 있음": "Has NBA games",
  "2명 정원(~2022-23)": "2 slots (to 2022-23)", "3명 정원(2023-24~)": "3 slots (2023-24 on)", "장신 슈터(6-7 이상)": "Tall shooter (6-7+)", "그 외": "Others",
  "드래프트 지명": "Drafted", "미지명": "Undrafted", "NBA 출전 경험 있음": "Has NBA games", "NBA 출전 경험 없음": "No NBA games",
  "≤22": "≤22", "23-24": "23–24", "25-26": "25–26", "27-28": "27–28", "29-30": "29–30", "31+": "31+",
};
function Formula({ report, photo }: { report: Report | null; photo?: Photo }) {
  const lang = useLang();
  const r = report?.research;
  const bars = (rows: RateRow[], label: string) => ({
    animation: false,
    grid: { left: lang === "ko" ? 110 : 150, right: 48, top: 8, bottom: 8 },
    tooltip: { trigger: "item", backgroundColor: "#141414", borderWidth: 0, textStyle: { color: "#f6f2e9" },
      formatter: (p: any) => { const x = rows[p.dataIndex]; return `${x.group}<br/><b>${pct(x.rate, 1)}</b> (${x.events}/${x.n})<br/>90% ${pct(x.lo, 1)}–${pct(x.hi, 1)}`; } },
    xAxis: { type: "value", show: false, max: Math.max(...rows.map((x) => x.hi)) * 1.05 },
    yAxis: { type: "category", data: rows.map((x) => (lang === "ko" ? x.group : G_EN[x.group] || x.group)), inverse: true, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: C.ink2, fontSize: 12 } },
    series: [{ type: "bar", data: rows.map((x) => x.rate), barWidth: 14, itemStyle: { color: C.tw, borderRadius: [0, 4, 4, 0] },
      label: { show: true, position: "right", color: C.ink, formatter: (p: any) => pct(p.value, 0), fontWeight: 600 } }],
    aria: { enabled: true, label: { description: label } },
  });
  if (!r) return null;
  const blocks: { key: string; ko: string; en: string; y?: string }[] = [
    { key: "usage_efficiency", ko: "점유율 × 효율", en: "Usage × efficiency" },
    { key: "pts36_quintile", ko: "36분당 득점 5분위", en: "Points per 36 (quintiles)" },
    { key: "three_point_profile", ko: "3점 정확도 × 시도량", en: "3P accuracy × volume" },
    { key: "age", ko: "나이", en: "Age" },
    { key: "international", ko: "국적 × NBA 경험", en: "Nationality × NBA experience" },
    { key: "slot_era", ko: "투웨이 정원 확대 전후(투웨이 계약률)", en: "Before/after the 3rd two-way slot (two-way rate)" },
  ];
  return (
    <section className="sec light" id="formula">
      <div className="wrap">
        <h2 className="sec-title"><span>THE FORMULA</span>{tr(lang, "NBA의 선택 공식", "Who the NBA picks")}</h2>
        <p className="lead">{tr(lang, `2017-18~2025-26시즌, NBA 계약이 없던 G리그 선수-시즌 ${r.n}개 중 ${r.events_any}개가 그 시즌 NBA 계약을 따냈습니다. 집단별 실제 계약률입니다(상관관계이며 인과가 아닙니다).`,
          `Of ${r.n} G League player-seasons without an NBA contract (2017-18 to 2025-26), ${r.events_any} earned an NBA deal that season. Actual rates by group — associations, not causes.`)}</p>
        <div className="formula-grid">
          {blocks.map((b) => r[b.key] && (
            <div className="fcard" key={b.key}>
              <h3>{lang === "ko" ? b.ko : b.en}</h3>
              <Chart option={bars(r[b.key], b.ko)} height={36 * r[b.key].length + 16} label={b.ko} />
            </div>
          ))}
        </div>
        <div className="facts">
          <div><b>{pct(r.top_scorers?.rate)}</b><span>{tr(lang, `시즌별 득점 상위 10명(20분 이상) 중 그 시즌 NBA 계약 비율 (n=${r.top_scorers?.n})`, `Share of each season's top-10 scorers (20+ mpg) who got an NBA deal (n=${r.top_scorers?.n})`)}</span></div>
          <div><b>{num(r.top_scorers?.mean_age_unsigned, 1)} vs {num(r.top_scorers?.mean_age_signed, 1)}</b><span>{tr(lang, "득점 상위권 중 계약 못한 선수 vs 계약한 선수 평균 나이", "Mean age: top scorers unsigned vs signed")}</span></div>
          <div><b>{num(r.pts_vs_contract_corr, 2)}</b><span>{tr(lang, "36분당 득점과 계약 여부의 상관계수", "Correlation: points per 36 vs contract")}</span></div>
        </div>
        {photo && <figure className="banner light"><PhotoImg p={photo} sizes="100vw" /><PhotoCredit p={photo} lang={lang} /></figure>}
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ method */
function Method({ report, latest, photos }: { report: Report | null; latest: Latest | null; photos: Photos | null }) {
  const lang = useLang();
  if (!report) return null;
  const pop = report.population;
  const sel = report.dev.filter((d) => report.selection[d.target] === d.model || d.model === "M0");
  const TN: Record<string, [string, string]> = { twS: ["시즌 내 투웨이", "Two-way (season)"], anyS: ["시즌 내 NBA 계약", "Any deal (season)"], debutS: ["NBA 데뷔", "NBA debut"], tw30: ["30일 투웨이", "Two-way 30d"], tw7: ["7일 투웨이", "Two-way 7d"], any30: ["30일 NBA 계약", "Any 30d"], any7: ["7일 NBA 계약", "Any 7d"] };
  return (
    <section className="sec ivory" id="method">
      <div className="wrap">
        <h2 className="sec-title"><span>METHOD</span>{tr(lang, "방법론과 데이터", "Method & data")}</h2>
        <div className="method-tiles">
          <Tile v={pop ? String(pop.gl_players) : "—"} k={tr(lang, "G리그 선수(2017-18~2025-26)", "G League players")} />
          <Tile v={pop ? String(pop.gl_player_seasons) : "—"} k={tr(lang, "선수-시즌", "Player-seasons")} />
          <Tile v={pop ? String(pop.any_events) : "—"} k={tr(lang, "신규 NBA 계약 사건", "New NBA contracts")} />
          <Tile v={pop ? String(pop.twoway_events) : "—"} k={tr(lang, "신규 투웨이 계약", "New two-way deals")} />
          <Tile v={pop ? String(pop.no_contract_player_seasons) : "—"} k={tr(lang, "계약 없이 끝난 선수-시즌", "Seasons with no deal")} />
          <Tile v={`v${report.version}`} k={latest?.model.status === "validated" ? tr(lang, "검증 통과", "Validated") : tr(lang, "검증 중", "Validating")} />
        </div>
        <details className="fold" open>
          <summary>{tr(lang, "모형 성능(시즌별 순차 검증)", "Model performance (walk-forward)")}</summary>
          <div className="tscroll">
            <table className="perf">
              <thead><tr><th>{tr(lang, "목표", "Target")}</th><th>{tr(lang, "모형", "Model")}</th><th>Brier</th><th>BSS</th><th>AUC</th><th>{tr(lang, "보정 기울기", "Cal. slope")}</th><th>P@20</th></tr></thead>
              <tbody>{sel.map((d) => (
                <tr key={d.target + d.model} className={d.model === "M0" ? "base" : ""}>
                  <td>{lang === "ko" ? TN[d.target]?.[0] : TN[d.target]?.[1]}</td><td>{d.model}</td><td>{d.brier.toFixed(4)}</td><td>{d.bss.toFixed(3)}</td>
                  <td>{d.auc?.toFixed(3)}</td><td>{d.cal_slope?.toFixed(2)}</td><td>{d.p20?.toFixed(3)}</td>
                </tr>))}
              </tbody>
            </table>
          </div>
          {report.final && (
            <p className="note">{tr(lang, `최종 테스트(${report.final.test_season}, 1회 실행): `, `Final test (${report.final.test_season}, run once): `)}
              {Object.entries(report.final.targets).map(([k, v]) => v.model ? `${lang === "ko" ? TN[k]?.[0] : TN[k]?.[1]} BSS ${v.model.bss?.toFixed(3)}` : "").filter(Boolean).join(" · ")}</p>
          )}
        </details>
        <details className="fold">
          <summary>{tr(lang, "어떻게 계산하나", "How it works")}</summary>
          <ul className="plain">
            <li>{tr(lang, "모집단: 해당 날짜에 NBA 계약이 없는 모든 G리그 선수. 계약에 성공한 선수뿐 아니라 실패한 선수까지 전부 포함합니다.", "Population: every G League player without an NBA contract on that date — successes and failures alike.")}</li>
            <li>{tr(lang, "매주 관측 시점마다 그날 이전 경기만으로 기록을 다시 계산합니다(미래 정보 사용 금지).", "Each weekly snapshot uses only games played before that date.")}</li>
            <li>{tr(lang, "3점·자유투 성공률은 경험적 베이즈로 리그 평균 쪽으로 보정합니다. 시즌 초반 확률 구간이 넓은 이유입니다.", "3P% and FT% are shrunk toward the league mean (empirical Bayes), which is why early-season ranges are wide.")}</li>
            <li>{tr(lang, "후보 8개(기초율·유사 선수·로지스틱·LightGBM·CatBoost·생존분석·경쟁위험·앙상블)를 같은 조건에서 비교하고, 사전에 정한 규칙으로 골랐습니다.", "Eight candidates compared under identical conditions; selection rules were fixed in advance.")}</li>
            <li>{tr(lang, "투웨이 자격(NBA 4년 미만)은 NBA 출전 시즌 수로 근사합니다. 공식 서비스 연수 자료가 공개되지 않기 때문입니다.", "Two-way eligibility (<4 years of service) is approximated by NBA seasons played; official service years are not published.")}</li>
            <li>{tr(lang, "확률이 떨어져도 그대로 공개하며, 공개한 값은 고치지 않습니다.", "Falling odds are published as they are; published values are never revised.")}</li>
          </ul>
        </details>
        <details className="fold">
          <summary>{tr(lang, "알려진 한계", "Known limitations")}</summary>
          <ul className="plain">
            <li>{tr(lang, "NBA 공식 선수 이동 기록에는 Exhibit 10 계약이 따로 표시되지 않고, 방출 기록의 절반가량은 체결 기록 없이 나타납니다. 그래서 일부 선수의 계약 상태는 추정값입니다.", "The NBA transactions feed does not label Exhibit 10 deals, and about half of waivers have no matching signing row, so some contract states are inferred.")}</li>
            <li>{tr(lang, "공식 콜업 목록 중 84%가 계약 전날 '계약 없음' 상태로 재구성됩니다(연속 10일 계약 제외).", "84% of official call-ups are reconstructed as 'no contract' the day before (excluding consecutive 10-day deals).")}</li>
            <li>{tr(lang, "선발 출전 여부, 온·오프 코트 지표는 공개 경기 기록에 없어 사용하지 않습니다.", "Starts and on/off ratings are not in the public game logs and are not used.")}</li>
            <li>{tr(lang, "2025-26 최종 테스트에서 NBA 계약·데뷔 확률은 순위는 잘 맞혔지만 크기 보정이 약했습니다(보정 기울기 0.63·0.41). 데뷔 확률은 참고치입니다. 그 시즌에는 실제 계약이 예측보다 많았습니다.", "In the 2025-26 final test, contract and debut odds ranked players well but were weakly calibrated (slopes 0.63 and 0.41); treat debut odds as indicative. Actual signings exceeded predictions that season.")}</li>
            <li>{tr(lang, "7일 확률은 역사적 기초율보다 나아진 정도가 작습니다.", "7-day probabilities improve only slightly on the historical base rate.")}</li>
            <li>{tr(lang, "출전 1~3경기 선수의 높은 확률은 실제보다 높게 나오는 경향이 있습니다.", "High odds for players with 1–3 games tend to run above actual outcomes.")}</li>
            <li>{tr(lang, "일부 계약 구간이 실제보다 길게 잡히는 문제를 확인했습니다. 다음 버전(1.1)에서 별도 검증 후 고칩니다.", "Some contract spells are reconstructed as longer than they were; to be fixed in v1.1 after separate validation.")}</li>
            <li>{tr(lang, "구단별 영입 가능성은 검증하지 못해 표시하지 않습니다.", "Team-by-team signing odds are not validated and not shown.")}</li>
          </ul>
        </details>
        <details className="fold">
          <summary>{tr(lang, "데이터와 사진 출처", "Data & photo sources")}</summary>
          <ul className="plain">
            <li>NBA G League Stats (stats.gleague.nba.com) — {tr(lang, "경기·팀 기록, 선수 신상, 슈팅 좌표, 일정", "game & team logs, bios, shot locations, schedule")}</li>
            <li>NBA Player Movement (nba.com) — {tr(lang, "계약·방출·전환", "signings, waivers, conversions")}</li>
            <li>gleague.nba.com — {tr(lang, "시즌별 공식 콜업 목록, 투웨이 현황", "official call-up lists, two-way tracker")}</li>
            {photos?.items.map((p) => <li key={p.id}><a href={p.original_url} target="_blank" rel="noreferrer">{p.credit}</a> — {lang === "ko" ? p.event_ko : p.event_en} ({p.date}) · {p.license}</li>)}
          </ul>
        </details>
      </div>
    </section>
  );
}

function Footer({ latest }: { latest: Latest | null }) {
  const lang = useLang();
  return (
    <footer className="foot">
      <div className="wrap">
        <p className="foot-line">{tr(lang, "꿈은 응원하되, 확률은 데이터에 맡긴다.", "Cheer the dream. Leave the odds to the data.")}</p>
        <p>{tr(lang, "이 사이트는 NBA, NBA G리그, 구단, 선수와 관계없는 독립 데이터 기록입니다.", "An independent data project, not affiliated with the NBA, the G League, any team or the player.")}</p>
        <p>© <a href="https://raspos.github.io/databrew/">DataBrew</a> · {tr(lang, "업데이트", "Updated")} {latest ? new Date(latest.updated_at).toLocaleString(lang === "ko" ? "ko-KR" : "en-US", { timeZone: "Asia/Seoul" }) : "—"}</p>
      </div>
    </footer>
  );
}
