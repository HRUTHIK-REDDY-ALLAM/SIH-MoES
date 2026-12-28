"use client";

import { useState } from "react";
import { dayText, useSite } from "@/app/lib/site";
import { AsTable } from "../Basics";
import { ticks, useWidth } from "./useWidth";

/**
 * Rain per day as bars, the normal as a line, breaks in the monsoon as a shaded background.
 * days: [{date, rain, normal, state}] with state -1 = break, 1 = active spell; rain may be null.
 */
export default function RainChart({ days, height = 220, dark = false, table = true, marker = null, label }) {
  const { t } = useSite();
  const [ref, width] = useWidth();
  const [at, setAt] = useState(null);
  const left = 34;
  const bottom = 22;
  const top = 8;
  const plot = Math.max(width - left - 4, 10);
  const step = plot / days.length;
  const scale = ticks(Math.max(...days.map((d) => Math.max(d.rain || 0, d.normal || 0)), 4), 3);
  const max = scale.at(-1);
  const y = (v) => top + (height - top - bottom) * (1 - v / max);
  const x = (i) => left + i * step;
  const blue = dark ? "#8dbcee" : "#2370cd";
  const line = dark ? "#ffffff" : "#5f6470";
  const shade = dark ? "rgb(244 172 124 / 0.32)" : "rgb(217 100 31 / 0.16)";
  const breaks = [];
  days.forEach((d, i) => {
    if (d.state !== -1) return;
    if (breaks.length && breaks.at(-1)[1] === i - 1) breaks.at(-1)[1] = i;
    else breaks.push([i, i]);
  });
  const every = Math.max(1, Math.ceil(70 / step));
  const marks = days.map((d, i) => [i, d.date]).filter(([i, d]) => (days.length > 80 ? d.endsWith("-01") : i % every === 0 && x(i) < width - 40));
  const show = at !== null && days[at];
  const move = (e) => {
    const r = e.currentTarget.getBoundingClientRect();
    const i = Math.floor((e.clientX - r.left - left) / step);
    setAt(i >= 0 && i < days.length ? i : null);
  };
  const keys = (e) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    setAt((i) => Math.min(Math.max((i ?? -1) + (e.key === "ArrowRight" ? 1 : -1), 0), days.length - 1));
  };
  return (
    <figure className="stack">
      <div className="chart" ref={ref}>
        {width > 0 && (
          <svg height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={label} tabIndex={0} onPointerMove={move} onPointerLeave={() => setAt(null)} onKeyDown={keys} onBlur={() => setAt(null)}>
            {breaks.map(([a, b]) => (
              <rect key={a} x={x(a)} width={(b - a + 1) * step} y={top} height={height - top - bottom} fill={shade} />
            ))}
            {scale.map((v) => (
              <g key={v}>
                <line className={v ? "grid-line" : "axis"} x1={left} x2={width} y1={y(v)} y2={y(v)} />
                <text x={left - 6} y={y(v) + 4} textAnchor="end">
                  {v}
                </text>
              </g>
            ))}
            {days.map((d, i) => d.rain > 0 && <rect key={d.date} x={x(i) + step * 0.12} width={Math.max(Math.min(step * 0.76, 24), 0.8)} y={y(d.rain)} height={y(0) - y(d.rain)} rx={Math.min(step * 0.2, 3)} fill={blue} opacity={at === null || at === i ? 1 : 0.6} />)}
            <polyline points={days.map((d, i) => `${(x(i) + step / 2).toFixed(1)},${y(d.normal || 0).toFixed(1)}`).join(" ")} fill="none" stroke={line} strokeWidth="2" strokeLinejoin="round" />
            {marks.map(([i, d]) => (
              <text key={d} x={x(i)} y={height - 5}>
                {days.length > 80 ? t.monthsShort[Number(d.slice(5, 7)) - 1] : `${Number(d.slice(8))} ${t.monthsShort[Number(d.slice(5, 7)) - 1]}`}
              </text>
            ))}
            {marker !== null && <line x1={x(marker)} x2={x(marker)} y1={0} y2={height - bottom} stroke={dark ? "#fff" : "#150202"} strokeWidth="2" />}
            {show && <line x1={x(at) + step / 2} x2={x(at) + step / 2} y1={top} y2={y(0)} stroke={line} />}
          </svg>
        )}
        {show && (
          <div className="tip" style={{ top: 0, ...(x(at) > width / 2 ? { right: width - x(at) + 10 } : { left: x(at) + step + 10 }) }}>
            <strong>
              {show.rain === null ? "–" : show.rain} {t.mm}
            </strong>
            <br />
            {dayText(t, show.date)}, {t.usualIs.replace("{n}", show.normal ?? "–")} {t.mm}
            {show.state === -1 && (
              <>
                <br />
                {t.season.break}
              </>
            )}
            {show.state === 1 && (
              <>
                <br />
                {t.season.active}
              </>
            )}
          </div>
        )}
      </div>
      <ul className="legend">
        <li>
          <i style={{ background: blue }} /> {t.season.rain}
        </li>
        <li>
          <i className="line" style={{ borderColor: line }} /> {t.season.normal}
        </li>
        {breaks.length > 0 && (
          <li>
            <i style={{ background: shade }} /> {t.season.break}
          </li>
        )}
      </ul>
      {table && <AsTable columns={["", `${t.season.rain} (${t.mm})`, `${t.usual} (${t.mm})`]} rows={days.map((d) => [dayText(t, d.date), d.rain, d.normal])} />}
    </figure>
  );
}
