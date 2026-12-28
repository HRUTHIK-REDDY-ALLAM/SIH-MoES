"use client";

import { useState } from "react";
import { AsTable } from "../Basics";
import { ticks, useWidth } from "./useWidth";

/**
 * Lines over a shared axis. series: [{name, color, values, dashed}]; labels: one text per point.
 * A dashed line is a reference in the colour of its series and has no legend entry of its own (see `note`).
 */
export default function Lines({ labels, series, unit = "%", height = 220, label, note, max = null, shade = [], table = true }) {
  const [ref, width] = useWidth();
  const [at, setAt] = useState(null);
  const n = labels.length;
  const [left, right, top, bottom] = [40, 10, 10, 24];
  const scale = ticks(max ?? Math.max(...series.flatMap((s) => s.values.filter((v) => v !== null))), 4);
  const high = scale.at(-1);
  const x = (i) => left + (i / Math.max(n - 1, 1)) * Math.max(width - left - right, 1);
  const y = (v) => top + (height - top - bottom) * (1 - v / high);
  const every = Math.max(1, Math.ceil(n / Math.max(Math.floor(width / 90), 1)));
  const move = (e) => {
    const r = e.currentTarget.getBoundingClientRect();
    setAt(Math.min(Math.max(Math.round(((e.clientX - r.left - left) / (width - left - right)) * (n - 1)), 0), n - 1));
  };
  const keys = (e) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    setAt((i) => Math.min(Math.max((i ?? -1) + (e.key === "ArrowRight" ? 1 : -1), 0), n - 1));
  };
  const text = (v) => (v === null ? "–" : unit === "%" ? `${v}%` : `${v} ${unit}`);
  return (
    <figure className="stack">
      <div className="chart" ref={ref}>
        {width > 0 && (
          <svg height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={label} tabIndex={0} onPointerMove={move} onPointerLeave={() => setAt(null)} onKeyDown={keys} onBlur={() => setAt(null)}>
            {shade.map(([a, b]) => (
              <rect key={a} x={x(a - 0.5)} width={x(b + 0.5) - x(a - 0.5)} y={top} height={height - top - bottom} fill="rgb(217 100 31 / 0.16)" />
            ))}
            {scale.map((v) => (
              <g key={v}>
                <line className={v ? "grid-line" : "axis"} x1={left} x2={width - right} y1={y(v)} y2={y(v)} />
                <text x={left - 6} y={y(v) + 4} textAnchor="end">
                  {v}
                  {unit === "%" ? "%" : ""}
                </text>
              </g>
            ))}
            {labels.map((l, i) => i % every === 0 && (
              <text key={i} x={x(i)} y={height - 6} textAnchor={i === 0 ? "start" : "middle"}>
                {l}
              </text>
            ))}
            {series.map((s) => (
              <polyline key={s.name} points={s.values.map((v, i) => (v === null ? null : `${x(i).toFixed(1)},${y(v).toFixed(1)}`)).filter(Boolean).join(" ")} fill="none" stroke={s.color} strokeWidth={s.dashed ? 1.5 : 2} strokeDasharray={s.dashed ? "5 4" : undefined} strokeLinejoin="round" />
            ))}
            {at !== null && (
              <g>
                <line className="axis" x1={x(at)} x2={x(at)} y1={top} y2={y(0)} />
                {series.map((s) => !s.dashed && s.values[at] !== null && <circle key={s.name} cx={x(at)} cy={y(s.values[at])} r="4.5" fill={s.color} stroke="#fff" strokeWidth="2" />)}
              </g>
            )}
          </svg>
        )}
        {at !== null && (
          <div className="tip" style={{ top: 0, ...(x(at) > width / 2 ? { right: width - x(at) + 12 } : { left: x(at) + 12 }) }}>
            {labels[at]}
            {series.map((s) => (
              <div key={s.name}>
                <strong>{text(s.values[at])}</strong> {s.name}
              </div>
            ))}
          </div>
        )}
      </div>
      <ul className="legend">
        {series.map((s) => !s.dashed && (
          <li key={s.name}>
            <i className="line" style={{ borderColor: s.color }} /> {s.name}
          </li>
        ))}
        {note && <li className="soft">{note}</li>}
      </ul>
      {table && <AsTable columns={["", ...series.map((s) => s.name)]} rows={labels.map((l, i) => [l, ...series.map((s) => text(s.values[i]))])} />}
    </figure>
  );
}
