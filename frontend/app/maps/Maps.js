"use client";

import { Band, PageTitle } from "@/app/components/Basics";
import { PastDays } from "@/app/components/Home";
import RiskExplorer from "@/app/components/RiskExplorer";
import { dayText, say, useForecast, useSite } from "@/app/lib/site";

export default function Maps() {
  const { t } = useSite();
  const { data } = useForecast("latest.json");
  return (
    <>
      <PageTitle title={t.home.maps} text={data && say(t.news.forecast, { date: dayText(t, data.issue, true) })} />
      <Band>
        <h2 className="hide">{t.farmer.weeks}</h2>
        <RiskExplorer />
        {data && (
          <div style={{ marginTop: 28 }}>
            <PastDays latest={data} />
          </div>
        )}
      </Band>
    </>
  );
}
