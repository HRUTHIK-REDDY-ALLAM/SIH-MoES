"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { adviceFor, letter, placeName } from "@/app/lib/advice";
import { useData, useRemembered } from "@/app/lib/data";
import { breakAfter, headline, seasonDays, stateMean, stateUsual } from "@/app/lib/outlook";
import { colorOf } from "@/app/lib/scales";
import { dayText, districtName, Go, rangeText, say, useForecast, useSite } from "@/app/lib/site";
import { Band, Heading, TableBox, Waiting } from "./Basics";
import RainChart from "./charts/RainChart";
import { WhyBars } from "./charts/Bars";
import Drivers from "./Drivers";
import { Icon } from "./Icons";
import { HereButton, PlaceSearch, useOpenPlace } from "./Place";
import Regime from "./Regime";
import RiskExplorer from "./RiskExplorer";
import { MiniMap } from "./StateMap";

const TURN_SECONDS = 9;
const MEMBERS = { gefs: 31, ecmwf: 101 };

function MapsRow({ latest, map, layer, on }) {
  const { t } = useSite();
  const column = useMemo(() => new Map(map.lgd.map((c, j) => [c, j])), [map]);
  const color = useCallback((w) => (lgd) => colorOf(layer, map.values[layer][w][column.get(lgd)]), [map, layer, column]);
  const colors = useMemo(() => [0, 1, 2, 3].map(color), [color]);
  return (
    <div className="maps-row">
      {latest.weeks.map((x, w) => (
        <Link key={w} href={`/maps/?layer=${layer}&w=${w + 1}${on ? `&on=${on}` : ""}`} prefetch={false}>
          <MiniMap colorOf={colors[w]} label={`${t.layers[layer].title}, ${rangeText(t, x.start, x.end)}`} />
          <strong>{say(t.week, { n: w + 1 })}</strong>
          <span>{rangeText(t, x.start, x.end)}</span>
        </Link>
      ))}
    </div>
  );
}

function OutlookSlide({ latest, map, first }) {
  const { t, on } = useSite();
  const head = headline(t, latest, map);
  const Title = first ? "h1" : "h2";
  const s = latest.last_season;
  return (
    <>
      <div>
        <Title>{head.title}</Title>
        <p>{head.text}</p>
        <div className="row">
          <Go href="/farmer/" className="button solid">
            {t.hero.check}
          </Go>
          <Go href="/maps/" className="button">
            {t.hero.maps}
          </Go>
        </div>
      </div>
      {head.layer ? (
        <MapsRow latest={latest} map={map} layer={head.layer} on={on} />
      ) : (
        <div>
          <p style={{ marginBottom: 8 }}>
            <strong>{seasonTitle(t, s)}</strong>
          </p>
          <RainChart days={seasonDays(s)} height={270} dark table={false} label={seasonTitle(t, s)} />
        </div>
      )}
    </>
  );
}

const seasonTitle = (t, s) => {
  const pct = Math.round((s.rain / s.normal - 1) * 100);
  return say(t.hero.season.title, { year: s.year, rain: s.rain, pct: Math.abs(pct), side: pct < 0 ? t.hero.season.below : t.hero.season.above });
};

function PastSlide({ day, season }) {
  const { t } = useSite();
  const latest = useData(`/data/past/${day}/latest.json`);
  const map = useData(`/data/past/${day}/map.json`);
  if (!latest.data || !map.data) return <Waiting error={latest.error || map.error} />;
  const [p, u] = latest.data.regime.break_spell["7"];
  const seen = breakAfter(season, day);
  const date = dayText(t, day, true);
  return (
    <>
      <div>
        <h2>{say(t.hero.past.title, { date, p })}</h2>
        <p>{say(seen ? t.hero.past.hit : t.hero.past.miss, seen ? { u, a: dayText(t, seen.start), b: dayText(t, seen.end) } : { u })}</p>
        <div className="row">
          <Link href={`/?on=${day}`} prefetch={false} className="button solid">
            {say(t.hero.past.go, { date })}
          </Link>
          <Link href="/season/" prefetch={false} className="button">
            {t.hero.season.go}
          </Link>
        </div>
      </div>
      <MapsRow latest={latest.data} map={map.data} layer="dry" on={day} />
    </>
  );
}

function SeasonSlide({ season }) {
  const { t } = useSite();
  return (
    <>
      <div>
        <h2>{seasonTitle(t, season)}</h2>
        {season.onset_median && <p>{say(t.hero.season.text, { a: season.mandals_deficient, n: 588, date: dayText(t, season.onset_median) })}</p>}
        <div className="row">
          <Go href="/season/" className="button solid">
            {t.hero.season.go}
          </Go>
        </div>
      </div>
      <RainChart days={seasonDays(season)} height={270} dark table={false} label={seasonTitle(t, season)} />
    </>
  );
}

/** A real message: for the place seen last on this device, otherwise for the mandal with the highest dry-spell chance. */
function MessageSlide({ map }) {
  const { t, lang, on } = useSite();
  const recent = useRemembered("varsha.places");
  const lgd = recent?.[0]?.lgd ?? map.lgd[map.values.dry[1].indexOf(Math.max(...map.values.dry[1]))];
  const mandal = useForecast(`mandal/${lgd}.json`);
  const A = useData("/data/advice.json");
  if (!mandal.data || !A.data) return <Waiting error={mandal.error || A.error} />;
  const [crop] = mandal.data.crops[0];
  const l = lang === "en" ? "te" : lang; // shows an Indian language even to readers of the English site
  const a = adviceFor(A.data, mandal.data, null, { crop, lang: l });
  const text = letter(A.data, { head: A.data.letter.head[l], more: "" }, mandal.data, null, a, l, "").trim().replaceAll("*", "");
  return (
    <>
      <div>
        <h2>{t.hero.message.title}</h2>
        <p>{say(t.hero.message.text, { place: placeName(mandal.data, null, lang) })}</p>
        <div className="row">
          {!on && (
            <Go href="/messages/" className="button solid">
              {t.hero.message.go}
            </Go>
          )}
        </div>
      </div>
      <p className="bubble" lang={l}>
        {text}
      </p>
    </>
  );
}

function Slides({ latest, map }) {
  const { t, on } = useSite();
  const [at, setAt] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [held, setHeld] = useState(false);
  const off = latest.season !== "monsoon";
  const season = latest.last_season;
  const list = [
    ["outlook", <OutlookSlide key="o" latest={latest} map={map} first />],
    off ? ["past", <PastSlide key="p" day={latest.past[1]} season={season} />] : ["season", <SeasonSlide key="s" season={season} />],
    ["message", <MessageSlide key="m" map={map} />],
  ];
  const n = list.length;
  useEffect(() => {
    if (!playing || held || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const timer = setTimeout(() => setAt((at + 1) % n), TURN_SECONDS * 1000);
    return () => clearTimeout(timer);
  }, [at, playing, held, n]);
  const step = (k) => {
    setPlaying(false);
    setAt((at + k + n) % n);
  };
  return (
    <section className="slides" aria-roledescription="carousel" aria-label={t.nav.home} onMouseEnter={() => setHeld(true)} onMouseLeave={() => setHeld(false)} onFocus={() => setHeld(true)} onBlur={() => setHeld(false)}>
      <div className="slide" key={`${list[at][0]}-${on}`} role="group" aria-roledescription="slide" aria-label={say(t.hero.slide, { n: at + 1, m: n })}>
        <div className="wrap">{list[at][1]}</div>
      </div>
      <div className="slide-controls">
        <button type="button" onClick={() => step(-1)} aria-label={t.hero.previous} title={t.hero.previous}>
          <Icon name="left" />
        </button>
        <button type="button" onClick={() => setPlaying(!playing)} aria-label={playing ? t.hero.pause : t.hero.play} title={playing ? t.hero.pause : t.hero.play}>
          <Icon name={playing ? "pause" : "play"} size={18} />
        </button>
        <button type="button" onClick={() => step(1)} aria-label={t.hero.next} title={t.hero.next}>
          <Icon name="right" />
        </button>
      </div>
    </section>
  );
}

function newsItems(t, latest) {
  return [
    [say(t.news.forecast, { date: dayText(t, latest.issue, true) }), "/maps/"],
    [say(t.news.season, { year: latest.last_season.year }), "/season/"],
    [say(t.news.accuracy, { a: 2021, b: latest.past[0].slice(0, 4) }), "/accuracy/"],
  ];
}

export function PastDays({ latest }) {
  const { t, on } = useSite();
  return (
    <div>
      <h3>{t.past.others}</h3>
      <div className="row" style={{ marginTop: 10 }}>
        {latest.past.map((d) => (
          <Link key={d} href={`?on=${d}`} prefetch={false} className={`button ${d === on ? "solid" : ""}`}>
            {dayText(t, d, true)}
          </Link>
        ))}
      </div>
    </div>
  );
}

function StateTable({ latest, map }) {
  const { t } = useSite();
  const layers = latest.layers;
  const unit = (l) => (l === "rain" ? "" : "%");
  return (
    <TableBox>
      <table className="table fit">
        <thead>
          <tr>
            <th scope="col">
              <span className="hide">{t.map.show}</span>
            </th>
            {latest.weeks.map((x, i) => (
              <th key={i} scope="col">
                {say(t.week, { n: i + 1 })}
                <br />
                <span style={{ fontWeight: 400 }}>{rangeText(t, x.start, x.end)}</span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {layers.map((l) => (
            <tr key={l}>
              <th scope="row">
                {t.layers[l].name}
                {l === "rain" && ` (${t.mm})`}
              </th>
              {[0, 1, 2, 3].map((w) => (
                <td key={w}>
                  <strong>
                    {stateMean(map.values, l, w)}
                    {unit(l)}
                  </strong>
                  {map.usual[l] && (
                    <span className="soft">
                      {" "}
                      ({stateUsual(latest, map.usual, l, w)}
                      {unit(l)})
                    </span>
                  )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </TableBox>
  );
}

function SeasonFacts({ season }) {
  const { t } = useSite();
  const days = season.break.reduce((n, x) => n + x.days, 0);
  const facts = [
    [say(t.season.total, { range: rangeText(t, `${season.year}-06-01`, season.through) }), `${season.rain} ${t.mm}`, say(t.season.totalText, { n: season.normal })],
    [t.season.short, say(t.of, { a: season.mandals_deficient, n: 588 }), t.season.shortText],
    [t.season.breaks, days, t.season.breaksText],
    ...(season.onset_median ? [[t.season.arrival, dayText(t, season.onset_median), t.season.arrivalText]] : []),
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

/** Districts with the highest chance of a dry spell (in the dry season: of any rain) in one of the next two weeks. */
function useDistricts(map, search, layer) {
  return useMemo(() => {
    if (!map || !search) return [];
    const where = new Map(search.mandals.map((m) => [m[0], m[3]]));
    const sums = new Map();
    map.lgd.forEach((c, j) => {
      const s = sums.get(where.get(c)) || [0, 0];
      sums.set(where.get(c), [s[0] + Math.max(map.values[layer][0][j], map.values[layer][1][j]), s[1] + 1]);
    });
    return [...sums].map(([d, [a, n]]) => [d, Math.round(a / n)]).sort((a, b) => b[1] - a[1]);
  }, [map, search, layer]);
}

export default function Home() {
  const { t, lang } = useSite();
  const latest = useForecast("latest.json");
  const map = useForecast("map.json");
  const search = useData("/data/search.json");
  const openPlace = useOpenPlace();
  const risk = latest.data?.season === "dry_season" ? "wet" : "dry";
  const districts = useDistricts(map.data, search.data, risk);
  const error = latest.error || map.error;
  if (error || !latest.data || !map.data) {
    return (
      <>
        <section className="slides">
          <div className="slide">
            <div className="wrap">
              <div>
                <h1>{t.brand.tag}</h1>
                <p>{t.home.checkText}</p>
              </div>
            </div>
          </div>
        </section>
        <Band>
          <Waiting error={error} />
        </Band>
      </>
    );
  }
  const x = latest.data;
  const monsoon = x.season === "monsoon";
  const whyLayer = x.why?.onset && x.layers[0] === "onset" && x.onset.waiting > 88 ? "onset" : "dry";
  const runs = x.sources.reduce((n, s) => n + (s.ok ? MEMBERS[s.id] || 0 : 0), 0);
  return (
    <>
      <Slides latest={x} map={map.data} />
      <div className="news">
        <div className="wrap">
          <b>{t.news.label}</b>
          <ul>
            {newsItems(t, x).map(([text, href]) => (
              <li key={href}>
                <Go href={href}>{text}</Go>
              </li>
            ))}
          </ul>
        </div>
      </div>
      <Band>
        <div className="grid two" style={{ alignItems: "center" }}>
          <Heading icon="sprout" title={t.home.check} text={t.home.checkText} />
          <div className="stack">
            <PlaceSearch onPick={openPlace} />
            <HereButton onPick={openPlace} />
          </div>
        </div>
      </Band>
      <Band tone="grey" id="maps">
        <Heading icon="map" title={t.home.maps} />
        <RiskExplorer />
        {!monsoon && (
          <div style={{ marginTop: 24 }}>
            <PastDays latest={x} />
          </div>
        )}
      </Band>
      <Band>
        <Heading icon="calendar" title={t.home.weeks} text={`${say(t.home.weeksText, { n: x.counts.mandals })} ${t.brackets}`} />
        <StateTable latest={x} map={map.data} />
        {x.regime?.p_break && (
          <div style={{ marginTop: 40 }}>
            <Heading icon="cloud" title={t.regime.title} text={t.regime.text} />
            <Regime regime={x.regime} issue={x.issue} />
          </div>
        )}
      </Band>
      <Band tone="grey">
        <Heading icon="globe" title={t.home.drivers} />
        <Drivers latest={x} />
        {x.why?.[whyLayer] && (
          <div className="card" style={{ marginTop: 24 }}>
            <h3>{t.why.title}</h3>
            <p className="small">{say(t.why.text, { layer: t.layers[whyLayer].name, n: 1 })}</p>
            <WhyBars values={Object.fromEntries(Object.entries(x.why[whyLayer]).map(([g, v]) => [g, v[0]]))} bad={whyLayer !== "onset"} />
            {runs > 0 && <p className="small soft">{say(t.why.note, { n: runs })}</p>}
          </div>
        )}
      </Band>
      <Band>
        <Heading icon="chart" title={say(t.home.season, { year: x.last_season.year })}>
          <Go href="/season/" className="button">
            {t.hero.season.go} <Icon name="right" size={16} />
          </Go>
        </Heading>
        <SeasonFacts season={x.last_season} />
        <div style={{ marginTop: 24 }}>
          <RainChart days={seasonDays(x.last_season)} height={240} label={seasonTitle(t, x.last_season)} />
        </div>
      </Band>
      <Band tone="grey">
        <div className="grid two">
          <div>
            <Heading icon="file" title={t.home.bulletins} />
            <ul className="list">
              {districts.slice(0, 6).map(([d, p]) => (
                <li key={d}>
                  <Go href={`/bulletin/?d=${encodeURIComponent(d)}`}>
                    <span>
                      {districtName(d, lang)}{" "}
                      <span className="soft small">
                        {t.layers[risk].name} {p}%
                      </span>
                    </span>
                    <Icon name="right" />
                  </Go>
                </li>
              ))}
            </ul>
            <p style={{ marginTop: 14 }}>
              <Go href="/bulletin/" className="button">
                {t.home.all} <Icon name="right" size={16} />
              </Go>
            </p>
          </div>
          <div className="panel" style={{ alignSelf: "start" }}>
            <h2>{t.news.title}</h2>
            <ul>
              {newsItems(t, x).map(([text, href]) => (
                <li key={href}>
                  <Go href={href}>{text}</Go>
                </li>
              ))}
              {x.past.map((d) => (
                <li key={d}>
                  <Link href={`/?on=${d}`} prefetch={false}>
                    {say(t.past.open, { date: dayText(t, d, true) })}
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </Band>
      <Band tone="navy tight">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div>
            <h2>{t.home.join}</h2>
            <p>{t.home.joinText}</p>
          </div>
          <Go href="/messages/" className="button solid">
            <Icon name="chat" /> {t.hero.message.go}
          </Go>
        </div>
      </Band>
    </>
  );
}
