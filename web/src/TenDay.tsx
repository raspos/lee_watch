import { tr, useData, useLang, pct, fmtDate } from "./lib";
import type { Latest } from "./types";

type Data = {
  data_date: string; window_start: string; days_to_start: number;
  base: { rate: number; lo: number; hi: number; signed: number; player_seasons: number } | null;
};

/** 10-day contracts: the observed historical rate, not a forecast for Lee (docs/ten-day-protocol.md). */
export default function TenDay({ latest }: { latest: Latest | null }) {
  const lang = useLang();
  const d = useData<Data>("ten-day.json");
  if (!d?.base || !latest || d.data_date !== latest.data_date) return null;
  const b = d.base, start = fmtDate(d.window_start, lang);
  return (
    <section className="sec light tight" id="ten-day"><div className="wrap">
      <div className="tenday">
        <div>
          <h2 className="sec-title"><span>10-DAY CONTRACT</span>{tr(lang, "10일 계약, 얼마나 나왔나", "How often 10-day deals happen")}</h2>
          <div className="td-num">{pct(b.rate, 1)}</div>
          <p className="td-sub">{tr(lang, "과거 같은 시점 미계약 G리그 선수의 실제 10일 계약 비율", "Past unsigned G League players at this point who then signed one")}</p>
        </div>
        <dl className="td-side">
          <div><dt>{tr(lang, `${start} 계약 시작`, `Opens ${start}`)}</dt><dd>{d.days_to_start > 0 ? `D-${d.days_to_start}` : tr(lang, "진행 중", "Open")}</dd></div>
          <div><dt>{tr(lang, "계약 / 전체 선수-시즌 (2017-18 이후)", "Signed / player-seasons (since 2017-18)")}</dt><dd>{`${b.signed} / ${b.player_seasons.toLocaleString()}`}</dd></div>
        </dl>
        <p className="note td-note"><b>{tr(lang, "이현중 개인의 확률이 아닙니다.", "This is not Lee's own probability.")}</b> {tr(lang, "개인 예측 모형은 검증을 통과하지 못해 공개하지 않습니다.", "The player-level model failed validation and is not published.")} <a href="https://github.com/raspos/lee_watch/blob/main/docs/ten-day-protocol.md" target="_blank" rel="noreferrer">{tr(lang, "검증 결과", "Validation")}</a></p>
      </div>
    </div></section>
  );
}
