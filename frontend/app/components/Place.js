"use client";

import { useId, useRef, useState } from "react";
import { load, remember, useRemembered } from "@/app/lib/data";
import { mandalAt, nearestVillage } from "@/app/lib/geo";
import { findPlaces } from "@/app/lib/search";
import { districtName, mandalName, useGo, useSite } from "@/app/lib/site";
import { Icon } from "./Icons";

const RECENT = "varsha.places";

export function rowText(row, t, lang) {
  const where = districtName(row.district, lang);
  return row.village
    ? { name: row.name, more: `${t.place.village}, ${mandalName(row.m, lang)}, ${where}` }
    : { name: mandalName(row.m, lang), more: `${t.place.mandal}, ${where}` };
}

/** Opens the advice page of a place and remembers it on this device. */
export function useOpenPlace() {
  const go = useGo();
  const recent = useRemembered(RECENT) || [];
  return (row) => {
    const item = { lgd: row.lgd, village: row.village, name: row.name, district: row.district, m: row.m };
    remember(RECENT, [item, ...recent.filter((x) => x.lgd !== row.lgd || x.village !== row.village)].slice(0, 5));
    go("/farmer/", { m: row.lgd, v: row.village, g: null });
  };
}

export function PlaceSearch({ onPick, header = false, mandalsOnly = false }) {
  const { t, lang } = useSite();
  const id = useId();
  const [text, setText] = useState("");
  const [rows, setRows] = useState(null);
  const [at, setAt] = useState(0);
  const turn = useRef(0);

  const type = (value) => {
    setText(value);
    setAt(0);
    const mine = ++turn.current;
    if (value.trim().length < 2) {
      setRows(null);
      return;
    }
    findPlaces(value, mandalsOnly ? 60 : 14).then(
      (found) => mine === turn.current && setRows(mandalsOnly ? found.filter((r) => !r.village).slice(0, 14) : found),
      () => mine === turn.current && setRows([]),
    );
  };
  const pick = (row) => {
    turn.current++;
    setText("");
    setRows(null);
    onPick(row);
  };
  const key = (e) => {
    if (e.key === "Escape") setRows(null);
    if (!rows?.length) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      setAt((at + (e.key === "ArrowDown" ? 1 : rows.length - 1)) % rows.length);
    }
    if (e.key === "Enter") {
      e.preventDefault();
      pick(rows[at]);
    }
  };
  return (
    <div className={`search ${header ? "header-search" : ""}`} onBlur={(e) => !e.currentTarget.contains(e.relatedTarget) && setRows(null)}>
      <label htmlFor={id} className={header ? "hide" : "label"}>
        {t.place.label}
      </label>
      <input
        id={id} className="input" type="text" value={text} placeholder={t.place.hint} autoComplete="off" spellCheck="false" role="combobox"
        aria-expanded={Boolean(rows)} aria-controls={`${id}-list`} aria-autocomplete="list" aria-activedescendant={rows?.length ? `${id}-${at}` : undefined}
        onChange={(e) => type(e.target.value)} onKeyDown={key}
      />
      <Icon name="search" />
      {rows && (
        <ul className="options" role="listbox" id={`${id}-list`} aria-label={t.place.label}>
          {rows.length === 0 && <li className="none">{t.place.none}</li>}
          {rows.map((r, i) => {
            const x = rowText(r, t, lang);
            return (
              <li key={`${r.lgd}-${r.village}`} id={`${id}-${i}`} role="option" aria-selected={i === at} tabIndex={-1} onClick={() => pick(r)}>
                {x.name}
                <small>{x.more}</small>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

/** Finds the village around the phone. The position is compared with the map here, on the device. */
export function HereButton({ onPick }) {
  const { t } = useSite();
  const [state, setState] = useState("");
  const find = () => {
    if (!navigator.geolocation) {
      setState("denied");
      return;
    }
    setState("finding");
    navigator.geolocation.getCurrentPosition(
      async ({ coords }) => {
        try {
          const lgd = await mandalAt(coords.latitude, coords.longitude);
          if (!lgd) {
            setState("outside");
            return;
          }
          const [mandal, names] = await Promise.all([load(`/data/mandal/${lgd}.json`), load("/data/search.json")]);
          const v = nearestVillage(mandal, coords.latitude, coords.longitude);
          setState("");
          onPick({ lgd, village: v?.code ?? null, name: v?.name ?? mandal.name, district: mandal.district, m: names.mandals.find((x) => x[0] === lgd) });
        } catch {
          setState("denied");
        }
      },
      () => setState("denied"),
      { enableHighAccuracy: false, timeout: 15000, maximumAge: 600000 },
    );
  };
  return (
    <div>
      <button type="button" className="button" onClick={find} disabled={state === "finding"}>
        <Icon name="here" /> {t.place.here}
      </button>
      <p className="small soft" role="status">
        {state ? t.place[state] : t.place.private}
      </p>
    </div>
  );
}

export function RecentPlaces({ onPick }) {
  const { t, lang } = useSite();
  const recent = useRemembered(RECENT) || [];
  if (!recent.length) return null;
  return (
    <div>
      <h3>{t.place.recent}</h3>
      <ul className="list" style={{ marginTop: 8 }}>
        {recent.map((r) => {
          const x = rowText(r, t, lang);
          return (
            <li key={`${r.lgd}-${r.village}`}>
              <button type="button" onClick={() => onPick(r)}>
                <span>
                  {x.name} <span className="soft small">{x.more}</span>
                </span>
                <Icon name="right" />
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
