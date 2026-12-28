"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect } from "react";
import { DISTRICTS_TE } from "@/app/text/districts";
import en from "@/app/text/en";
import hi from "@/app/text/hi";
import te from "@/app/text/te";
import { fill, hindiName } from "./advice";
import { changeQuery, refreshQuery, remember, useData, useMounted, useQuery, useRemembered } from "./data";

export const TEXT = { en, te, hi };
export const LANGS = Object.keys(TEXT);

const InEnglish = createContext(false);

/** Around the pages that are only written in English, so that dates, names and tables there are in English too. */
export const English = ({ children }) => (
  <InEnglish.Provider value>
    <div lang="en">{children}</div>
  </InEnglish.Provider>
);

/** Language, texts and the date being viewed. `on` is a past issue date, or null for the newest forecast. `chosen` is the reader's language, also on English pages. */
export function useSite() {
  const english = useContext(InEnglish);
  const [q] = useQuery();
  const saved = useRemembered("varsha.lang");
  const browser = useMounted() ? navigator.language.slice(0, 2) : "en";
  const chosen = [q.get("l"), saved, browser, "en"].find((x) => x && Object.hasOwn(TEXT, x));
  const lang = english ? "en" : chosen;
  const day = q.get("on");
  const on = day && /^\d{4}-\d\d-\d\d$/.test(day) && !Number.isNaN(Date.parse(day)) ? day : null;
  return { lang, chosen, t: TEXT[lang], on, q };
}

export function setLang(lang) {
  remember("varsha.lang", lang);
  if (new URLSearchParams(window.location.search).has("l")) changeQuery({ l: null });
}

/** A forecast file (latest.json, map.json, mandal/…) of the date being viewed; null keeps it unloaded. */
export function useForecast(name) {
  const { on } = useSite();
  return useData(name && `/data/${on ? `past/${on}/` : ""}${name}`);
}

const withDay = (href, on) => (on ? `${href}${href.includes("?") ? "&" : "?"}on=${on}` : href);

/** A link inside the site. It stays on the date being viewed. */
export function Go({ href, ...rest }) {
  const { on } = useSite();
  return <Link href={withDay(href, on)} prefetch={false} {...rest} />;
}

/** go("/farmer/", {m: 5226}) opens a page, or changes the address if the page is already open. */
export function useGo() {
  const router = useRouter();
  const path = usePathname();
  const { on } = useSite();
  return (href, params = {}) => {
    if (path.replace(/\/$/, "") === href.replace(/\/$/, "")) {
      changeQuery(params, true);
      return;
    }
    const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== ""));
    router.push(withDay(href + (q.size ? `?${q}` : ""), on));
  };
}

/** Keeps the address, the language of the document and the display settings in step. Used once, in the page frame. */
export function useDocument() {
  const path = usePathname();
  const { lang } = useSite();
  const look = useRemembered("varsha.look");
  useEffect(refreshQuery, [path]);
  useEffect(() => {
    const el = document.documentElement;
    el.lang = lang;
    for (const k of ["size", "contrast", "links", "spacing"]) {
      if (look?.[k]) el.dataset[k] = look[k];
      else delete el.dataset[k];
    }
  }, [lang, look]);
}

// --- Words, numbers and dates --------------------------------------------------------------------------

const number = new Intl.NumberFormat("en-IN");
export const num = (n) => number.format(n);

export const say = (text, values) => fill(text, values);

const parts = (day) => [Number(day.slice(8)), Number(day.slice(5, 7)) - 1, day.slice(0, 4)];

export function dayText(t, day, year = false) {
  const [d, m, y] = parts(day);
  return `${d} ${t.months[m]}${year ? ` ${y}` : ""}`;
}

export function rangeText(t, start, end) {
  const [a, m, y] = parts(start);
  const [b, n] = parts(end);
  if (day0(start) === day0(end)) return `${a} ${t.months[m]}`;
  return m === n ? `${a}–${b} ${t.months[n]}` : `${a} ${t.monthsShort[m]} – ${b} ${t.monthsShort[n]}${y === end.slice(0, 4) ? "" : ` ${end.slice(0, 4)}`}`;
}
const day0 = (d) => d.slice(0, 10);

/** A moment as Indian time, whatever the clock of the device says. */
export function timeText(t, iso) {
  const p = Object.fromEntries(
    new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Kolkata", day: "numeric", month: "numeric", year: "numeric", hour: "2-digit", minute: "2-digit" })
      .formatToParts(new Date(iso))
      .map((x) => [x.type, x.value]),
  );
  return `${p.day} ${t.months[Number(p.month) - 1]} ${p.year}, ${p.hour}:${p.minute} IST`;
}

/** Today in India as YYYY-MM-DD. */
export const todayIST = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date());

export function districtName(d, lang) {
  const word = DISTRICTS_TE[d];
  return lang === "en" || !word ? d : lang === "te" ? word : hindiName(word);
}

/** Name of a row [lgd, name, te, district] of search.json. */
export const mandalName = (row, lang) => (lang === "en" || !row[2] ? row[1] : lang === "te" ? row[2] : hindiName(row[2]));
