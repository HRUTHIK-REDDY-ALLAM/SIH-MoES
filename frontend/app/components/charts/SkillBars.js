"use client";

import { useWidth } from "./useWidth";

const show = (v) => `${v < 0 ? "−" : ""}${Math.abs(Math.round(100 * v))}%`;

/** One bar per week with a 90% range. rows: [{label, value, low, high}] as shares (0.17 = 17% better). */
export default function SkillBars({ rows, label }) {
  const [ref, width] = useWidth();
  const height = 240;
  const [left, right, top, bottom] = [44, 8, 22, 26];
  const high = Math.ceil(Math.max(0.1, ...rows.map((r) => r.high)) * 10) / 10;
  const low = Math.floor(Math.min(0, ...rows.map((r) => r.low)) * 20) / 20;
  const y = (v) => top + ((high - v) / (high - low)) * (height - top - bottom);
  const step = Math.max(width - left - right, 1) / rows.length;
  const marks = [];
  for (let v = 0; v <= high + 1e-9; v += 0.1) marks.push(v);
  return (
    <figure className="chart" ref={ref}>
      {width > 0 && (
        <svg height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${label}: ${rows.map((r) => `${r.label} ${show(r.value)}`).join(", ")}`}>
          {marks.map((v) => (
            <g key={v}>
              <line className={v ? "grid-line" : "axis"} x1={left} x2={width - right} y1={y(v)} y2={y(v)} />
              <text x={left - 6} y={y(v) + 4} textAnchor="end">
                {show(v)}
              </text>
            </g>
          ))}
          {rows.map((r, i) => {
            const cx = left + step * (i + 0.5);
            const w = Math.min(step * 0.34, 24);
            const [a, b] = [Math.max(r.value, 0), Math.min(r.value, 0)];
            return (
              <g key={r.label}>
                <title>{`${r.label}: ${show(r.value)} better than the usual chance, 90% range ${show(r.low)} to ${show(r.high)}`}</title>
                <rect x={cx - step / 2} y={top} width={step} height={height - top - bottom} fill="transparent" />
                <rect x={cx - w / 2} y={y(a)} width={w} height={Math.max(y(b) - y(a), 1)} fill="#2370cd" rx="3" />
                <line x1={cx} x2={cx} y1={y(r.high)} y2={y(r.low)} stroke="#150202" strokeWidth="1.5" />
                <line x1={cx - 5} x2={cx + 5} y1={y(r.high)} y2={y(r.high)} stroke="#150202" strokeWidth="1.5" />
                <line x1={cx - 5} x2={cx + 5} y1={y(r.low)} y2={y(r.low)} stroke="#150202" strokeWidth="1.5" />
                <text className="strong" x={cx + w / 2 + 6} y={y(a) + 4}>
                  {show(r.value)}
                </text>
                <text x={cx} y={height - 6} textAnchor="middle">
                  {r.label}
                </text>
              </g>
            );
          })}
        </svg>
      )}
    </figure>
  );
}
