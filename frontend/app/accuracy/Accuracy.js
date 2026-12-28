"use client";

import Link from "next/link";
import { useMemo } from "react";
import { Band, Choice, Heading, PageTitle, TableBox, Waiting } from "@/app/components/Basics";
import { ValueBars } from "@/app/components/charts/Bars";
import Reliability from "@/app/components/charts/Reliability";
import SkillBars from "@/app/components/charts/SkillBars";
import StateMap from "@/app/components/StateMap";
import { BASE, useData, useQuery } from "@/app/lib/data";

const EVENTS = [
  ["onset", "Monsoon arrival"],
  ["dry", "Dry spell"],
  ["long_dry", "Two-week dry spell"],
  ["heavy", "Heavy rain"],
  ["below", "Drier than usual"],
  ["above", "Wetter than usual"],
];
const PARTS = [["ml", "Statistical model alone"], ["gefs", "NOAA GEFS alone"], ["ecmwf", "ECMWF alone"]];
const pct = (v, digits = 0) => `${v < 0 ? "−" : ""}${Math.abs(100 * v).toFixed(digits)}%`;
const RESULT = {
  alive: "seedlings lived 30 days", lost: "seedlings died within 30 days", dry1: "dry spell within a week", dry2: "dry spell in the second week",
  heavy1: "heavy rain within a week", calm: "no dry spell and no heavy rain in the next week",
};

function Event({ skill }) {
  const [q, change] = useQuery();
  const event = EVENTS.find(([k]) => k === q.get("event"))?.[0] || "dry";
  const x = skill.events[event];
  const weeks = Object.keys(x);
  const week = weeks.includes(q.get("w")) ? q.get("w") : "1";
  const w = x[week];
  const best = weeks.filter((k) => x[k].bss > Math.max(...Object.values(x[k].alone))).length;
  return (
    <div>
      <div className="tabs" role="group" aria-label="Event">
        {EVENTS.map(([k, name]) => (
          <button key={k} type="button" aria-pressed={k === event} onClick={() => change({ event: k })}>
            {name}
          </button>
        ))}
      </div>
      <div className="sheet">
        <div className="grid two">
          <div className="stack">
            <h3>When Varsha said 60%, did it happen in 60% of cases?</h3>
            <Choice label="Week" value={week} onChange={(v) => change({ w: v })} options={weeks.map((k) => [k, `Week ${k}`])} />
            <Reliability rows={w.reliability} base={w.base_rate} label={`Forecast chance against how often it happened, week ${week}`} />
          </div>
          <div className="stack">
            <h3>How much better than the usual chance for the place and date?</h3>
            <SkillBars rows={weeks.map((k) => ({ label: `Week ${k}`, value: x[k].bss, low: x[k].bss_low, high: x[k].bss_high }))} label="Error smaller by" />
            <p className="small">
              The bars show by how much the error of the chances (Brier score) is smaller than if one always gave the usual chance from 1991 to 2020. The thin lines are the 90% range. 0% means no better, 100% means perfect.
            </p>
            <TableBox label="Skill by week">
              <table className="table small">
                <thead>
                  <tr>
                    <th scope="col">Better by, in each season</th>
                    {weeks.map((k) => (
                      <th key={k} scope="col" className="n">
                        Week {k}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {skill.seasons.map((y) => (
                    <tr key={y}>
                      <th scope="row">{y}</th>
                      {weeks.map((k) => (
                        <td key={k} className="n">
                          {x[k].by_season[y] === null || x[k].by_season[y] === undefined ? "–" : pct(x[k].by_season[y])}
                        </td>
                      ))}
                    </tr>
                  ))}
                  <tr>
                    <th scope="row">Tells apart (AUC)</th>
                    {weeks.map((k) => (
                      <td key={k} className="n">
                        {x[k].auc.toFixed(2)}
                      </td>
                    ))}
                  </tr>
                  {PARTS.map(([p, name]) => (
                    <tr key={p}>
                      <th scope="row">{name}</th>
                      {weeks.map((k) => (
                        <td key={k} className="n">
                          {pct(x[k].alone[p])}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableBox>
            <p className="small soft">
              AUC: 0.5 is a coin toss, 1 separates every case. The last rows show each part of the system on its own. For this event the combination of all three was better than each part alone in {best} of {weeks.length} weeks.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}

function Sowing({ skill }) {
  const { rules } = skill.sowing;
  const names = [["first_rain", "Sow after the first 25 mm of rain"], ["rain_rule", "Wait for enough rain in two weeks"], ["varsha", "Varsha: enough rain and a good chance"]];
  const all = rules.overall;
  const worse = skill.seasons.filter((y) => rules[`season:${y}`].varsha.failed_share > rules[`season:${y}`].rain_rule.failed_share);
  return (
    <div className="grid two">
      <div className="stack">
        <h3>Sowings that failed, 2021 to 2026</h3>
        <ValueBars rows={names.map(([k, label]) => ({ key: k, label, value: Math.round(1000 * all[k].failed_share) / 10 }))} max={25} color="#d9641f" />
        <p className="small soft">
          Share of simulated sowings ({all.varsha.sowings.toLocaleString("en-IN")} for Varsha) in which a daily soil water balance fell so low within 30 days that the seedlings died. Five rainfed crops, each mandal, each season, measured rain.
        </p>
        <p className="small">
          Waiting has a price: with Varsha the sowing came on average {(all.varsha.mean_day_in_window - all.first_rain.mean_day_in_window).toFixed(0)} days later than with the first rain.
        </p>
      </div>
      <div className="stack">
        <h3>Season by season</h3>
        <TableBox label="Season by season">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Failed</th>
                <th scope="col" className="n">
                  First 25 mm
                </th>
                <th scope="col" className="n">
                  Rain rule
                </th>
                <th scope="col" className="n">
                  Varsha
                </th>
              </tr>
            </thead>
            <tbody>
              {skill.seasons.map((y) => {
                const r = rules[`season:${y}`];
                return (
                  <tr key={y}>
                    <th scope="row">{y}</th>
                    {names.map(([k]) => (
                      <td key={k} className="n">
                        {pct(r[k].failed_share, 1)}
                      </td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </TableBox>
        {worse.length > 0 && <p className="small">In {worse.join(" and ")} the simple rain rule did better than Varsha.</p>}
      </div>
    </div>
  );
}

function AdviceRecord({ A }) {
  const rows = Object.entries(A.record.rules).map(([k, r]) => ({ ...r, k, title: A.rules[k].title.en, check: RESULT[A.rules[k].check] }));
  return (
    <TableBox label="Record of the advice">
      <table className="table">
        <thead>
          <tr>
            <th scope="col">Advice</th>
            <th scope="col">Counted as right when</th>
            <th scope="col" className="n">
              Right
            </th>
            <th scope="col" className="n">
              Usual
            </th>
            <th scope="col" className="n">
              Cases
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.k}>
              <th scope="row">{r.title.replace(/\{\w+\}/g, "…")}</th>
              <td>{r.check}</td>
              <td className="n">
                <strong>{pct(r.right)}</strong>
              </td>
              <td className="n">{pct(r.usual)}</td>
              <td className="n">{r.given.toLocaleString("en-IN")}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableBox>
  );
}

const SKILL_COLORS = ["#ececec", "#c0d9f5", "#8dbcee", "#4590de", "#1c5ca9"];
const SKILL_UP = [0.05, 0.1, 0.15, 0.2];

function SkillMap({ skill, search }) {
  const at = useMemo(() => new Map(skill.lgd.map((c, j) => [c, skill.by_mandal_bss[j]])), [skill]);
  const names = useMemo(() => new Map(search.mandals.map((r) => [r[0], r])), [search]);
  const color = useMemo(() => (lgd) => SKILL_COLORS[SKILL_UP.filter((x) => at.get(lgd) >= x).length], [at]);
  return (
    <figure className="stack">
      <StateMap
        colorOf={color} names={names} label="How much better than the usual chance, by mandal"
        tip={(lgd) => (
          <>
            <strong>{pct(at.get(lgd))} better</strong>
            <br />
            {names.get(lgd)[1]}, {names.get(lgd)[3]}
          </>
        )}
      />
      <ul className="legend">
        {["below 5%", "5–10%", "10–15%", "15–20%", "20% or more"].map((l, i) => (
          <li key={l}>
            <i style={{ background: SKILL_COLORS[i] }} /> {l}
          </li>
        ))}
      </ul>
    </figure>
  );
}

function Regime({ regime }) {
  const row = (name, x) => (
    <tr key={name}>
      <th scope="row">{name}</th>
      <td className="n">{pct(x.base_rate)}</td>
      <td className="n">
        <strong>{pct(x.bss)}</strong>
      </td>
      <td className="n">{x.auc.toFixed(2)}</td>
    </tr>
  );
  return (
    <TableBox label="Breaks and active spells">
      <table className="table">
        <thead>
          <tr>
            <th scope="col">State as a whole</th>
            <th scope="col" className="n">
              How often
            </th>
            <th scope="col" className="n">
              Better by
            </th>
            <th scope="col" className="n">
              AUC
            </th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(regime.break).map(([w, x]) => row(`Break day, week ${w}`, x))}
          {Object.entries(regime.active).map(([w, x]) => row(`Active day, week ${w}`, x))}
          {Object.entries(regime.break_spell).map(([d, x]) => row(`Break of ${d} days or more in four weeks`, x))}
        </tbody>
      </table>
    </TableBox>
  );
}

export default function Accuracy() {
  const skill = useData("/data/skill.json");
  const A = useData("/data/advice.json");
  const search = useData("/data/search.json");
  const error = skill.error || A.error || search.error;
  const s = skill.data;
  return (
    <>
      <PageTitle title="How accurate is it?" text="Varsha was tested on seasons it had never seen. These are all the results, the weak ones too." />
      {error || !s || !A.data || !search.data ? (
        <Band>
          <Waiting error={error} />
        </Band>
      ) : (
        <>
          <Band>
            <div className="prose">
              <p>
                For each of the six monsoons {s.seasons[0]} to {s.seasons.at(-1)}, the whole system was trained again without that season and then made {s.forecasts} forecasts, two a week from June to September, for {s.mandals} mandals.
                Each one was compared with the rain that the mandal gauges measured.
              </p>
              <p>
                The short answer: the chances can be trusted as chances, the first two weeks carry clear information, and weeks three and four carry some. A forecast of 30% that comes true is not a mistake. <Link href="/season/">Replay any forecast</Link> to see for yourself.
              </p>
            </div>
          </Band>
          <Band tone="grey">
            <Heading icon="target" title="Events, week by week" />
            <Event skill={s} />
          </Band>
          <Band>
            <Heading icon="sprout" title="Does it save sowings?" text="The question a farmer asks. Three ways to choose the sowing day, compared on the same fields and the same rain." />
            <Sowing skill={s} />
          </Band>
          <Band tone="grey">
            <Heading icon="file" title="The record of every advice" text={`Each advice as it would have been given in ${A.data.record.forecasts} forecasts for every mandal, soil, crop and stage, and what followed. "Usual" is how often the same thing happens on any day of the season.`} />
            <AdviceRecord A={A.data} />
          </Band>
          <Band>
            <div className="grid two">
              <div>
                <Heading icon="map" title="Where it works best" text="Dry spells and drier-than-usual weeks, weeks 1 and 2 together." />
                <SkillMap skill={s} search={search.data} />
              </div>
              <div className="stack">
                <Heading icon="cloud" title="Breaks and active spells" />
                <Regime regime={s.regime} />
                <p className="small soft">Breaks of ten days or more are too rare in six seasons to be judged; for them the forecast was not better than the usual chance.</p>
              </div>
            </div>
          </Band>
          <Band tone="grey">
            <div className="grid two">
              <div className="card">
                <h3>Amount of rain</h3>
                <TableBox label="Amount of rain">
                  <table className="table">
                    <thead>
                      <tr>
                        <th scope="col">Week</th>
                        <th scope="col" className="n">
                          Better by
                        </th>
                        <th scope="col" className="n">
                          Inside the range
                        </th>
                        <th scope="col" className="n">
                          Correlation
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {Object.entries(s.rain).map(([w, x]) => (
                        <tr key={w}>
                          <th scope="row">{w}</th>
                          <td className="n">{pct(x.skill_vs_climatology)}</td>
                          <td className="n">{pct(x.inside_p10_p90)}</td>
                          <td className="n">{x.correlation.toFixed(2)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </TableBox>
                <p className="small soft">The likely range on the site should hold the measured rain in 80% of cases.</p>
              </div>
              <div className="card">
                <h3>From mandal to village</h3>
                <p>
                  To check the step to villages, {s.villages.gauges} rain gauges were hidden one at a time in the {s.villages.season.replace("June to September ", "")} monsoon and estimated from the mandals around them. The error of the weekly rain fell from {s.villages.mandal.weekly_error_mm} to {s.villages.village.weekly_error_mm} mm, and {pct(s.villages.gauges_improved_share)} of the gauges were estimated better than with the value of their own mandal.
                </p>
                <p className="small soft">This tests the rain that has fallen. Forecast skill for a single village cannot be better than for its mandal.</p>
              </div>
            </div>
          </Band>
          <Band>
            <div className="prose">
              <h2>What it cannot do</h2>
              <ul>
                <li>It cannot say on which day it will rain in your field three weeks from now. Nobody can.</li>
                <li>Heavy rain is hard to see far ahead: from week 3 on, the forecast is hardly better than the usual chance.</li>
                <li>The design of the system (which predictors, which rules) was chosen while looking at these same six seasons. A completely new season may turn out somewhat worse.</li>
                <li>Skill changes from year to year. Six seasons are a small sample, and the ranges in the charts are wide for that reason.</li>
                <li>Rain gauges can fail or be read late. Gaps are filled from the India Meteorological Department grid, which smooths local showers.</li>
              </ul>
              <p>
                All numbers on this page are in <a href={`${BASE}/data/skill.json`}>skill.json</a>. The code that computes them is in <code>models/verify.py</code>.
              </p>
            </div>
          </Band>
        </>
      )}
    </>
  );
}
