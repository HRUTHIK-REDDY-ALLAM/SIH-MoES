"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Band, Choice, Heading, PageTitle, TableBox, Waiting } from "@/app/components/Basics";
import Lines from "@/app/components/charts/Lines";
import RainChart from "@/app/components/charts/RainChart";
import { Icon } from "@/app/components/Icons";
import StateMap from "@/app/components/StateMap";
import { addDays, daysBetween } from "@/app/lib/advice";
import { useData, useQuery } from "@/app/lib/data";
import { byClass, happened, percents } from "@/app/lib/replay";
import { colorOf, LAYERS, legend, NO_DATA, SERIES } from "@/app/lib/scales";
import { dayText, rangeText, useSite } from "@/app/lib/site";

const TABS = [
  ["onset", "Monsoon arrival", "the monsoon had arrived by the end of the week", "Arrived", "Not yet"],
  ["dry", "Dry spell", "a dry spell in the week", "Dry spell", "No dry spell"],
  ["heavy", "Heavy rain", "a day with 64.5 mm or more in the week", "Heavy rain", "No heavy rain"],
  ["below", "Drier than usual", "rain in the lowest third for these dates", "Drier than usual", "Not drier than usual"],
  ["sow", "Cotton sown that day", "seedlings of cotton sown that day lived through 30 days", "Lived", "Died"],
];
const NO = "#efe9dc";

/** The five things that can be looked at, unpacked for one issue date and week. */
function useView(replay, layer, i, week) {
  return useMemo(() => {
    if (!replay) return null;
    if (layer === "sow")
      return { p: percents(replay.cotton_survival[i]), seen: percents(replay.cotton_survived[i]).map((v) => (v === null ? null : v >= 50)) };
    return { p: percents(replay.p[layer][i][week]), seen: happened(replay.seen[layer][i], week) };
  }, [replay, layer, i, week]);
}

function Facts({ replay, t }) {
  const got = replay.onset_first.filter((d) => d >= 0).sort((a, b) => a - b);
  const false1 = replay.onset_first.filter((d, j) => d >= 0 && replay.onset_lasting[j] !== d).length;
  const june = 31;
  const sum = (list) => Math.round(list.slice(june, june + 122).reduce((a, b) => a + b, 0));
  const days = replay.regime.break.reduce((n, x) => n + x.days, 0);
  const facts = [
    ["Rain, June to September", `${sum(replay.state_rain)} mm`, `normal ${sum(replay.state_normal)} mm`],
    ["Rains arrived", dayText(t, addDays(`${replay.year}-05-15`, got[Math.floor(got.length / 2)])), "in the middle mandal"],
    ["False starts", `${false1} of 588`, "mandals where a long dry gap followed the first wet spell"],
    ["Breaks", `${days} days`, replay.regime.break.map((x) => rangeText(t, x.start, x.end)).join(", ") || "none of five days or more"],
  ];
  return (
    <dl className="grid four">
      {facts.map(([label, value, more]) => (
        <div key={label}>
          <dt className="small">{label}</dt>
          <dd className="big">{value}</dd>
          <dd className="small soft">{more}</dd>
        </div>
      ))}
    </dl>
  );
}

const Tip = ({ value, place }) => (
  <>
    <strong>{value}</strong>
    <br />
    {place}
  </>
);

function Replay({ replay, search, past, year }) {
  const { t } = useSite();
  const [q, change] = useQuery();
  const [playing, setPlaying] = useState(false);
  const { issues } = replay;
  const layer = TABS.find(([k]) => k === q.get("layer"))?.[0] || "dry";
  const week = Math.min(Math.max(Number(q.get("w")) || 2, 1), 4) - 1;
  const asked = issues.indexOf(q.get("day"));
  const i = asked >= 0 ? asked : issues.findIndex((d) => d >= `${year}-07-01`);
  const issue = issues[i];
  const view = useView(replay, layer, i, week);
  const [, , words, yes, no] = TABS.find(([k]) => k === layer);
  const names = useMemo(() => new Map(search.mandals.map((r) => [r[0], r])), [search]);
  const column = useMemo(() => new Map(search.mandals.map((r, j) => [r[0], j])), [search]);
  const scale = layer === "sow" ? "onset" : layer;
  const forecastColor = useMemo(() => (lgd) => colorOf(scale, view.p[column.get(lgd)]), [view, scale, column]);
  const strong = LAYERS[scale].colors[3];
  const seenColor = useMemo(() => {
    return (lgd) => {
      const s = view.seen[column.get(lgd)];
      return s === null ? NO_DATA : s ? strong : NO;
    };
  }, [view, column, strong]);
  const start = layer === "sow" ? addDays(issue, 1) : addDays(issue, 7 * week + 1);
  const end = layer === "sow" ? addDays(issue, 30) : addDays(issue, 7 * week + 7);
  const range = rangeText(t, start, end);
  const known = view.seen.some((s) => s !== null);
  const rows = byClass(view.p, view.seen, LAYERS[scale].up).filter((r) => r.mandals > 0);

  useEffect(() => {
    if (!playing) return;
    const timer = setTimeout(() => {
      if (i + 1 < issues.length) change({ day: issues[i + 1] });
      else setPlaying(false);
    }, 1100);
    return () => clearTimeout(timer);
  }, [playing, i, issues, change]);

  const go = (k) => {
    setPlaying(false);
    change({ day: issues[Math.min(Math.max(k, 0), issues.length - 1)] });
  };
  const place = (lgd) => `${names.get(lgd)[1]}, ${names.get(lgd)[3]}`;
  const forecastTip = (lgd) => {
    const p = view.p[column.get(lgd)];
    return <Tip value={p === null ? "No forecast" : `${p}%`} place={place(lgd)} />;
  };
  const seenTip = (lgd) => {
    const s = view.seen[column.get(lgd)];
    return <Tip value={s === null ? "Not known" : s ? yes : no} place={place(lgd)} />;
  };
  const june = daysBetween(replay.rain.start, `${year}-06-01`);
  const inBreak = (d) => replay.regime.break.some((x) => x.start <= d && d <= x.end);
  const inActive = (d) => replay.regime.active.some((x) => x.start <= d && d <= x.end);
  const days = replay.state_rain.slice(june, june + 122).map((rain, k) => {
    const date = addDays(`${year}-06-01`, k);
    return { date, rain, normal: replay.state_normal[june + k], state: inBreak(date) ? -1 : inActive(date) ? 1 : 0 };
  });
  const marker = daysBetween(`${year}-06-01`, issue);
  const next = Array.from({ length: 28 }, (_, k) => addDays(issue, k + 1));
  const shade = [];
  next.forEach((d, k) => {
    if (!inBreak(d)) return;
    if (shade.length && shade.at(-1)[1] === k - 1) shade.at(-1)[1] = k;
    else shade.push([k, k]);
  });
  const regimeKnown = replay.regime.p_break[i].some((v) => v !== null);
  const chance = replay.regime.p_break_7d[i];

  return (
    <>
      <Band>
        <div className="tabs" role="group" aria-label="What to look at">
          {TABS.map(([k, name]) => (
            <button key={k} type="button" aria-pressed={k === layer} onClick={() => change({ layer: k })}>
              {name}
            </button>
          ))}
        </div>
        <div className="sheet">
          <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}>
            <h2 className="place-name">Forecast of {dayText(t, issue, true)}</h2>
            {layer !== "sow" && <Choice label="Week" value={week} onChange={(w) => change({ w: w + 1 })} options={[0, 1, 2, 3].map((w) => [w, `Week ${w + 1}`])} />}
          </div>
          <div className="row no-print" style={{ flexWrap: "nowrap", marginBottom: 18 }}>
            <button type="button" className="button" onClick={() => setPlaying(!playing)} aria-label={playing ? "Pause" : "Play the season"} title={playing ? "Pause" : "Play the season"}>
              <Icon name={playing ? "pause" : "play"} size={18} />
            </button>
            <button type="button" className="tool" onClick={() => go(i - 1)} disabled={i === 0} aria-label="Earlier forecast" title="Earlier forecast">
              <Icon name="left" />
            </button>
            <input type="range" min="0" max={issues.length - 1} value={i} onChange={(e) => go(Number(e.target.value))} aria-label="Date of the forecast" aria-valuetext={dayText(t, issue, true)} />
            <button type="button" className="tool" onClick={() => go(i + 1)} disabled={i === issues.length - 1} aria-label="Later forecast" title="Later forecast">
              <Icon name="right" />
            </button>
          </div>
          <div className="pair">
            <figure className="stack">
              <h3>Forecast for {range}</h3>
              <StateMap colorOf={forecastColor} tip={forecastTip} names={names} label={`Forecast chance of ${words}, ${range}`} />
              <ul className="legend">
                {legend(scale).map((x) => (
                  <li key={x.label}>
                    <i style={{ background: x.color }} /> {x.label}%
                  </li>
                ))}
                <li>
                  <i style={{ background: NO_DATA }} /> {layer === "onset" ? "Already arrived" : "No forecast"}
                </li>
              </ul>
            </figure>
            <figure className="stack">
              <h3>What happened</h3>
              <StateMap colorOf={seenColor} tip={seenTip} names={names} label={`Observed: ${words}, ${range}`} />
              <ul className="legend">
                <li>
                  <i style={{ background: strong }} /> {yes}
                </li>
                <li>
                  <i style={{ background: NO }} /> {no}
                </li>
                <li>
                  <i style={{ background: NO_DATA }} /> {layer === "onset" ? "Arrived before" : "Not known"}
                </li>
              </ul>
            </figure>
          </div>
          {known && rows.length > 0 ? (
            <div style={{ marginTop: 24 }}>
              <h3>Did the chances hold on this date?</h3>
              <TableBox label="Did the chances hold on this date?" style={{ marginTop: 8, maxWidth: 620 }}>
                <table className="table">
                  <thead>
                    <tr>
                      <th scope="col">Forecast chance</th>
                      <th scope="col" className="n">
                        Mandals
                      </th>
                      <th scope="col" className="n">
                        It happened in
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => (
                      <tr key={r.low}>
                        <th scope="row">
                          <span className="chip" style={{ background: colorOf(scale, r.low), width: 18, minWidth: 0, height: 12, padding: 0, marginRight: 8 }} />
                          {r.low}–{r.high}%
                        </th>
                        <td className="n">{r.mandals}</td>
                        <td className="n">
                          <strong>{Math.round((100 * r.happened) / r.mandals)}%</strong> ({r.happened})
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </TableBox>
              <p className="small soft" style={{ marginTop: 8 }}>
                One date is one weather event, so a single date can be far off. <Link href="/accuracy/" prefetch={false}>All dates together</Link> show whether the chances can be trusted.
              </p>
            </div>
          ) : (
            <p className="notice" style={{ marginTop: 20 }}>
              {layer === "sow" ? "Sowing is looked at from June to the end of July." : "There is nothing to compare for this date and week."}
            </p>
          )}
          {past.includes(issue) && (
            <p style={{ marginTop: 18 }}>
              <Link href={`/?on=${issue}`} prefetch={false} className="button solid">
                Open the whole site as on {dayText(t, issue, true)}
              </Link>
            </p>
          )}
        </div>
      </Band>
      <Band tone="grey">
        <Heading icon="chart" title={`Rain in the ${year} monsoon`} text="Average of all mandals per day. The black line is the date of the forecast above." />
        <Facts replay={replay} t={t} />
        <div className="card" style={{ marginTop: 24 }}>
          <RainChart days={days} height={230} marker={marker >= 0 && marker < days.length ? marker : null} label={`Rain per day in Telangana, June to September ${year}`} />
        </div>
        {regimeKnown && (
          <div className="card" style={{ marginTop: 24 }}>
            <h3>Breaks and active spells, as forecast on {dayText(t, issue)}</h3>
            <p className="small">
              Chance of a break of seven days or more in the four weeks after: <strong>{chance}%</strong>. The shaded days were days of a break.
            </p>
            <Lines
              labels={next.map((d) => dayText(t, d))} shade={shade} label={`Chance of a break and of an active spell per day after ${issue}`}
              series={[{ name: "Break", color: SERIES.dry, values: replay.regime.p_break[i] }, { name: "Active spell", color: SERIES.wet, values: replay.regime.p_active[i] }]}
            />
          </div>
        )}
      </Band>
    </>
  );
}

export default function Season() {
  const [q, change] = useQuery();
  const skill = useData("/data/skill.json");
  const latest = useData("/data/latest.json");
  const search = useData("/data/search.json");
  const years = skill.data?.seasons || [];
  const year = years.find((y) => y === Number(q.get("year"))) || years.at(-1);
  const replay = useData(year ? `/data/replay/${year}.json` : null);
  const error = skill.error || latest.error || search.error || replay.error;
  const ready = replay.data && search.data && latest.data;
  return (
    <>
      <PageTitle title="Past seasons, replayed" text="Each forecast below was made again with only what was known on its date, by a model that had not seen that season. Next to it is what the rain gauges measured." />
      <Band tone="tight">
        <div className="row">
          <strong>Monsoon of</strong>
          <Choice label="Season" value={year} onChange={(y) => change({ year: y, day: null })} options={years.map((y) => [y, String(y)])} />
        </div>
      </Band>
      {error || !ready || replay.data.year !== year ? (
        <Band>
          <Waiting error={error} />
        </Band>
      ) : (
        <Replay key={year} replay={replay.data} search={search.data} past={latest.data.past} year={year} />
      )}
    </>
  );
}
