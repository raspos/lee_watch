import { useMemo, useState } from "react";
import { tr, useLang } from "./lib";
import Chart, { C } from "./components/Chart";

type EdgeRow = { key: string; ko: string; en: string; lower_better: boolean; fmt: "pct" | "n1"; min_basis: string; min_value: number;
  lee: number | null; qualified: boolean; values: number[]; guard: number[] };
type Pt = { id: number; name: string; team: string; x: number; y: number; m: number; a: number; gp: number; pts36: number; g: number };
export type EdgeData = { edge?: EdgeRow[]; scatter?: Pt[]; edge_meta?: { date: string; lee_position: string; scatter_min: string; n_scatter: number } };

const LEE = 1631253;
const fmt = (v: number | null | undefined, f: string) => (v == null ? "—" : f === "pct" ? `${(v * 100).toFixed(1)}%` : v.toFixed(1));

function stats(row: EdgeRow, guardsOnly: boolean) {
  const vals = row.values.filter((_, i) => !guardsOnly || row.guard[i] === 1);
  const n = vals.length;
  const sorted = [...vals].sort((a, b) => a - b);
  const median = n ? (n % 2 ? sorted[(n - 1) / 2] : (sorted[n / 2 - 1] + sorted[n / 2]) / 2) : null;
  let top: number | null = null;
  if (row.lee != null && n && row.qualified) {
    const worse = vals.filter((v) => (row.lower_better ? v > row.lee! : v < row.lee!)).length;
    const ties = vals.filter((v) => v === row.lee).length;
    const better = (worse + 0.5 * ties) / n; // share of players Lee is better than
    top = Math.max(1, Math.round(100 * (1 - better)));
  }
  return { vals, n, median, top, lo: sorted[Math.floor(0.02 * (n - 1))], hi: sorted[Math.ceil(0.98 * (n - 1))] };
}

function Strip({ row, guardsOnly }: { row: EdgeRow; guardsOnly: boolean }) {
  const lang = useLang();
  const s = stats(row, guardsOnly);
  if (!s.n || s.lo == null || s.hi == null) return null;
  const lo = Math.min(s.lo, row.lee ?? s.lo), hi = Math.max(s.hi, row.lee ?? s.hi);
  const X = (v: number) => { const t = (Math.min(Math.max(v, lo), hi) - lo) / (hi - lo || 1); return 4 + 92 * (row.lower_better ? 1 - t : t); };
  const jit = (i: number) => 8 + ((i * 37) % 26);
  const strong = s.top != null && s.top <= 25, weak = s.top != null && s.top >= 75;
  return (
    <div className="strip">
      <div className="strip-head">
        <span className="strip-k">{lang === "ko" ? row.ko : row.en}</span>
        <span className="strip-v">{fmt(row.lee, row.fmt)}</span>
        <span className={`strip-top ${strong ? "hi" : weak ? "lo" : ""}`}>{s.top == null ? tr(lang, "기준 미달", "Not qualified") : tr(lang, `상위 ${s.top}%`, `Top ${s.top}%`)}</span>
      </div>
      <div className="strip-plot" role="img" aria-label={`${lang === "ko" ? row.ko : row.en}: ${fmt(row.lee, row.fmt)}, ${tr(lang, "중앙값", "median")} ${fmt(s.median, row.fmt)}`}>
        {s.vals.map((v, i) => <i key={i} className="sd" style={{ left: `${X(v)}%`, top: `${jit(i)}px` }} />)}
        {s.median != null && <i className="smed" style={{ left: `${X(s.median)}%` }} />}
        {row.lee != null && <i className="slee" style={{ left: `${X(row.lee)}%` }} title={`${fmt(row.lee, row.fmt)}`} />}
      </div>
      <div className="strip-foot">
        <span>{tr(lang, "← 하위", "← lower")}</span>
        <span>{tr(lang, "중앙값", "Median")} {fmt(s.median, row.fmt)} · n={s.n}</span>
        <span>{tr(lang, "상위 →", "higher →")}</span>
      </div>
    </div>
  );
}

export function Edge({ data }: { data: EdgeData | null }) {
  const lang = useLang();
  const [guards, setGuards] = useState(false);
  const rows = data?.edge || [];
  const cards = useMemo(() => rows.map((r) => ({ r, s: stats(r, guards) })).filter((x) => x.s.top != null && x.s.top <= 40)
    .sort((a, b) => a.s.top! - b.s.top!).slice(0, 3), [rows, guards]);
  const pts = (data?.scatter || []).filter((p) => !guards || p.g === 1);
  const option = useMemo(() => {
    if (!pts.length) return null;
    const med = (a: number[]) => { const s = [...a].sort((x, y) => x - y); const n = s.length; return n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2; };
    const mx = med(pts.map((p) => p.x)), my = med(pts.map((p) => p.y));
    const lee = pts.find((p) => p.id === LEE);
    const tip = (p: Pt) => `<b>${p.name}</b> · ${p.team}<br/>3P ${p.m}/${p.a} (${(100 * p.y).toFixed(1)}%)<br/>${tr(lang, "36분당 3점 시도", "3PA per 36")} ${p.x.toFixed(1)} · ${p.gp}${tr(lang, "경기", " GP")} · ${tr(lang, "36분당", "per 36")} ${p.pts36}${tr(lang, "득점", " pts")}`;
    return {
      animation: false,
      grid: { left: 46, right: 18, top: 18, bottom: 42 },
      tooltip: { trigger: "item", backgroundColor: "#141414", borderWidth: 0, textStyle: { color: "#f6f2e9" }, formatter: (q: any) => tip(q.data.p) },
      xAxis: { type: "value", name: tr(lang, "36분당 3점슛 시도", "3PA per 36"), nameLocation: "middle", nameGap: 28, min: 0, splitLine: { lineStyle: { color: C.grid } }, axisLabel: { color: C.muted } },
      yAxis: { type: "value", name: tr(lang, "3점슛 성공률", "3P%"), min: (v: any) => Math.max(0, Math.floor(v.min * 10) / 10), max: (v: any) => Math.min(1, Math.ceil(v.max * 10) / 10),
        splitLine: { lineStyle: { color: C.grid } }, axisLabel: { color: C.muted, formatter: (v: number) => `${Math.round(v * 100)}%` } },
      series: [
        { type: "scatter", symbolSize: 7, itemStyle: { color: "rgba(85,82,76,.38)" }, emphasis: { itemStyle: { color: C.ink } },
          data: pts.filter((p) => p.id !== LEE).map((p) => ({ value: [p.x, p.y], p })),
          markLine: { symbol: "none", silent: true, lineStyle: { color: C.muted, type: "dashed", width: 1 },
            label: { color: C.ink2, fontSize: 10, formatter: (q: any) => q.name },
            data: [{ xAxis: mx, name: tr(lang, "중앙값", "median") }, { yAxis: my, name: tr(lang, "중앙값", "median") }] } },
        ...(lee ? [{ type: "scatter", symbolSize: 18, z: 10, itemStyle: { color: C.tw, borderColor: "#fff", borderWidth: 2 },
          label: { show: true, position: "right", formatter: tr(lang, "이현중", "Lee"), color: C.ink, fontWeight: 800, fontSize: 13 },
          data: [{ value: [lee.x, lee.y], p: lee }] }] : []),
      ],
    };
  }, [pts, lang]);
  if (!rows.length) return null;
  const meta = data?.edge_meta;
  return (
    <section className="sec light" id="compete">
      <div className="wrap">
        <div className="edge-top">
          <h2 className="sec-title"><span>THE EDGE</span>{tr(lang, "이현중의 경쟁력", "Lee's edge")}</h2>
          <div className="seg" role="group" aria-label={tr(lang, "비교 대상", "Compare with")}>
            <button aria-pressed={!guards} onClick={() => setGuards(false)}>{tr(lang, "G리그 전체", "All G League")}</button>
            <button aria-pressed={guards} onClick={() => setGuards(true)} title={tr(lang, "G리그 공식 선수 색인의 포지션에 G가 들어간 선수(G·G-F·F-G). 이현중은 G로 등록.", "Players whose official G League index position includes G (G, G-F, F-G). Lee is listed as G.")}>{tr(lang, "같은 포지션(가드)", "Guards")}</button>
          </div>
        </div>
        <div className="edge-cards">
          {cards.map(({ r, s }) => (
            <div className="edge-card" key={r.key}>
              <span className="ec-k">{lang === "ko" ? r.ko : r.en}</span>
              <b className="ec-v">{fmt(r.lee, r.fmt)}</b>
              <span className="ec-top">{tr(lang, `상위 ${s.top}%`, `Top ${s.top}%`)}</span>
              <span className="ec-n">{tr(lang, `중앙값 ${fmt(s.median, r.fmt)} · ${s.n}명 중`, `median ${fmt(s.median, r.fmt)} · of ${s.n}`)}</span>
            </div>
          ))}
        </div>
        <div className="strips">{rows.map((r) => <Strip key={r.key} row={r} guardsOnly={guards} />)}</div>
        <p className="note">{tr(lang, "비교 대상: 이번 시즌 G리그 출전 선수 전원(NBA 투웨이 계약 선수 포함) · 3점슛 성공률은 3점 시도 15개 이상, 나머지는 출전 60분 이상이라 표본 수가 다름", "Pool: every 2026-27 G League player (two-way players included) · 3P% needs 15+ 3PA, other stats 60+ minutes, so sample sizes differ")}</p>
        <h3 className="edge-h3">{tr(lang, "슈터로서의 위치", "As a shooter")}</h3>
        {option && <Chart option={option} height={380} label={tr(lang, "3점슛 시도량과 성공률", "Three-point volume and accuracy")} />}
        <p className="note">{tr(lang, `이번 시즌 G리그 · 3점슛 시도 15개·출전 60분 이상 ${pts.length}명 · 점을 누르면 선수 기록 · 기준일 ${meta?.date ?? ""}`, `2026-27 G League · 15+ 3PA and 60+ minutes, ${pts.length} players · tap a dot for details · as of ${meta?.date ?? ""}`)}</p>
      </div>
    </section>
  );
}
