"use client";

import { dayText, say, useSite } from "@/app/lib/site";
import { Icon } from "./Icons";

const f = (v, d = 1) => v.toFixed(d).replace("-", "−");

function Card({ icon, name, value, children }) {
  return (
    <div className="card">
      <Icon name={icon} size={36} width={1.3} />
      <h3>{name}</h3>
      <p className="value">{value}</p>
      <p className="small">{children}</p>
    </div>
  );
}

/** El Niño, Indian Ocean Dipole, MJO and regional air: measured values with their dates. */
export default function Drivers({ latest }) {
  const { t } = useSite();
  const d = t.drivers;
  const { nino34, dmi, mjo, region } = latest.drivers;
  const month = (iso) => `${t.months[Number(iso.slice(5, 7)) - 1]} ${iso.slice(0, 4)}`;
  const weak = mjo.amplitude < 1;
  const v = { v: f(mjo.amplitude), date: dayText(t, mjo.date), region: d.mjo.regions[mjo.phase - 1] };
  const pw = region && (region.pw_penin - region.normal.pw_penin[0]) / region.normal.pw_penin[1];
  return (
    <div className="grid four">
      <Card icon="globe" name={d.enso.name} value={nino34.value >= 0.5 ? d.enso.warm : nino34.value <= -0.5 ? d.enso.cold : d.enso.neutral}>
        {say(nino34.value >= 0 ? d.enso.warmer : d.enso.colder, { v: f(Math.abs(nino34.value)), date: dayText(t, nino34.date) })}
      </Card>
      <Card icon="drop" name={d.iod.name} value={dmi.value >= 0.4 ? d.iod.plus : dmi.value <= -0.4 ? d.iod.minus : d.iod.neutral}>
        {say(d.iod.text, { v: f(dmi.value), month: month(dmi.month) })}
      </Card>
      <Card icon="cloud" name={d.mjo.name} value={weak ? d.mjo.weak : say(d.mjo.active, { n: mjo.phase })}>
        {say(weak ? d.mjo.weakText : d.mjo.text, v)}
      </Card>
      {region && (
        <Card icon="sun" name={d.region.name} value={pw > 0.5 ? d.region.more : pw < -0.5 ? d.region.less : d.region.same}>
          {say(latest.season === "monsoon" ? d.region.text : d.region.dry, {
            pw: f(region.pw_penin, 0), pwu: f(region.normal.pw_penin[0], 0), llj: f(region.llj), ljju: f(region.normal.llj[0]),
          })}
        </Card>
      )}
    </div>
  );
}
