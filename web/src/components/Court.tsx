import type { Shot } from "../types";
import { useLang, tr } from "../lib";

/** Half-court shot chart from official G League shot coordinates (LOC_X/LOC_Y, tenths of feet).
 *  Made = filled orange circle, missed = hollow dark ring (shape + fill, not color alone). */
export default function Court({ shots, size = 300 }: { shots: Shot[]; size?: number }) {
  const lang = useLang();
  // coordinate space: x -250..250, y -52..418 (hoop at 0,0)
  const W = 500, H = 470;
  const tx = (x: number) => x + 250;
  const ty = (y: number) => y + 52;
  const made = shots.filter((s) => s.m === 1).length;
  return (
    <figure className="court" style={{ maxWidth: size }}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={tr(lang, `슈팅 차트: ${shots.length}개 시도 중 ${made}개 성공`, `Shot chart: ${made} of ${shots.length} made`)}>
        <rect x="0" y="0" width={W} height={H} fill="#efe7d6" />
        <g fill="none" stroke="#b9ad95" strokeWidth="2">
          <rect x="1" y="1" width={W - 2} height={H - 2} />
          <rect x={tx(-80)} y={ty(-47.5)} width="160" height="190" />
          <circle cx={tx(0)} cy={ty(142.5)} r="60" />
          <circle cx={tx(0)} cy={ty(0)} r="7.5" stroke="#D9480F" />
          <line x1={tx(-30)} y1={ty(-7.5)} x2={tx(30)} y2={ty(-7.5)} />
          <line x1={tx(-220)} y1={ty(-47.5)} x2={tx(-220)} y2={ty(92.5)} />
          <line x1={tx(220)} y1={ty(-47.5)} x2={tx(220)} y2={ty(92.5)} />
          <path d={`M ${tx(-220)} ${ty(92.5)} A 237.5 237.5 0 0 0 ${tx(220)} ${ty(92.5)}`} />
        </g>
        {shots.map((s, i) =>
          s.m === 1 ? (
            <circle key={i} cx={tx(s.x)} cy={ty(s.y)} r="9" fill="#D9480F" stroke="#efe7d6" strokeWidth="2">
              <title>{tr(lang, "성공", "Made")} · {s.d}ft · {s.z}</title>
            </circle>
          ) : (
            <circle key={i} cx={tx(s.x)} cy={ty(s.y)} r="7.5" fill="none" stroke="#3a3833" strokeWidth="2.5">
              <title>{tr(lang, "실패", "Missed")} · {s.d}ft · {s.z}</title>
            </circle>
          )
        )}
      </svg>
      <figcaption className="court-legend">
        <span><i className="dot made" /> {tr(lang, "성공", "Made")} {made}</span>
        <span><i className="dot miss" /> {tr(lang, "실패", "Missed")} {shots.length - made}</span>
        <span className="muted">{tr(lang, "G리그 공식 슈팅 좌표", "Official G League shot locations")}</span>
      </figcaption>
    </figure>
  );
}
