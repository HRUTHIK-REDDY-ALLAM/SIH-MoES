"use client";

import { useId, useState } from "react";
import { addDays, capital, cropName } from "@/app/lib/advice";
import { useData, useQuery } from "@/app/lib/data";
import { dayText, districtName, mandalName, say, useForecast, useSite } from "@/app/lib/site";
import { Choice } from "./Basics";
import { Icon } from "./Icons";
import { HereButton, PlaceSearch, RecentPlaces, useOpenPlace } from "./Place";

/**
 * The place, crop, soil and sowing date written in the address, with the files that belong to them.
 * Keys: m = mandal, v = village, c = crop, g = soil, s = sowing date. The links in messages use the same.
 */
export function useField() {
  const { lang } = useSite();
  const [q, change] = useQuery();
  const A = useData("/data/advice.json");
  const names = useData("/data/search.json");
  const code = Number(q.get("m")) || null;
  const row = names.data?.mandals.find((x) => x[0] === code);
  const m = names.data && !row ? null : code;                       // an unknown code in the address: ask for the place
  const v = Number(q.get("v")) || null;
  const mandal = useForecast(m ? `mandal/${m}.json` : null);
  const error = (m && mandal.error) || A.error || names.error;
  if (!m || error || !A.data || !names.data || mandal.data?.lgd !== m) return { m, error, change, ready: false };
  const village = mandal.data.villages.find((x) => x.code === v) || null;
  const pick = (value, known, other) => (value && Object.hasOwn(known, value) ? value : other);
  const crop = pick(q.get("c"), A.data.crops, mandal.data.crops[0][0]);
  const mapped = (village || mandal.data).soil;
  const soil = pick(q.get("g"), A.data.soils, mapped);
  const day = q.get("s");
  const { issue } = mandal.data;
  const sown = day && /^\d{4}-\d\d-\d\d$/.test(day) && day <= issue && day >= addDays(issue, -400) ? day : null;
  const place = village ? village.name : mandalName(row, lang);
  const where = [...(village ? [mandalName(row, lang)] : []), districtName(row[3], lang)].join(", ");
  return { m, v: village?.code ?? null, mandal: mandal.data, village, A: A.data, crop, soil, mapped, sown, place, where, change, ready: true, stale: mandal.stale };
}

/** Name of the place with a button to choose another one. Without a place: the search. */
export function PlacePicker({ field, start }) {
  const { t } = useSite();
  const open = useOpenPlace();
  const [changing, setChanging] = useState(false);
  const pick = (row) => {
    setChanging(false);
    if (start) field.change({ m: row.lgd, v: row.village, g: null }, true);
    else open(row);
  };
  if (field.m && !changing)
    return (
      <div className="row" style={{ justifyContent: "space-between" }}>
        <div>
          <h2 className="place-name">{field.place}</h2>
          <p className="soft">{field.where}</p>
        </div>
        <button type="button" className="button" onClick={() => setChanging(true)}>
          {t.place.change}
        </button>
      </div>
    );
  return (
    <div className="stack">
      <PlaceSearch onPick={pick} />
      <HereButton onPick={pick} />
      <RecentPlaces onPick={pick} />
    </div>
  );
}

export function CropButtons({ A, crops, value, onChange }) {
  const { t, lang } = useSite();
  return (
    <div className="crops" role="group" aria-label={t.farmer.crop}>
      {crops.map((c) => (
        <button key={c} type="button" aria-pressed={c === value} onClick={() => onChange(c)}>
          <Icon name={c} size={40} width={1.3} />
          {capital(cropName(A, c, lang))}
        </button>
      ))}
    </div>
  );
}

/** Crop, soil and sowing date. */
export function FieldSettings({ field }) {
  const { t, lang } = useSite();
  const id = useId();
  const [asking, setAsking] = useState(false);
  const { A, mandal, crop, soil, mapped, sown, change } = field;
  const mine = mandal.crops.map(([c]) => c);
  const areas = mandal.crops.filter(([, ha]) => ha).slice(0, 3);
  // On a phone the advice should come soon, so soil and sowing date are folded into one line there.
  const [open] = useState(() => !window.matchMedia("(max-width: 820px)").matches);
  return (
    <>
      <fieldset className="field">
        <legend>{t.farmer.crop}</legend>
        <CropButtons A={A} crops={[...mine, ...Object.keys(A.crops).filter((c) => !mine.includes(c))]} value={crop} onChange={(c) => change({ c })} />
        {areas.length > 0 && (
          <p className="small soft" style={{ marginTop: 8 }}>
            {t.farmer.area}: {areas.map(([c, ha]) => `${cropName(A, c, lang)} (${say(t.farmer.ha, { n: ha.toLocaleString("en-IN") })})`).join(", ")}
          </p>
        )}
      </fieldset>
      <details className="fold" open={open}>
        <summary>
          <span>
            {t.farmer.soil}: <strong>{A.soils[soil].name[lang]}</strong>
            <br />
            {t.farmer.sown}: <strong>{sown ? dayText(t, sown) : t.farmer.notSown}</strong>
          </span>
          <span className="like-link">{t.farmer.edit}</span>
        </summary>
        <fieldset className="field">
          <legend>{t.farmer.soil}</legend>
          <Choice label={t.farmer.soil} value={soil} onChange={(s) => change({ g: s === mapped ? null : s })} options={Object.entries(A.soils).map(([s, x]) => [s, x.name[lang]])} />
          <p className="small soft" style={{ marginTop: 6 }}>
            {t.farmer.soilNote}
          </p>
        </fieldset>
        <fieldset className="field">
          <legend>{t.farmer.sown}</legend>
          <Choice
            label={t.farmer.sown}
            value={Boolean(sown) || asking}
            onChange={(on) => {
              setAsking(on);
              if (!on) change({ s: null });
            }}
            options={[[false, t.farmer.notSown], [true, t.farmer.sownOn]]}
          />
          {(sown || asking) && (
            <div style={{ marginTop: 10 }}>
              <label htmlFor={id} className="hide">
                {t.farmer.sownOn}
              </label>
              <input id={id} className="input" type="date" style={{ maxWidth: 220 }} defaultValue={sown || ""} min={addDays(mandal.issue, -400)} max={mandal.issue} onChange={(e) => change({ s: e.target.value || null })} />
            </div>
          )}
        </fieldset>
      </details>
    </>
  );
}
