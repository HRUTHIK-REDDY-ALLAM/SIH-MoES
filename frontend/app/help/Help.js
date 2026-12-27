"use client";

import Link from "next/link";
import { Band, PageTitle } from "@/app/components/Basics";
import { useSite } from "@/app/lib/site";

export default function Help() {
  const { t } = useSite();
  return (
    <>
      <PageTitle title={t.help.title} />
      <Band>
        <div className="prose">
          {t.help.items.map(([q, a]) => (
            <section key={q}>
              <h2 className="h3">{q}</h2>
              <p>{a}</p>
            </section>
          ))}
          <p>
            <Link href="/feedback/" className="button" prefetch={false}>
              {t.footer.feedback}
            </Link>
          </p>
        </div>
      </Band>
    </>
  );
}
