// 그래프. 외부 라이브러리 없이 SVG로 그립니다.
import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { fmt, ms, pct, sig } from "../lib/format";
import type { Series } from "../lib/types";

const C = { blue: "#0972D3", red: "#D91515", orange: "#C9580A", band: "#F4E3C1", grid: "#E9EBED", axis: "#D5DBE1", gray: "#B4BEC9" };
const PAD = { left: 46, right: 12, top: 10, bottom: 24 };

/** 그래프가 놓인 칸의 너비를 따라가도록 */
function useWidth(): [React.RefObject<HTMLDivElement | null>, number] {
  const ref = useRef<HTMLDivElement | null>(null);
  const [width, setWidth] = useState(640);
  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    const update = () => setWidth(Math.max(240, node.clientWidth));
    update();
    const observer = new ResizeObserver(update);
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  return [ref, width];
}

/** 보기 좋은 눈금 (1, 2, 5 단위) */
function ticks(lo: number, hi: number, count = 4): number[] {
  const span = hi - lo || 1;
  const raw = span / count;
  const power = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 5, 10].map((m) => m * power).find((s) => s >= raw) ?? raw;
  const out: number[] = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-6; v += step) out.push(Number(v.toFixed(10)));
  return out;
}

function timeTicks(lo: number, hi: number, width: number): number[] {
  const count = Math.max(2, Math.floor(width / 110));
  const steps = [1, 5, 10, 15, 30, 60, 120, 180, 360, 720, 1440].map((m) => m * 60000);
  const step = steps.find((s) => (hi - lo) / s <= count) ?? steps[steps.length - 1];
  const out: number[] = [];
  for (let t = Math.ceil(lo / step) * step; t <= hi; t += step) out.push(t);
  return out;
}

interface Tip { x: number; y: number; text: ReactNode }

function Frame({ height, children, tip, onMove, onLeave, label }: {
  height: number; children: (width: number) => ReactNode; tip: Tip | null; label: string;
  onMove?: (x: number, width: number) => void; onLeave?: () => void;
}) {
  const [ref, width] = useWidth();
  return (
    <div className="chart" ref={ref} onMouseLeave={onLeave}
         onMouseMove={(e) => onMove?.(e.clientX - e.currentTarget.getBoundingClientRect().left, width)}>
      <svg viewBox={`0 0 ${width} ${height}`} height={height} role="img" aria-label={label}>{children(width)}</svg>
      {tip && <div className="tip" style={{ left: Math.min(Math.max(tip.x, 70), width - 70), top: tip.y }}>{tip.text}</div>}
    </div>
  );
}

/** 지표 하나의 추이 + 평소 범위 상한(점선) + 탐지된 시점(빨간 점) + 실제 장애 구간(음영) */
export function MetricChart({ series, metric, label, percent = true, aggMinutes = 1, height = 210 }: {
  series: Series; metric: string; label: string; percent?: boolean; aggMinutes?: number; height?: number;
}) {
  const [at, setAt] = useState<{ i: number; x: number } | null>(null);
  const hover = at ? at.i : null;
  const times = series.time.map(ms);
  const values = (series[metric] as (number | null)[]) ?? [];
  const upper = (series[`upper_${metric}`] as (number | null)[]) ?? [];
  const over = (series[`over_${metric}`] as boolean[]) ?? [];
  const show = (v: number | null | undefined) => (percent ? pct(v) : sig(v));
  if (times.length < 2) return <div className="empty">이 구간에 그릴 데이터가 아직 부족합니다.</div>;

  const numbers = [...values, ...upper].filter((v): v is number => v !== null && Number.isFinite(v));
  const lo0 = Math.min(...numbers), hi0 = Math.max(...numbers);
  const margin = (hi0 - lo0) * 0.1 || Math.abs(hi0) * 0.1 || 0.01;
  const lo = Math.max(lo0 - margin, lo0 >= 0 ? 0 : -Infinity), hi = hi0 + margin;
  const t0 = times[0], t1 = times[times.length - 1];
  const plotH = height - PAD.top - PAD.bottom;

  return (
    <Frame height={height} label={`${label} 추이`} onLeave={() => setAt(null)}
           tip={hover === null || !at ? null : {
             x: at.x, y: 2,
             text: <>{fmt(times[hover], "MM-DD HH:mm")} · {show(values[hover])}{over[hover] ? " 기준 초과" : ""} (상한 {show(upper[hover])})</>,
           }}
           onMove={(x, width) => {
             const t = t0 + ((x - PAD.left) / (width - PAD.left - PAD.right)) * (t1 - t0);
             let best = 0;
             for (let i = 1; i < times.length; i++) if (Math.abs(times[i] - t) < Math.abs(times[best] - t)) best = i;
             setAt({ i: best, x });
           }}>
      {(width) => {
        const X = (t: number) => PAD.left + ((t - t0) / (t1 - t0 || 1)) * (width - PAD.left - PAD.right);
        const Y = (v: number) => PAD.top + (1 - (v - lo) / (hi - lo || 1)) * plotH;
        const path = (data: (number | null)[]) => {
          let d = "", pen = false;
          data.forEach((v, i) => {
            if (v === null) { pen = false; return; }
            d += `${pen ? "L" : "M"}${X(times[i]).toFixed(1)},${Y(v).toFixed(1)}`;
            pen = true;
          });
          return d;
        };
        return (
          <>
            {series.label_runs.map(([start, end]) => {
              const x1 = Math.max(X(ms(start)), PAD.left), x2 = Math.min(X(ms(end) + aggMinutes * 60000), width - PAD.right);
              return x2 > x1 ? <rect key={start} x={x1} y={PAD.top} width={x2 - x1} height={plotH} fill={C.band} opacity="0.7" /> : null;
            })}
            {ticks(lo, hi).map((v) => (
              <g key={v}>
                <line x1={PAD.left} x2={width - PAD.right} y1={Y(v)} y2={Y(v)} stroke={C.grid} />
                <text x={PAD.left - 6} y={Y(v) + 4} textAnchor="end">{percent ? pct(v, 0) : sig(v)}</text>
              </g>
            ))}
            <line x1={PAD.left} x2={width - PAD.right} y1={height - PAD.bottom} y2={height - PAD.bottom} stroke={C.axis} />
            {timeTicks(t0, t1, width).map((t) => (
              <text key={t} x={X(t)} y={height - 7} textAnchor="middle">{fmt(t, t1 - t0 > 86400000 ? "MM-DD HH:mm" : "HH:mm")}</text>
            ))}
            <path d={path(upper)} fill="none" stroke={C.orange} strokeWidth="1.3" strokeDasharray="5 4" />
            <path d={path(values)} fill="none" stroke={C.blue} strokeWidth="1.8" strokeLinejoin="round" />
            {values.map((v, i) => (over[i] && v !== null ? <circle key={i} cx={X(times[i])} cy={Y(v)} r="3.4" fill={C.red} /> : null))}
            {hover !== null && values[hover] !== null && (
              <>
                <line x1={X(times[hover])} x2={X(times[hover])} y1={PAD.top} y2={height - PAD.bottom} stroke="#8C96A3" strokeDasharray="2 3" />
                <circle cx={X(times[hover])} cy={Y(values[hover] as number)} r="4" fill="#fff" stroke={over[hover] ? C.red : C.blue} strokeWidth="2" />
              </>
            )}
          </>
        );
      }}
    </Frame>
  );
}

/** 막대 그래프. 계열이 여러 개면 쌓아서 그림 */
export function BarChart({ labels, groups, height = 240, unit = "", label }: {
  labels: string[]; groups: { name: string; color: string; values: number[] }[]; height?: number; unit?: string; label: string;
}) {
  const [at, setAt] = useState<{ i: number; x: number } | null>(null);
  const hover = at ? at.i : null;
  if (!labels.length) return <div className="empty">표시할 내용이 없습니다.</div>;
  const totals = labels.map((_, i) => groups.reduce((sum, g) => sum + (g.values[i] || 0), 0));
  const top = Math.max(1, ...totals);
  const marks = ticks(0, top, Math.min(4, top)).filter((v) => Number.isInteger(v));
  const plotH = height - PAD.top - PAD.bottom;
  return (
    <Frame height={height} label={label} onLeave={() => setAt(null)}
           tip={hover === null || !at ? null : { x: at.x, y: 2, text: <>{labels[hover]} · {groups.map((g) => `${groups.length > 1 ? g.name + " " : ""}${g.values[hover]}${unit}`).join(", ")}</> }}
           onMove={(x, width) => {
             const i = Math.floor(((x - PAD.left) / (width - PAD.left - PAD.right)) * labels.length);
             setAt(i >= 0 && i < labels.length ? { i, x } : null);
           }}>
      {(width) => {
        const slot = (width - PAD.left - PAD.right) / labels.length;
        const Y = (v: number) => PAD.top + (1 - v / top) * plotH;
        const every = Math.max(1, Math.ceil(labels.length / Math.max(2, Math.floor(width / 90))));
        return (
          <>
            {marks.map((v) => (
              <g key={v}>
                <line x1={PAD.left} x2={width - PAD.right} y1={Y(v)} y2={Y(v)} stroke={C.grid} />
                <text x={PAD.left - 6} y={Y(v) + 4} textAnchor="end">{v}</text>
              </g>
            ))}
            {labels.map((text, i) => {
              let base = 0;
              return (
                <g key={i} opacity={hover === null || hover === i ? 1 : 0.55}>
                  {groups.map((g) => {
                    const v = g.values[i] || 0, y = Y(base + v), h = Y(base) - y;
                    base += v;
                    return h > 0 ? <rect key={g.name} x={PAD.left + i * slot + Math.min(1, slot * 0.1)} width={Math.max(1, slot - Math.min(2, slot * 0.2))} y={y} height={h} fill={g.color} /> : null;
                  })}
                  {i % every === 0 && <text x={PAD.left + (i + 0.5) * slot} y={height - 7} textAnchor="middle">{text}</text>}
                </g>
              );
            })}
            <line x1={PAD.left} x2={width - PAD.right} y1={height - PAD.bottom} y2={height - PAD.bottom} stroke={C.axis} />
          </>
        );
      }}
    </Frame>
  );
}

/** 숫자 x축의 꺾은선 (K값에 따른 F1) */
export function LineChart({ lines, height = 230, xLabel, label }: {
  lines: { name: string; color: string; points: [number, number][] }[]; height?: number; xLabel: string; label: string;
}) {
  const all = lines.flatMap((l) => l.points);
  if (!all.length) return null;
  const x0 = Math.min(...all.map((p) => p[0])), x1 = Math.max(...all.map((p) => p[0]));
  const y1 = Math.max(...all.map((p) => p[1])) * 1.1 || 1;
  const plotH = height - PAD.top - PAD.bottom - 14;
  return (
    <Frame height={height} tip={null} label={label}>
      {(width) => {
        const X = (v: number) => PAD.left + ((v - x0) / (x1 - x0 || 1)) * (width - PAD.left - PAD.right - 10);
        const Y = (v: number) => PAD.top + (1 - v / y1) * plotH;
        return (
          <>
            {ticks(0, y1).map((v) => (
              <g key={v}>
                <line x1={PAD.left} x2={width - PAD.right} y1={Y(v)} y2={Y(v)} stroke={C.grid} />
                <text x={PAD.left - 6} y={Y(v) + 4} textAnchor="end">{v.toFixed(1)}</text>
              </g>
            ))}
            {[...new Set(all.map((p) => p[0]))].map((v) => <text key={v} x={X(v)} y={PAD.top + plotH + 16} textAnchor="middle">{v}</text>)}
            <text x={(width + PAD.left) / 2} y={height - 3} textAnchor="middle">{xLabel}</text>
            {lines.map((line) => (
              <g key={line.name}>
                <polyline points={line.points.map(([x, y]) => `${X(x)},${Y(y)}`).join(" ")} fill="none" stroke={line.color} strokeWidth="2" />
                {line.points.map(([x, y]) => (
                  <circle key={x} cx={X(x)} cy={Y(y)} r="4" fill={line.color}><title>{`${line.name}, K=${x}: F1 ${y.toFixed(3)}`}</title></circle>
                ))}
              </g>
            ))}
          </>
        );
      }}
    </Frame>
  );
}

export function ChartLegend({ items }: { items: { name: string; color: string }[] }) {
  return (
    <div className="legend">
      {items.map((item) => <span key={item.name}><i style={{ width: 12, height: 12, background: item.color, borderRadius: 2 }} />{item.name}</span>)}
    </div>
  );
}

/** 표 안의 작은 추이선 */
export function Sparkline({ values, upper }: { values: (number | null)[]; upper: number | null }) {
  const data = values.filter((v): v is number => v !== null);
  if (data.length < 2) return null;
  const bounds = upper === null ? data : [...data, upper];
  const lo = Math.min(...bounds), span = Math.max(...bounds) - lo || 1;
  const y = (v: number) => 22 - ((v - lo) / span) * 20;
  return (
    <svg className="spark" viewBox="0 0 130 24" preserveAspectRatio="none" aria-hidden="true">
      {upper !== null && <line x1="0" x2="130" y1={y(upper)} y2={y(upper)} stroke={C.orange} strokeWidth="1" strokeDasharray="3 3" />}
      <polyline points={data.map((v, i) => `${((i / (data.length - 1)) * 130).toFixed(1)},${y(v).toFixed(1)}`).join(" ")} fill="none" stroke={C.blue} strokeWidth="1.5" />
    </svg>
  );
}

/** 전체 서비스를 한꺼번에 볼 때 쓰는 작은 그래프 */
export function MiniChart({ times, values, over, upper, start, end }: {
  times: string[]; values: (number | null)[]; over: boolean[]; upper: number | null; start: number; end: number;
}) {
  const data = values.filter((v): v is number => v !== null);
  if (data.length < 2) return <svg viewBox="0 0 200 64" />;
  const bounds = upper === null ? data : [...data, upper];
  const lo0 = Math.min(...bounds), hi0 = Math.max(...bounds);
  const margin = (hi0 - lo0) * 0.12 || 0.01, lo = lo0 - margin, hi = hi0 + margin;
  const x = (t: string) => ((ms(t) - start) / (end - start || 1)) * 200;
  const y = (v: number) => 62 - ((v - lo) / (hi - lo)) * 60;
  const points = times.map((t, i) => (values[i] === null ? null : `${x(t).toFixed(1)},${y(values[i] as number).toFixed(1)}`)).filter(Boolean).join(" ");
  return (
    <svg viewBox="0 0 200 64" preserveAspectRatio="none" aria-hidden="true">
      {upper !== null && <line x1="0" x2="200" y1={y(upper)} y2={y(upper)} stroke={C.orange} strokeWidth="1" strokeDasharray="4 3" vectorEffect="non-scaling-stroke" />}
      <polyline points={points} fill="none" stroke={C.blue} strokeWidth="1.6" vectorEffect="non-scaling-stroke" />
      {times.map((t, i) => (over[i] && values[i] !== null ? <circle key={t} cx={x(t)} cy={y(values[i] as number)} r="2.6" fill={C.red} /> : null))}
    </svg>
  );
}

export const COLORS = C;
