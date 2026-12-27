"use client";

import { daysBetween } from "@/app/lib/advice";
import { SERIES } from "@/app/lib/scales";
import { dayText, say, useSite } from "@/app/lib/site";
import { ValueBars } from "./charts/Bars";
import Lines from "./charts/Lines";

/** Chance of a break and of an active spell on each of the next 28 days, and how long a break may last. */
export default function Regime({ regime, issue }) {
  const { t } = useSite();
  const x = t.regime;
  const last = regime.observed.break.at(-1);
  const now = last && daysBetween(last.end, issue) <= 1;
  return (
    <div className="grid two" style={{ alignItems: "start" }}>
      <Lines
        labels={regime.dates.map((d) => dayText(t, d))}
        series={[
          { name: x.break, color: SERIES.dry, values: regime.p_break },
          { name: `${x.break}, ${t.usual.toLowerCase()}`, color: SERIES.dry, values: regime.usual_break, dashed: true },
          { name: x.active, color: SERIES.wet, values: regime.p_active },
          { name: `${x.active}, ${t.usual.toLowerCase()}`, color: SERIES.wet, values: regime.usual_active, dashed: true },
        ]}
        label={x.title} note={x.dashed}
      />
      <div className="stack">
        {now && (
          <p className="notice warn">
            <strong>{say(x.onNow, { date: dayText(t, last.start) })}</strong>
          </p>
        )}
        <h3>{x.spells}</h3>
        <ValueBars rows={Object.entries(regime.break_spell).map(([n, [value, usual]]) => ({ key: n, label: say(x.days, { n }), value, usual }))} color={SERIES.dry} markLabel={t.usual} />
      </div>
    </div>
  );
}
