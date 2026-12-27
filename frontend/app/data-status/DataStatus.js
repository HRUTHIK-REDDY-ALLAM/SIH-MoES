"use client";

import { Band, Heading, PageTitle, TableBox, Waiting } from "@/app/components/Basics";
import { Icon } from "@/app/components/Icons";
import { BASE, useData } from "@/app/lib/data";
import { dayText, timeText, useSite } from "@/app/lib/site";

const FILES = [
  ["latest.json", "Overview of the newest forecast: weeks, drivers, state averages, sources"],
  ["map.json", "Chances of every mandal for each week, with the usual values"],
  ["mandal/5226.json", "One mandal and its villages (replace 5226 by any LGD code)"],
  ["search.json", "Names and codes of all mandals and villages"],
  ["advice.json", "All advice texts, thresholds, sources and their record"],
  ["skill.json", "All verification results"],
  ["replay/2026.json", "All test forecasts of a season and what happened (2021 to 2026)"],
  ["status.json", "Log of the last run"],
];
const STEP = { rain: "Measured rain", drivers: "Ocean and atmosphere indices", "seasons and texts": "Past seasons and texts", forecast: "Model runs and forecast", publish: "Publishing", "past dates": "Past dates", messages: "Messages" };

export default function DataStatus() {
  const { t } = useSite();
  const latest = useData("/data/latest.json");
  const status = useData("/data/status.json");
  const server = useData("/api/config");
  const x = latest.data;
  const s = status.data;
  const month = (iso) => `${t.months[Number(iso.slice(5, 7)) - 1]} ${iso.slice(0, 4)}`;
  const rows = x && [
    ...x.sources.map((r) => [r.name, r.date ? dayText(t, r.date, true) : "None", r.ok, r.note]),
    ["Niño 3.4, weekly (NOAA)", `week of ${dayText(t, x.drivers.nino34.date, true)}`, true],
    ["Relative Oceanic Niño Index (NOAA)", month(x.drivers.roni.month), true],
    ["Indian Ocean Dipole, from NOAA ERSST v5", month(x.drivers.dmi.month), true],
    ["Madden-Julian Oscillation (Bureau of Meteorology)", dayText(t, x.drivers.mjo.date, true), true],
    ...(x.drivers.region ? [["Winds and moisture, NOAA GEFS analysis", dayText(t, x.drivers.region.date, true), true]] : []),
  ];
  return (
    <>
      <PageTitle title="Data status and open data" text={x && `Forecast of ${dayText(t, x.issue, true)}. Last updated on ${timeText(t, x.generated)}.`} />
      <Band>
        <Heading icon="cloud" title="How fresh is the data?" text="Newest value of each source in the forecast now online." />
        {!rows ? (
          <Waiting error={latest.error} />
        ) : (
          <TableBox label="How fresh is the data?">
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">Source</th>
                  <th scope="col">Newest data</th>
                  <th scope="col">State</th>
                </tr>
              </thead>
              <tbody>
                {rows.map(([name, date, ok, note]) => (
                  <tr key={name}>
                    <th scope="row">{name}</th>
                    <td>{date}</td>
                    <td>
                      <span className={ok ? "good" : "error"}>{ok ? "Used" : "Not used"}</span>
                      {note && <span className="small soft"> {note}</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableBox>
        )}
      </Band>
      <Band tone="grey">
        <Heading icon="clock" title="Last run" />
        {!s ? (
          <Waiting error={status.error} />
        ) : (
          <div className="stack">
            <p>
              {s.ok ? <span className="good">Finished without errors</span> : <span className="error">Finished with errors</span>} on {timeText(t, s.finished)}.
            </p>
            <TableBox label="Last run">
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">Step</th>
                    <th scope="col">Result</th>
                    <th scope="col" className="n">
                      Seconds
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {s.steps.map((r) => (
                    <tr key={r.name}>
                      <th scope="row">{STEP[r.name] || r.name}</th>
                      <td>
                        <span className={r.ok ? "good" : "error"}>{r.ok ? "Done" : "Failed"}</span>
                        {r.note && <span className="small soft"> {r.note}</span>}
                      </td>
                      <td className="n">{r.seconds.toFixed(1)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableBox>
          </div>
        )}
      </Band>
      <Band id="files">
        <Heading icon="file" title="Open data" text="Everything on this site is drawn from these JSON files. Use them freely; please name Varsha and the sources on the About page." />
        <ul className="list">
          {FILES.map(([f, what]) => (
            <li key={f}>
              <a href={`${BASE}/data/${f}`}>
                <span>
                  <strong>/data/{f}</strong>
                  <br />
                  <span className="small soft">{what}</span>
                </span>
                <Icon name="right" />
              </a>
            </li>
          ))}
        </ul>
        {server.data && (
          <div className="stack" style={{ marginTop: 24 }}>
            <h3>Advice for other apps</h3>
            <p>
              <code>/api/advice?m=5226&amp;crop=cotton&amp;lang=te</code> returns the advice for one place and crop, as data or as a ready text message.
            </p>
            <a className="button" href="/api/docs">
              Description of the API
            </a>
          </div>
        )}
      </Band>
    </>
  );
}
