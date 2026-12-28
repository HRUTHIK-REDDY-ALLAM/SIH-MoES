"use client";

import { useMemo } from "react";
import { ShareButtons } from "@/app/components/AdviceCard";
import { Band, PageTitle, TableBox, Waiting } from "@/app/components/Basics";
import { CropButtons } from "@/app/components/Field";
import { Icon } from "@/app/components/Icons";
import { adviceFor, addDays, capital, cropName } from "@/app/lib/advice";
import { useAll, useData, useQuery } from "@/app/lib/data";
import { colorOf, inkOn } from "@/app/lib/scales";
import { dayText, districtName, Go, mandalName, say, useForecast, useSite } from "@/app/lib/site";

const Chip = ({ layer, value }) => {
  const c = colorOf(layer, value);
  return (
    <span className="chip" style={{ background: c, color: inkOn(c) }}>
      {value}%
    </span>
  );
};

/** A sowing date that puts the crop in the chosen stage on the day of the forecast. */
function dateFor(A, crop, stage, issue) {
  if (stage === "not_sown") return null;
  const days = Object.entries(A.crops[crop].stages);
  const i = days.findIndex(([s]) => s === stage);
  const before = days.slice(0, i).reduce((n, [, d]) => n + d, 0);
  return addDays(issue, -(before + Math.floor(days[i][1] / 2)));
}

export default function Bulletin() {
  const { t, lang, on } = useSite();
  const [q, change] = useQuery();
  const search = useData("/data/search.json");
  const latest = useForecast("latest.json");
  const A = useData("/data/advice.json");
  const districts = useMemo(() => [...new Set((search.data?.mandals || []).map((r) => r[3]))].sort(), [search.data]);
  const asked = q.get("d");
  const district = districts.find((d) => d === asked) || districts[0];
  const rows = useMemo(() => (search.data?.mandals || []).filter((r) => r[3] === district), [search.data, district]);
  const files = useAll(rows.map((r) => `/data/${on ? `past/${on}/` : ""}mandal/${r[0]}.json`));
  const error = search.error || latest.error || A.error || files.error;

  if (error || !search.data || !latest.data || !A.data)
    return (
      <>
        <div className="no-print">
          <PageTitle title={t.bulletin.title} text={t.bulletin.intro} />
        </div>
        <Band>
          <Waiting error={error} />
        </Band>
      </>
    );
  const crops = Object.keys(A.data.crops);
  const crop = crops.find((c) => c === q.get("c")) || "cotton";
  const stages = ["not_sown", ...Object.keys(A.data.crops[crop].stages)];
  const stage = stages.find((s) => s === q.get("stage")) || "not_sown";
  const { issue, weeks } = latest.data;
  const name = districtName(district, lang);
  const n = rows.length;
  const list = files.data?.map((x) => ({
    ...x,
    label: mandalName(rows.find((r) => r[0] === x.lgd), lang),
    advice: adviceFor(A.data, x, null, { crop, sown: dateFor(A.data, crop, stage, issue), lang }).main,
  }));
  const count = (test) => list.filter(test).length;
  const head = say(t.bulletin.head, { district: name });
  const valid = say(t.bulletin.valid, { a: dayText(t, issue, true), b: dayText(t, weeks[3].end, true) });
  const lines = list && [
    ...(latest.data.season === "monsoon" ? [say(t.bulletin.lines.onset, { a: count((x) => ["arrived", "failed", "established"].includes(x.onset.status)), n })] : []),
    say(t.bulletin.lines.dry, { a: count((x) => x.here.p.dry[0] >= 50), b: count((x) => x.here.p.dry[1] >= 50), n }),
    say(t.bulletin.lines.heavy, { a: count((x) => x.here.p.heavy[0] >= 20), n }),
    say(t.bulletin.lines.rain, { a: Math.min(...list.map((x) => x.here.rain[0][1])), b: Math.max(...list.map((x) => x.here.rain[0][1])) }),
  ];
  const what = `${capital(cropName(A.data, crop, lang))}, ${t.bulletin.stages[stage].toLowerCase()}`;
  const groups = list && [...new Set(list.map((x) => x.advice.title))].map((title) => [title, list.filter((x) => x.advice.title === title)]);
  const text = list && [`*${head}*`, valid, "", ...lines, "", `*${what}*`, ...groups.map(([title, xs]) => `• ${title}: ${xs.map((x) => x.label).join(", ")}`), "", t.bulletin.made].join("\n");
  const c = t.bulletin.columns;
  return (
    <>
      <div className="no-print">
        <PageTitle title={t.bulletin.title} text={t.bulletin.intro} />
      </div>
      <Band>
        <div className="grid two no-print" style={{ marginBottom: 32 }}>
          <div className="stack">
            <label className="field">
              <span className="label">{t.bulletin.district}</span>
              <select value={district} onChange={(e) => change({ d: e.target.value })}>
                {districts.map((d) => (
                  <option key={d} value={d}>
                    {districtName(d, lang)}
                  </option>
                ))}
              </select>
            </label>
            <label className="field" style={{ display: "block" }}>
              <span className="label">{t.bulletin.stage}</span>
              <select value={stage} onChange={(e) => change({ stage: e.target.value })}>
                {stages.map((s) => (
                  <option key={s} value={s}>
                    {t.bulletin.stages[s]}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <fieldset className="field">
            <legend>{t.bulletin.crop}</legend>
            <CropButtons A={A.data} crops={crops} value={crop} onChange={(c) => change({ c })} />
          </fieldset>
        </div>
        {!list ? (
          <Waiting error={files.error} />
        ) : (
          <article className="stack">
            <h2 className="place-name">{head}</h2>
            <p>{valid}</p>
            <ul className="stack">
              {lines.map((x) => (
                <li key={x}>{x}</li>
              ))}
            </ul>
            <div className="row no-print">
              <button type="button" className="button solid" onClick={() => window.print()}>
                <Icon name="print" /> {t.bulletin.print}
              </button>
              <ShareButtons text={text} />
            </div>
            <h3>{what}</h3>
            <TableBox>
              <table className="table fit bulletin">
                <thead>
                  <tr>
                    <th scope="col">{c.mandal}</th>
                    <th scope="col" className="not-phone">
                      {c.advice}
                    </th>
                    <th scope="col">
                      {c.rain} ({t.mm})
                    </th>
                    <th scope="col">{c.dry1}</th>
                    <th scope="col">{c.dry2}</th>
                    <th scope="col">{c.heavy}</th>
                  </tr>
                </thead>
                <tbody>
                  {list.map((x) => (
                    <tr key={x.lgd}>
                      <th scope="row">
                        <Go href={`/farmer/?m=${x.lgd}&c=${crop}`}>{x.label}</Go>
                        <span className="only-phone">{x.advice.title}</span>
                      </th>
                      <td className="not-phone">{x.advice.title}</td>
                      <td>
                        {x.here.rain[0][0]}–{x.here.rain[0][2]}
                      </td>
                      <td>
                        <Chip layer="dry" value={x.here.p.dry[0]} />
                      </td>
                      <td>
                        <Chip layer="dry" value={x.here.p.dry[1]} />
                      </td>
                      <td>
                        <Chip layer="heavy" value={x.here.p.heavy[0]} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableBox>
            <p className="small soft">{t.bulletin.made}</p>
          </article>
        )}
      </Band>
    </>
  );
}
