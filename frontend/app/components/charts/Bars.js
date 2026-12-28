"use client";

import { useSite } from "@/app/lib/site";

/**
 * Horizontal bars with a thin mark for the usual value.
 * rows: [{key, label, value, usual, color}]; `mark` puts the same mark on every bar and `markLabel` explains it.
 */
export function ValueBars({ rows, unit = "%", max = 100, color = "#2370cd", mark = null, markLabel }) {
  const { t } = useSite();
  const at = (v) => `${Math.min((v / max) * 100, 100)}%`;
  return (
    <div className="stack">
      <div className="bars">
        {rows.map((r) => {
          const line = mark ?? r.usual ?? null;
          return (
            <div className="bar" key={r.key} title={r.usual === null || r.usual === undefined ? undefined : t.usualIs.replace("{n}", r.usual + (unit === "%" ? "%" : ` ${unit}`))}>
              <span>{r.label}</span>
              <div>
                <i style={{ width: at(r.value ?? 0), background: r.color || color }} />
                {line !== null && <u style={{ left: at(line) }} />}
              </div>
              <b>
                {r.value ?? "–"}
                {unit === "%" && r.value !== null && r.value !== undefined ? "%" : ""}
              </b>
            </div>
          );
        })}
      </div>
      {markLabel && (
        <p className="small soft">
          <b aria-hidden="true">|</b> {markLabel}
        </p>
      )}
    </div>
  );
}

const ORDER = ["ENSO", "IOD", "MJO", "Monsoon circulation", "Atmospheric moisture", "Recent local rain", "Season and place"];

/** What pushed the chance up or down. values: {group: log-odds} */
export function WhyBars({ values, bad = true }) {
  const { t } = useSite();
  const max = Math.max(0.5, ...Object.values(values).map(Math.abs));
  return (
    <div className="push">
      {ORDER.filter((g) => g in values).map((g) => {
        const v = values[g];
        const share = (Math.abs(v) / max) * 50;
        const up = v > 0;
        return (
          <Row key={g}>
            <span>{t.why.groups[g]}</span>
            <div aria-hidden="true">{Math.abs(v) >= 0.02 && <i style={{ width: `${share}%`, [up ? "left" : "right"]: "50%", background: up === bad ? "#d9641f" : "#2370cd" }} />}</div>
            <span className="small">{Math.abs(v) < 0.05 ? t.why.none : up ? t.why.up : t.why.down}</span>
          </Row>
        );
      })}
    </div>
  );
}

const Row = ({ children }) => children;
