"use client";

import Link from "next/link";
import { Band, PageTitle } from "@/app/components/Basics";

export default function Policies() {
  return (
    <>
      <PageTitle title="Website policies" />
      <Band>
        <div className="prose">
          <h2 id="privacy">Privacy</h2>
          <p>You can use the whole website without giving your name or number. There are no advertisements, no tracking and no cookies for visitors.</p>
          <ul>
            <li>Your language, display settings and the places you looked at are stored in your own browser. Clearing the browser data removes them.</li>
            <li>Your location is compared with the map inside your phone. It is not sent to us.</li>
            <li>If you join by WhatsApp or SMS, we store your number, village, crop, soil, sowing date and language, only to send you the advice. You join by writing to us yourself.</li>
            <li>STOP deletes the number at once. The log of sent messages keeps the last four digits only.</li>
            <li>For notifications, your browser gives us an address made for this purpose. Switching them off deletes it.</li>
            <li>Rain reports and feedback are stored without a name or number.</li>
            <li>Officers sign in with a user name. For them, one cookie keeps the session for a few hours.</li>
          </ul>
          <h2 id="terms">Terms of use</h2>
          <p>
            Varsha is a prototype for Smart India Hackathon 2026. It is not an official website or service of the Government of India or of Telangana. The forecast gives chances, not promises, and every decision in the field stays with the farmer. For weather warnings, follow the{" "}
            <a href="https://mausam.imd.gov.in">India Meteorological Department</a>.
          </p>
          <h2 id="copyright">Copyright</h2>
          <p>
            Forecasts, maps and advice of this site may be copied and shared freely, with the name Varsha and the date of the forecast. The data behind them belongs to its publishers; their licences are listed <Link href="/about/#sources">on the About page</Link>.
          </p>
          <h2 id="links">Links</h2>
          <p>You may link to any page of this site without asking. Links to other websites are given for information; we do not control what they show.</p>
          <h2 id="accessibility">Accessibility</h2>
          <p>
            The site is built to follow the Web Content Accessibility Guidelines 2.1, level AA, which the Guidelines for Indian Government Websites also ask for. Text size, contrast, line spacing and link underlines can be changed with the accessibility button at the top. All functions work with a keyboard, and every map and chart has a table with the same values. If something does not work for you, <Link href="/feedback/">tell us</Link>.
          </p>
        </div>
      </Band>
    </>
  );
}
