"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { daysBetween } from "@/app/lib/advice";
import { remember, useData, useQuery, useRemembered, useSavedCopy } from "@/app/lib/data";
import { dayText, Go, LANGS, say, setLang, TEXT, todayIST, useDocument, useForecast, useSite } from "@/app/lib/site";
import { Choice, Dialog } from "./Basics";
import { Icon, Logo } from "./Icons";
import { PlaceSearch, useOpenPlace } from "./Place";

export const PAGES = ["home", "farmer", "maps", "messages", "bulletin", "season", "accuracy", "about", "officer"];
export const pathOf = (page) => (page === "home" ? "/" : `/${page}/`);

function LookDialog({ open, onClose }) {
  const { t } = useSite();
  const look = useRemembered("varsha.look") || {};
  const set = (k, v) => remember("varsha.look", { ...look, [k]: v });
  return (
    <Dialog title={t.look.title} open={open} onClose={onClose}>
      <div className="stack">
        <fieldset className="field">
          <legend>{t.look.size}</legend>
          <Choice label={t.look.size} value={look.size || ""} onChange={(v) => set("size", v)} options={[["", t.look.normal], ["large", t.look.large], ["larger", t.look.larger]]} />
        </fieldset>
        {[["contrast", "high", t.look.contrast], ["links", "on", t.look.links], ["spacing", "on", t.look.spacing]].map(([k, on, label]) => (
          <label key={k} className="check">
            <input type="checkbox" checked={Boolean(look[k])} onChange={(e) => set(k, e.target.checked ? on : "")} /> {label}
          </label>
        ))}
        <button type="button" className="button" onClick={() => remember("varsha.look", null)}>
          {t.look.reset}
        </button>
      </div>
    </Dialog>
  );
}

function LanguageDialog({ open, onClose }) {
  const { t, lang } = useSite();
  return (
    <Dialog title={t.chooseLanguage} open={open} onClose={onClose}>
      <ul className="list">
        {LANGS.map((l) => (
          <li key={l} lang={l}>
            <button
              type="button"
              aria-pressed={l === lang}
              onClick={() => {
                setLang(l);
                onClose();
              }}
            >
              {TEXT[l].name}
              {l === lang && <Icon name="tick" />}
            </button>
          </li>
        ))}
      </ul>
    </Dialog>
  );
}

function PastNotice() {
  const { t, on } = useSite();
  const [, change] = useQuery();
  const latest = useForecast(on && "latest.json");
  if (!on || latest.error?.status === 404) return null;
  return (
    <div className="past" role="status">
      <div className="wrap">
        <Icon name="clock" />
        <span>{say(t.past.text, { date: dayText(t, on, true) })}</span>
        <a
          href="?"
          onClick={(e) => {
            e.preventDefault();
            change({ on: null }, true);
          }}
        >
          {t.past.back}
        </a>
      </div>
    </div>
  );
}

function SavedNotice() {
  const { t } = useSite();
  if (!useSavedCopy()) return null;
  return (
    <div className="past" role="status">
      <div className="wrap">
        <Icon name="phone" />
        <span>{t.saved}</span>
      </div>
    </div>
  );
}

const FRESH_DAYS = 3; // the same limit as in /api/health

/** No new forecast for days: the daily run fails, or this is a copy that nobody renews. */
function OldNotice() {
  const { t, on } = useSite();
  const latest = useData("/data/latest.json");
  const n = latest.data ? daysBetween(latest.data.issue, todayIST()) : 0;
  if (on || n <= FRESH_DAYS) return null;
  return (
    <div className="past" role="status">
      <div className="wrap">
        <Icon name="clock" />
        <span>{say(t.old, { n, date: dayText(t, latest.data.issue, true) })}</span>
      </div>
    </div>
  );
}

export default function Header() {
  useDocument();
  const { t } = useSite();
  const path = usePathname();
  const openPlace = useOpenPlace();
  const [menu, setMenu] = useState(false);
  const [dialog, setDialog] = useState(null);
  const here = path.replace(/^\/|\/$/g, "") || "home";
  return (
    <>
      <a className="skip" href="#main">
        {t.skip}
      </a>
      <header className="header">
        <div className="wrap">
          <Go href="/" className="brand">
            <Logo />
            <span>
              <small>{t.brand.over}</small>
              <strong>{t.brand.name}</strong>
              <small className="tag">{t.brand.tag}</small>
            </span>
          </Go>
          <PlaceSearch header onPick={openPlace} />
          <div className="tools">
            <Link href="/sitemap/" prefetch={false} className="tool wide-only" aria-label={t.sitemap} title={t.sitemap}>
              <Icon name="sitemap" size={24} />
            </Link>
            <button type="button" className="tool" onClick={() => setDialog("language")} aria-label={t.language} title={t.language}>
              <Icon name="language" size={24} />
            </button>
            <button type="button" className="tool" onClick={() => setDialog("look")} aria-label={t.access} title={t.access}>
              <Icon name="access" size={24} />
            </button>
          </div>
        </div>
      </header>
      <nav className="nav" aria-label={t.menu}>
        <div className="wrap">
          <button type="button" className="nav-toggle" aria-expanded={menu} aria-controls="menu" onClick={() => setMenu(!menu)}>
            <Icon name={menu ? "close" : "menu"} size={24} /> {t.menu}
          </button>
          <ul id="menu" className={menu ? "open" : ""}>
            {PAGES.map((p) => (
              <li key={p}>
                <Go href={pathOf(p)} aria-current={p === here ? "page" : undefined} onClick={() => setMenu(false)}>
                  {t.nav[p]}
                </Go>
              </li>
            ))}
          </ul>
        </div>
      </nav>
      <PastNotice />
      <OldNotice />
      <SavedNotice />
      <LanguageDialog open={dialog === "language"} onClose={() => setDialog(null)} />
      <LookDialog open={dialog === "look"} onClose={() => setDialog(null)} />
    </>
  );
}
