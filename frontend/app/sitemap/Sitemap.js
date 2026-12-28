"use client";

import Link from "next/link";
import { Band, PageTitle } from "@/app/components/Basics";
import { PAGES, pathOf } from "@/app/components/Header";
import { useSite } from "@/app/lib/site";

export default function Sitemap() {
  const { t } = useSite();
  const main = PAGES.map((p) => [pathOf(p), t.nav[p]]);
  const more = [["/data-status/", t.footer.data], ["/data-status/#files", t.footer.api], ["/help/", t.footer.help], ["/policies/", t.footer.policies], ["/feedback/", t.footer.feedback]];
  return (
    <>
      <PageTitle title={t.sitemap} />
      <Band>
        <div className="grid two">
          {[[t.menu, main], [t.footer.links, more]].map(([title, list]) => (
            <div key={title}>
              <h2 className="place-name" style={{ marginBottom: 12 }}>
                {title}
              </h2>
              <ul className="list">
                {list.map(([href, name]) => (
                  <li key={href}>
                    <Link href={href} prefetch={false}>
                      {name}
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </Band>
    </>
  );
}
