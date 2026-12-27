"use client";

import { useState } from "react";
import { AsTable } from "../Basics";
import { useWidth } from "./useWidth";

/** Forecast chance against how often it happened. rows: [{forecast, observed, count}] as shares; base = average share. */
export default function Reliability({ rows, base, label }) {
  const [ref, width] = useWidth();
  const [at, setAt] = useState(null);
  const height = Math.min(Math.max(width * 0.8, 240), 380);
  const [left, right, top, bottom] = [48, 12, 10, 44];
  const x = (v) => left + v * Math.max(width - left - right, 1);
  const y = (v) => top + (1 - v) * (height - top - bottom);
  const pct = (v) => `${Math.round(100 * v)}%`;
  const grid = [0, 0.25, 0.5, 0.75, 1];
  return (
    <figure className="stack">
      <div className="chart" ref={ref}>
        {width > 0 && (
          <svg height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={label}>
            {grid.map((v) => (
              <g key={v}>
                <line className={v ? "grid-line" : "axis"} x1={left} x2={width - right} y1={y(v)} y2={y(v)} />
                <text x={left - 6} y={y(v) + 4} textAnchor="end">
                  {pct(v)}
                </text>
                <text x={x(v)} y={height - bottom + 16} textAnchor={v === 1 ? "end" : "middle"}>
                  {pct(v)}
                </text>
              </g>
            ))}
            <text x={x(0.5)} y={height - 6} textAnchor="middle">
              Forecast chance
            </text>
            <line x1={x(0)} y1={y(0)} x2={x(1)} y2={y(1)} stroke="#8a8a8a" strokeWidth="1.5" strokeDasharray="5 4" />
            <line x1={x(0)} x2={x(1)} y1={y(base)} y2={y(base)} stroke="#8a8a8a" strokeWidth="1.5" strokeDasharray="2 4" />
            <polyline points={rows.map((r) => `${x(r.forecast)},${y(r.observed)}`).join(" ")} fill="none" stroke="#2370cd" strokeWidth="2" />
            {rows.map((r, i) => (
              <g key={r.forecast} onPointerEnter={() => setAt(i)} onPointerLeave={() => setAt(null)}>
                <circle cx={x(r.forecast)} cy={y(r.observed)} r="14" fill="transparent" />
                <circle cx={x(r.forecast)} cy={y(r.observed)} r={at === i ? 7 : 5} fill="#2370cd" stroke="#fff" strokeWidth="2" />
              </g>
            ))}
          </svg>
        )}
        {at !== null && rows[at] && (
          <div className="tip" style={{ top: Math.max(y(rows[at].observed) - 70, 0), ...(x(rows[at].forecast) > width / 2 ? { right: width - x(rows[at].forecast) + 14 } : { left: x(rows[at].forecast) + 14 }) }}>
            <strong>It happened in {pct(rows[at].observed)}</strong>
            <br />
            of {rows[at].count.toLocaleString("en-IN")} cases with a forecast around {pct(rows[at].forecast)}
          </div>
        )}
      </div>
      <ul className="legend">
        <li>
          <i className="line" style={{ borderColor: "#2370cd" }} /> Varsha
        </li>
        <li>
          <i className="line" style={{ borderColor: "#8a8a8a", borderTopStyle: "dashed" }} /> Perfect
        </li>
        <li>
          <i className="line" style={{ borderColor: "#8a8a8a", borderTopStyle: "dotted" }} /> Average, {pct(base)}
        </li>
      </ul>
      <AsTable columns={["Forecast chance", "It happened in", "Cases"]} rows={rows.map((r) => [pct(r.forecast), pct(r.observed), r.count.toLocaleString("en-IN")])} />
    </figure>
  );
}
