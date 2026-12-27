"use client";

import { useMemo, useState } from "react";
import { useData, useQuery } from "@/app/lib/data";
import { colorOf, colorOfChange, inkOn, LAYERS, legend, legendOfChange, NO_DATA } from "@/app/lib/scales";
import { districtName, Go, mandalName, rangeText, say, useForecast, useSite } from "@/app/lib/site";
import { stateMean, stateUsual } from "@/app/lib/outlook";
import { Choice, TableBox, Waiting } from "./Basics";
import { ValueBars } from "./charts/Bars";
import { Icon } from "./Icons";
import { PlaceSearch } from "./Place";
import StateMap from "./StateMap";

const signed = (n) => (n > 0 ? `+${n}` : `${n}`).replace("-", "−");

function Legend({ layer, compare }) {
  const { t } = useSite();
  const items = compare ? legendOfChange(layer, t.map) : legend(layer);
  return (
    <div className="small">
      <p>
        <strong>{compare ? (LAYERS[layer].unit === "%" ? t.map.points : t.map.mmMore) : t.layers[layer].title}</strong>
      </p>
      <ul className="legend" style={{ marginTop: 6 }}>
        {compare && <li>{t.map.drier}</li>}
        {items.map((x, i) => (
          <li key={i}>
            <i style={{ background: x.color }} /> {x.label}
            {!compare && LAYERS[layer].unit === "%" ? "%" : ""}
          </li>
        ))}
        {compare && <li>{t.map.wetter}</li>}
        {layer === "onset" && (
          <li>
            <i style={{ background: NO_DATA }} /> {t.map.arrived}
          </li>
        )}
      </ul>
    </div>
  );
}

function MandalTable({ map, layer, rows, onSelect }) {
  const { t, lang } = useSite();
  const [district, setDistrict] = useState("");
  const [sort, setSort] = useState([1, false]);
  const list = rows
    .map((r, j) => [r, ...[0, 1, 2, 3].map((w) => map.values[layer][w][j])])
    .filter(([r]) => !district || r[3] === district)
    .sort((a, b) => {
      const [k, up] = sort;
      const d = k === 0 ? a[0][1].localeCompare(b[0][1]) : (a[k] ?? -1) - (b[k] ?? -1);
      return up ? d : -d;
    });
  const head = (k, text) => (
    <th key={k} scope="col" className={k ? "n" : ""} aria-sort={sort[0] === k ? (sort[1] ? "ascending" : "descending") : "none"}>
      <button type="button" onClick={() => setSort([k, sort[0] === k ? !sort[1] : k === 0])}>
        {text}
      </button>
    </th>
  );
  return (
    <div className="stack">
      <label className="field">
        <span className="label">{t.map.filter}</span>
        <select value={district} onChange={(e) => setDistrict(e.target.value)}>
          <option value="">{t.map.allDistricts}</option>
          {[...new Set(rows.map((r) => r[3]))].sort().map((d) => (
            <option key={d} value={d}>
              {districtName(d, lang)}
            </option>
          ))}
        </select>
      </label>
      <TableBox tall label={t.layers[layer].title}>
        <table className="table">
          <thead>
            <tr>
              {head(0, t.map.mandal)}
              {[1, 2, 3, 4].map((w) => head(w, say(t.week, { n: w })))}
            </tr>
          </thead>
          <tbody>
            {list.map(([r, ...v]) => (
              <tr key={r[0]}>
                <th scope="row">
                  <a href={`?m=${r[0]}`} onClick={(e) => { e.preventDefault(); onSelect(r[0]); }}>
                    {mandalName(r, lang)}
                  </a>
                  <span className="soft small"> {districtName(r[3], lang)}</span>
                </th>
                {v.map((n, w) => {
                  const c = colorOf(layer, n);
                  return (
                    <td key={w} className="n">
                      <span className="chip" style={{ background: c, color: inkOn(c) }}>
                        {n ?? (layer === "onset" ? "✓" : "–")}
                      </span>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </TableBox>
    </div>
  );
}

export default function RiskExplorer() {
  const latest = useForecast("latest.json");
  const map = useForecast("map.json");
  const search = useData("/data/search.json");
  if (!latest.data || !map.data || !search.data) return <Waiting error={latest.error || map.error || search.error} />;
  return <Explorer latest={latest.data} map={map.data} search={search.data} stale={latest.stale || map.stale} />;
}

function Explorer({ latest, map, search, stale }) {
  const { t, lang } = useSite();
  const [q, change] = useQuery();
  const [compare, setCompare] = useState(false);
  const [asTable, setAsTable] = useState(false);
  const selected = Number(q.get("m")) || null;
  const mandal = useForecast(selected ? `mandal/${selected}.json` : null);

  const { layers } = latest;
  const layer = layers.find((l) => l === q.get("layer")) || layers[0];
  const week = Math.min(Math.max(Number(q.get("w")) || 1, 1), 4) - 1;
  const names = useMemo(() => new Map(search.mandals.map((r) => [r[0], r])), [search]);
  const column = useMemo(() => new Map(map.lgd.map((c, j) => [c, j])), [map]);
  const comparable = Boolean(map.usual[layer]);
  const diff = compare && comparable;

  const color = useMemo(() => {
    const v = map.values[layer][week];
    const u = map.usual[layer]?.[week];
    return (lgd) => {
      const j = column.get(lgd);
      return diff ? colorOfChange(layer, v[j], u[j]) : colorOf(layer, v[j]);
    };
  }, [map, layer, week, diff, column]);

  const { unit } = LAYERS[layer];
  const rows = map.lgd.map((c) => names.get(c));
  const show = (n) => (n === null || n === undefined ? (layer === "onset" ? t.map.arrived : t.map.noData) : unit === "%" ? `${n}%` : `${n} ${t.mm}`);
  const at = (lgd, w = week) => map.values[layer][w][column.get(lgd)];
  const usualAt = (lgd, w = week) => map.usual[layer]?.[w][column.get(lgd)] ?? null;
  const select = (lgd) => change({ m: lgd === selected ? null : lgd });
  const { start, end } = latest.weeks[week];
  const confidence = latest.season === "monsoon" && latest.confidence[layer]?.[week];
  const bars = (value, usual) => {
    const list = [0, 1, 2, 3].map((w) => ({ key: w, label: `${say(t.week, { n: w + 1 })}`, value: value(w), usual: usual(w) }));
    const max = unit === "%" ? 100 : Math.max(20, ...list.flatMap((r) => [r.value ?? 0, r.usual ?? 0]));
    return <ValueBars rows={list.map((r) => ({ ...r, color: LAYERS[layer].colors[3] }))} unit={unit === "%" ? "%" : t.mm} max={max} markLabel={comparable ? t.usual : null} />;
  };
  const ranked = rows
    .map((r) => [r, at(r[0])])
    .filter(([, v]) => v)
    .sort((a, b) => b[1] - a[1]);
  const top = ranked.length > 5 && ranked[0][1] > ranked.at(-1)[1] ? ranked.slice(0, 5) : [];     // nobody is highest when all are equal
  const villages = selected && mandal.data?.lgd === selected && (layer === "dry" || layer === "heavy" || layer === "onset") ? mandal.data.villages : null;

  return (
    <div>
      <div className="tabs" role="group" aria-label={t.nav.maps}>
        {layers.map((l) => (
          <button key={l} type="button" aria-pressed={l === layer} onClick={() => change({ layer: l })}>
            {t.layers[l].name}
          </button>
        ))}
      </div>
      <div className="sheet">
        <div className="row" style={{ justifyContent: "space-between", marginBottom: 16 }}>
          <Choice label={t.farmer.weeks} value={week} onChange={(w) => change({ w: w + 1 })} options={latest.weeks.map((x, i) => [i, say(t.week, { n: i + 1 }), rangeText(t, x.start, x.end)])} />
          <div className="row">
            {comparable && !asTable && <Choice label={t.map.show} value={diff} onChange={setCompare} options={[[false, t.map.chance], [true, t.map.compare]]} />}
            <Choice label={t.map.show} value={asTable} onChange={setAsTable} options={[[false, t.map.map], [true, t.map.table]]} />
          </div>
        </div>
        <div className="map-page">
          <div className="stack" style={{ opacity: stale ? 0.5 : 1 }}>
            {asTable ? (
              <MandalTable map={map} layer={layer} rows={rows} onSelect={select} />
            ) : (
              <>
                <StateMap
                  key={selected && villages ? selected : "state"} colorOf={color} names={names} selected={selected} onSelect={select} focus={villages ? selected : null}
                  label={say(t.map.label, { title: t.layers[layer].title, range: rangeText(t, start, end) })}
                  tip={(lgd) => (
                    <>
                      <strong>{diff && at(lgd) !== null ? signed(at(lgd) - usualAt(lgd)) : show(at(lgd))}</strong>
                      <br />
                      {names.get(lgd) && mandalName(names.get(lgd), lang)}, {districtName(names.get(lgd)?.[3], lang)}
                      {usualAt(lgd) !== null && at(lgd) !== null && (
                        <>
                          <br />
                          {say(t.usualIs, { n: show(usualAt(lgd)) })}
                        </>
                      )}
                    </>
                  )}
                  dots={villages?.map((v) => {
                    const n = v.p[layer]?.[week] ?? null;
                    return {
                      key: v.code, lat: v.lat, lon: v.lon, color: diff ? colorOfChange(layer, n, v.usual[layer]?.[week]) : colorOf(layer, n),
                      tip: (
                        <>
                          <strong>{show(n)}</strong>
                          <br />
                          {v.name}
                        </>
                      ),
                    };
                  })}
                />
                <Legend layer={layer} compare={diff} />
              </>
            )}
          </div>
          <div className="stack">
            <PlaceSearch mandalsOnly onPick={(r) => change({ m: r.lgd })} />
            {selected && names.get(selected) ? (
              <div className="stack">
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <h3>
                    {mandalName(names.get(selected), lang)} <span className="soft small">{districtName(names.get(selected)[3], lang)}</span>
                  </h3>
                  <button type="button" className="tool" onClick={() => change({ m: null })} aria-label={t.map.reset} title={t.map.reset}>
                    <Icon name="close" />
                  </button>
                </div>
                <p className="small">{t.layers[layer].title}</p>
                {bars((w) => at(selected, w), (w) => usualAt(selected, w))}
                <Go href={`/farmer/?m=${selected}`} className="button solid">
                  {say(t.map.advice, { place: mandalName(names.get(selected), lang) })}
                </Go>
                {villages && (
                  <details>
                    <summary>{say(t.map.villages, { n: villages.length })}</summary>
                    <ul className="list" style={{ marginTop: 8, maxHeight: 260, overflowY: "auto" }}>
                      {villages.map((v) => (
                        <li key={v.code}>
                          <Go href={`/farmer/?m=${selected}&v=${v.code}`}>
                            {v.name} <b>{show(v.p[layer]?.[week] ?? null)}</b>
                          </Go>
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
              </div>
            ) : (
              <div className="stack">
                <p className="soft">{t.map.choose}</p>
                <h3>{t.map.state}</h3>
                {bars((w) => stateMean(map.values, layer, w), (w) => (comparable ? stateUsual(latest, map.usual, layer, w) : null))}
                {top.length > 0 && (
                  <>
                    <h3>{t.map.highest}</h3>
                    <ul className="list">
                      {top.map(([r, v]) => (
                        <li key={r[0]}>
                          <button type="button" onClick={() => select(r[0])}>
                            <span>
                              {mandalName(r, lang)} <span className="soft small">{districtName(r[3], lang)}</span>
                            </span>
                            <b>{show(v)}</b>
                          </button>
                        </li>
                      ))}
                    </ul>
                  </>
                )}
              </div>
            )}
            <p className="small">{t.layers[layer].help}</p>
            {confidence && (
              <p className="small">
                {t.confidence.label}: <strong>{t.confidence[confidence]}</strong>. <Go href="/accuracy/">{t.map.accuracy}</Go>
              </p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
