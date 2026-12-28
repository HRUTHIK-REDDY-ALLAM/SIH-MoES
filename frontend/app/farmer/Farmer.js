"use client";

import { useState } from "react";
import { AdviceCard } from "@/app/components/AdviceCard";
import { Band, Choice, Heading, PageTitle, Sent, TableBox, Waiting } from "@/app/components/Basics";
import { ValueBars, WhyBars } from "@/app/components/charts/Bars";
import RainChart from "@/app/components/charts/RainChart";
import { FieldSettings, PlacePicker, useField } from "@/app/components/Field";
import { PastDays } from "@/app/components/Home";
import { Icon } from "@/app/components/Icons";
import { addDays, adviceFor, capital, cropName } from "@/app/lib/advice";
import { post, useData } from "@/app/lib/data";
import { colorOf, inkOn } from "@/app/lib/scales";
import { dayText, Go, rangeText, say, todayIST, useForecast, useSite } from "@/app/lib/site";

function WeeksTable({ here, wet, latest, waiting }) {
  const { t } = useSite();
  const monsoon = latest.season === "monsoon";
  const cell = (layer, w, value, usual) => {
    const c = colorOf(layer, value);
    return (
      <td key={w}>
        <span className="chip" style={{ background: c, color: inkOn(c) }}>
          {value === null ? "–" : `${value}%`}
        </span>
        {usual !== undefined && usual !== null && <small>({usual}%)</small>}
      </td>
    );
  };
  const row = (layer, p, usual) => (
    <tr key={layer}>
      <th scope="row">{t.layers[layer].name}</th>
      {[0, 1, 2, 3].map((w) => cell(layer, w, p[w], usual?.[w]))}
    </tr>
  );
  return (
    <TableBox>
      <table className="weeks">
        <thead>
          <tr>
            <td />
            {latest.weeks.map((x, w) => (
              <th key={w} scope="col">
                {say(t.week, { n: w + 1 })}
                <small>{rangeText(t, x.start, x.end)}</small>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {waiting && here.p.onset && row("onset", here.p.onset, here.usual.onset)}
          {!monsoon && row("wet", wet)}
          {row("dry", here.p.dry, here.usual.dry)}
          {row("heavy", here.p.heavy, here.usual.heavy)}
          <tr>
            <th scope="row">{t.farmer.rainRange}</th>
            {here.rain.map(([low, mid, high], w) => (
              <td key={w}>
                <strong>
                  {low}–{high}
                </strong>
                <small>({here.rain_usual[w][1]})</small>
              </td>
            ))}
          </tr>
        </tbody>
      </table>
    </TableBox>
  );
}

function SowNow({ A, here, soil }) {
  const { t, lang } = useSite();
  if (!here.survival) return null;
  const rows = Object.keys(A.crops)
    .map((c) => [c, A.combos.indexOf(`${c}:${soil}`)])
    .filter(([, k]) => k >= 0)
    .map(([c, k]) => ({ key: c, label: capital(cropName(A, c, lang)), value: here.survival[k], usual: here.survival_usual[k] }));
  return (
    <div className="card">
      <h3>{t.farmer.sow}</h3>
      <p className="small">{say(t.farmer.sowText, { n: A.sow_at })}</p>
      <ValueBars rows={rows} color="#0f7256" mark={A.sow_at} markLabel={`${A.sow_at}%`} />
    </div>
  );
}

function RainReport({ m, v }) {
  const { t } = useSite();
  const [rained, setRained] = useState(null);
  const [amount, setAmount] = useState("");
  const [state, setState] = useState("");
  const send = async (yes) => {
    setState("sending");
    try {
      await post("/api/rain", { m, v, day: todayIST(), rained: yes, mm: yes && amount !== "" ? Number(amount) : null });
      setState("done");
    } catch {
      setState("error");
    }
  };
  return (
    <div className="card no-print">
      <h3>{t.farmer.report}</h3>
      {state === "done" ? (
        <Sent className="good">{t.farmer.thanks}</Sent>
      ) : (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            send(true);
          }}
        >
          <Choice
            label={t.farmer.report}
            value={rained}
            onChange={(yes) => {
              setRained(yes);
              if (!yes) send(false);
            }}
            options={[[true, t.farmer.yes], [false, t.farmer.no]]}
          />
          {rained && (
            <div className="row end">
              <label className="field">
                <span className="label">{t.farmer.howMuch}</span>
                <input className="input" type="number" inputMode="decimal" min="0" max="500" step="0.1" value={amount} onChange={(e) => setAmount(e.target.value)} />
              </label>
              <button type="submit" className="button solid" disabled={state === "sending"}>
                {t.farmer.send}
              </button>
            </div>
          )}
          {state === "error" && (
            <p className="error" role="alert">
              {t.error.text}
            </p>
          )}
        </form>
      )}
    </div>
  );
}

function Details({ field, latest }) {
  const { t, on } = useSite();
  const { A, mandal, village, m, v, soil } = field;
  const here = village || mandal.here;
  const monsoon = latest.season === "monsoon";
  const status = monsoon ? mandal.onset.status : "before_season";
  const waiting = status === "waiting" || status === "before_season";
  const server = useData("/api/config");
  const { recent, since_june: since, onset } = mandal;
  const [a, mid, b] = onset.usual.map((d) => dayText(t, d));
  const days = recent.mm.map((x, i) => ({ date: addDays(recent.start, i), rain: x, normal: recent.normal[i] }));
  const water = here.water[Object.keys(A.soils).indexOf(soil)];
  const why = waiting && mandal.why.onset ? "onset" : "dry";
  return (
    <>
      <div>
        <Heading icon="calendar" title={t.farmer.weeks} />
        <WeeksTable here={here} wet={mandal.wet} latest={latest} waiting={waiting} />
        <p className="small soft" style={{ marginTop: 10 }}>
          {t.brackets}
        </p>
        {monsoon && (
          <p className="small" style={{ marginTop: 6 }}>
            {say(t.farmer.longest, { a: here.longest[0], b: here.longest[2], c: here.longest_usual[1] })}
          </p>
        )}
        <p className="small" style={{ marginTop: 6 }}>
          <Go href={`/maps/?m=${m}`}>{t.hero.maps}</Go>
        </p>
      </div>
      <SowNow A={A} here={here} soil={soil} />
      <div>
        <Heading icon="cloud" title={t.farmer.rain} text={say(since.through.endsWith("09-30") ? t.farmer.rainOld : t.farmer.rainText, { year: since.year, rain: since.rain, normal: since.normal })} />
        <RainChart days={days} label={`${t.farmer.rain}, ${field.place}`} />
        <p className="small soft" style={{ marginTop: 8 }}>
          {t.farmer.source}: {t.farmer.gauge}
          {recent.gauge.includes("0") && `, ${t.farmer.grid}`}
        </p>
      </div>
      <div className="grid two">
        <div className="card">
          <h3>{t.farmer.onset}</h3>
          <p>{say(t.farmer.status[status], { a, b, m: mid, rate: onset.false_rate, first: onset.first && dayText(t, onset.first), lasting: onset.lasting && dayText(t, onset.lasting) })}</p>
        </div>
        <div className="card">
          <h3>{t.farmer.root}</h3>
          <ValueBars rows={[{ key: "w", label: A.soils[soil].name[field.lang], value: water }]} />
          <p className="small soft">{say(t.farmer.rootText, { n: water })}</p>
        </div>
      </div>
      {mandal.why[why] && (
        <div className="card">
          <h3>{t.why.title}</h3>
          <p className="small">{say(t.why.text, { layer: t.layers[why].name, n: 1 })}</p>
          <WhyBars values={Object.fromEntries(mandal.why[why])} bad={why !== "onset"} />
        </div>
      )}
      {!on && server.data && <RainReport key={`${m}-${v}`} m={m} v={v} />}
      {village && <p className="small soft">{village.exact ? t.farmer.exact : t.farmer.near}</p>}
    </>
  );
}

export default function Farmer() {
  const { t, lang, on } = useSite();
  const field = useField();
  const latest = useForecast("latest.json");
  if (!field.m)
    return (
      <>
        <PageTitle title={t.farmer.title} text={t.farmer.intro} />
        <Band>
          <div className="grid two">
            <div>
              <Heading icon="here" title={t.farmer.start} />
              <PlacePicker field={field} />
            </div>
            {latest.data && <PastDays latest={latest.data} />}
          </div>
        </Band>
      </>
    );
  const error = field.error || latest.error;
  if (error || !field.ready || !latest.data)
    return (
      <>
        <PageTitle title={t.farmer.title} text={t.farmer.intro} />
        <Band>
          <Waiting error={error} />
        </Band>
      </>
    );
  const { A, mandal, village, crop, soil, mapped, sown, m, v } = field;
  const advice = adviceFor(A, mandal, village, { crop, soil, sown, lang });
  const q = new URLSearchParams({ m, ...(v && { v }), c: crop, ...(soil !== mapped && { g: soil }), ...(sown && { s: sown }) });
  return (
    <>
      <PageTitle title={t.farmer.title} text={t.farmer.intro} />
      <Band>
        <div className="farm">
          <div className="no-print">
            <PlacePicker field={field} />
            <FieldSettings key={`${m}-${v}`} field={field} />
          </div>
          <div>
            <AdviceCard field={field} advice={advice} />
            {!on && (
              <Go href={`/messages/?${q}`} className="button solid no-print">
                <Icon name="chat" /> {t.hero.message.go}
              </Go>
            )}
            <Details field={{ ...field, lang }} latest={latest.data} />
          </div>
        </div>
      </Band>
    </>
  );
}
