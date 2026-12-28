"use client";

import Link from "next/link";
import { useSyncExternalStore } from "react";
import { BASE, useData } from "@/app/lib/data";
import { say, timeText, useSite } from "@/app/lib/site";
import { Icon } from "./Icons";

const LINKS = [["data", "/data-status/"], ["help", "/help/"], ["policies", "/policies/"], ["sitemap", "/sitemap/"], ["feedback", "/feedback/"], ["contact", "/feedback/#contact"]];

const onScroll = (f) => {
  window.addEventListener("scroll", f, { passive: true });
  return () => window.removeEventListener("scroll", f);
};

/** Appears once the reader is more than a screen away from the top. */
function ToTop() {
  const { t } = useSite();
  const far = useSyncExternalStore(onScroll, () => window.scrollY > window.innerHeight, () => false);
  return (
    far && (
      <button type="button" className="to-top" aria-label={t.top} title={t.top} onClick={() => window.scrollTo({ top: 0 })}>
        <Icon name="up" size={24} />
      </button>
    )
  );
}

export default function Footer() {
  const { t } = useSite();
  const { data } = useData("/data/latest.json");
  return (
    <>
      <footer className="footer">
        <div className="wrap">
          <nav aria-label={t.footer.links}>
            <ul className="footer-links">
              {LINKS.map(([k, href]) => (
                <li key={k}>
                  <Link href={href} prefetch={false}>
                    {t.footer[k]}
                  </Link>
                </li>
              ))}
              <li>
                <a href={`${BASE}/data-status/#files`}>{t.footer.api}</a>
              </li>
            </ul>
          </nav>
          <div className="footer-main">
            <div>
              <p className="team">{t.footer.built}</p>
              <p>{t.footer.winners}</p>
            </div>
            <div>
              <p>{t.footer.for}</p>
              <p>
                <small>{t.footer.sources}</small>
              </p>
            </div>
          </div>
          <p>
            <small>{data && say(t.footer.updated, { date: timeText(t, data.generated) })}</small>
          </p>
        </div>
      </footer>
      <ToTop />
    </>
  );
}
