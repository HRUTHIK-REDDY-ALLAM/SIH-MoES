"use client";

import Link from "next/link";
import { Band, Heading, PageTitle, TableBox } from "@/app/components/Basics";
import { Icon } from "@/app/components/Icons";

const ASKED = [
  ["A 7 to 30 day outlook at block and panchayat scale", "Chances for each of the next four weeks for 588 mandals (the blocks of Telangana) and 12,769 gram panchayats, made again every day.", "/maps/", "Risk maps"],
  ["Use El Niño, the Indian Ocean Dipole and the Madden-Julian Oscillation", "Niño 3.4 and the Relative Oceanic Niño Index from NOAA, a dipole index computed from NOAA sea temperatures, and the RMM index of the Bureau of Meteorology are read at every run.", "/", "Drivers on the home page"],
  ["A hybrid model for rainfall anomalies, onset and active or break spells", "Climatology, a machine learning model, two global weather ensembles and a hidden Markov model of breaks, combined into one checked probability.", "/accuracy/", "How accurate it is"],
  ["Colour-coded risk maps", "Monsoon arrival, dry spells, heavy rain, rainfall and drier than usual, as a forecast or compared with the usual value.", "/maps/", "Risk maps"],
  ["Crop advice: delay sowing, irrigate, change crop", "Rules for six crops, two soils and every growth stage, taken from the contingency plans of ICAR-CRIDA and advice of PJTSAU, with the reason and the source.", "/farmer/", "My village"],
  ["A mobile website, SMS or WhatsApp in regional languages", "This website works on a phone and keeps the last forecast without internet. WhatsApp, SMS and phone notifications use the same advice in Telugu, Hindi and English.", "/messages/", "Messages"],
  ["Reach extension officers too", "Bulletins for 33 districts, and a console where officers check, hold or send the advice of their mandals.", "/bulletin/", "Bulletins"],
];

const STEPS = [
  ["cloud", "Rain that fell", "Daily rain from the mandal gauges of Telangana since 2004, completed with the gauge-based grid of the India Meteorological Department since 1991."],
  ["chart", "The usual chance", "For each mandal and date: how often a dry spell, heavy rain or the monsoon arrival happened in past years. Every forecast starts here."],
  ["globe", "Oceans and atmosphere", "A machine learning model (LightGBM) moves the usual chance up or down with El Niño, the dipole, the MJO, monsoon winds, moisture and recent rain."],
  ["sun", "Global weather models", "31 runs of NOAA GEFS and 101 runs of ECMWF look 35 and 46 days ahead. Each run is translated to the rain of each mandal gauge by comparing past runs with measured rain."],
  ["target", "One checked chance", "The three opinions are combined with weights learned from past seasons. For events and weeks in which the models know little, the result stays close to the usual chance."],
  ["here", "Your village", "The chances of the mandals around a village are combined by distance to its panchayat office. Soil comes from the global soil map."],
  ["sprout", "What to do", "A daily water balance of the soil runs through every model run and asks: do seedlings sown today live 30 days? Fixed rules turn chances, soil water and crop stage into one advice."],
];

const WORDS = [
  ["Arrival of the monsoon (onset)", "The first spell of five days from 15 May that starts with rain and brings at least as much rain as a mean five-day wet spell of that mandal (28 to 77 mm). Each mandal has its own arrival date; it is not the onset declared by the India Meteorological Department for the country.", "After Moron and Robertson (2014)"],
  ["False start", "Within 30 days after the arrival there are ten days in a row with less than 5 mm of rain altogether.", "Moron and Robertson (2014)"],
  ["Dry spell", "Seven or more days in a row with less than 2.5 mm a day. A week counts if five of its days are in such a spell.", "2.5 mm is the rainy-day limit of the India Meteorological Department"],
  ["Heavy rain", "A day with 64.5 mm of rain or more in the mandal gauge.", "India Meteorological Department"],
  ["Drier or wetter than usual", "Weekly rain in the lowest or highest third of the years 1991 to 2020 for these dates.", "Usual practice of climate centres"],
  ["Active spell", "The mean rain of the state is more than one standard deviation above normal for three days or more, June to September.", "After Rajeevan and others (2010)"],
  ["Break", "The mean rain of the state is below 2.5 mm a day for five days or more, June to September.", "Our own rule for one state"],
  ["Good day to sow", "At least 55 mm (light soil) or 70 mm (black soil) of rain in 14 days, and a chance of 75% or more that the seedlings live through 30 days.", "Rain amounts from PJTSAU, the chance from Varsha"],
];

const SOURCES = [
  ["Daily rain of every mandal, 2004 to today", "Telangana Open Data Portal", "https://data.telangana.gov.in", "Government Open Data License, India"],
  ["Daily rain grid, 0.25 degree, 1991 to today", "India Meteorological Department, Pune", "https://www.imdpune.gov.in/cmpg/Griddata/RF25.php", "Free with citation: Pai and others (2014)"],
  ["GEFS v12 ensemble and analysis", "NOAA, by dynamical.org", "https://dynamical.org", "CC BY 4.0"],
  ["IFS sub-seasonal ensemble", "ECMWF, by dynamical.org", "https://dynamical.org", "CC BY 4.0"],
  ["Niño 3.4 and Relative Oceanic Niño Index", "NOAA Climate Prediction Center", "https://www.cpc.ncep.noaa.gov/data/indices/", "Public domain"],
  ["Sea surface temperature ERSST v5, for the dipole index", "NOAA NCEI", "https://www.ncei.noaa.gov/products/extended-reconstructed-sst", "Public domain"],
  ["Madden-Julian Oscillation index (RMM)", "Bureau of Meteorology, Australia", "http://www.bom.gov.au/climate/mjo/", "Bureau of Meteorology terms"],
  ["Boundaries and codes of mandals and panchayats", "Local Government Directory, Ministry of Panchayati Raj", "https://lgdirectory.gov.in", "Government data, see the directory"],
  ["Positions of 12,769 gram panchayats", "Telangana Open Data Portal", "https://data.telangana.gov.in", "Government Open Data License, India"],
  ["Area of crops in each mandal, kharif 2017 and 2018", "Commissioner of Agriculture, Telangana", "https://data.telangana.gov.in", "Government Open Data License, India"],
  ["Soil water and clay", "ISRIC SoilGrids 2.0", "https://soilgrids.org", "CC BY 4.0"],
  ["Contingency plans of districts", "ICAR-CRIDA", "https://www.icar-crida.res.in", "Used as reference"],
];

const PAPERS = [
  "Moron V., Robertson A.W. (2014): Interannual variability of Indian summer monsoon rainfall onset date at local scale. International Journal of Climatology 34.",
  "Rajeevan M., Gadgil S., Bhate J. (2010): Active and break spells of the Indian summer monsoon. Journal of Earth System Science 119.",
  "Pai D.S. and others (2014): Development of a new high spatial resolution long period daily gridded rainfall data set over India. Mausam 65.",
  "Allen R.G. and others (1998): Crop evapotranspiration. FAO Irrigation and Drainage Paper 56.",
  "Wheeler M.C., Hendon H.H. (2004): An all-season real-time multivariate MJO index. Monthly Weather Review 132.",
  "Schmidli J. and others (2006): Downscaling from GCM precipitation. International Journal of Climatology 26.",
  "Poggio L. and others (2021): SoilGrids 2.0. SOIL 7.",
];

export default function About() {
  return (
    <>
      <PageTitle title="About Varsha" text="Varsha means rain. It tells farmers in Telangana how likely the monsoon rains, dry spells and heavy rain are in the next four weeks, and what that means for their crop." />
      <Band>
        <div className="grid two">
          <div className="prose">
            <h2>Why</h2>
            <p>Most fields of cotton, red gram, maize and soybean in Telangana depend on rain alone. A farmer who sows after the first shower can lose the seed when the monsoon pauses for two weeks. A farmer who waits too long loses part of the season.</p>
            <p>Forecasts for a whole state do not help with that decision, and a daily forecast ends after a week or so. Varsha fills the gap between them: the next four weeks, for one village and one crop, in the language of the farmer.</p>
          </div>
          <div className="panel" id="team" style={{ alignSelf: "start" }}>
            <h2>Built by Team Utkarsh</h2>
            <div style={{ padding: "16px 18px" }} className="stack">
              <p>Winners of Smart India Hackathon 2025.</p>
              <p>Varsha is our entry for Smart India Hackathon 2026, problem statement 26086, set by the Ministry of Earth Sciences: a hyperlocal prediction system for monsoon onset and breaks.</p>
              <p>
                <a href="https://github.com/HRUTHIK-REDDY-ALLAM/SIH-MoES" style={{ padding: 0, textDecoration: "underline" }}>
                  Source code on GitHub
                </a>
              </p>
            </div>
          </div>
        </div>
      </Band>
      <Band tone="grey" id="method">
        <Heading icon="target" title="How a forecast is made" text="Every morning, and again during the day when new model runs arrive." />
        <ol className="grid two">
          {STEPS.map(([icon, title, text], i) => (
            <li key={title} className="card">
              <Icon name={icon} size={34} width={1.4} />
              <h3>
                {i + 1}. {title}
              </h3>
              <p>{text}</p>
            </li>
          ))}
        </ol>
      </Band>
      <Band>
        <Heading icon="tick" title="What the problem statement asks for" />
        <TableBox label="What the problem statement asks for">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Asked</th>
                <th scope="col">In Varsha</th>
                <th scope="col">See it</th>
              </tr>
            </thead>
            <tbody>
              {ASKED.map(([a, b, href, name]) => (
                <tr key={a}>
                  <th scope="row">{a}</th>
                  <td>{b}</td>
                  <td>
                    <Link href={href} prefetch={false}>
                      {name}
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableBox>
      </Band>
      <Band tone="grey" id="definitions">
        <Heading icon="file" title="What the words mean" text="A forecast can only be checked if its words are exact." />
        <TableBox label="What the words mean">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Word</th>
                <th scope="col">Meaning</th>
                <th scope="col">Origin</th>
              </tr>
            </thead>
            <tbody>
              {WORDS.map(([w, m, o]) => (
                <tr key={w}>
                  <th scope="row">{w}</th>
                  <td>{m}</td>
                  <td>{o}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableBox>
      </Band>
      <Band id="sources">
        <Heading icon="globe" title="Data" text="Only measured data and published forecasts are used. No value on this site is made up; where something is missing, the site says so." />
        <TableBox label="Data">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Data</th>
                <th scope="col">From</th>
                <th scope="col">Licence</th>
              </tr>
            </thead>
            <tbody>
              {SOURCES.map(([what, from, url, licence]) => (
                <tr key={what}>
                  <th scope="row">{what}</th>
                  <td>
                    <a href={url} target="_blank" rel="noreferrer">
                      {from}
                    </a>
                  </td>
                  <td>{licence}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableBox>
        <div className="prose" style={{ marginTop: 28 }}>
          <h3>Literature</h3>
          <ul>
            {PAPERS.map((x) => (
              <li key={x}>{x}</li>
            ))}
          </ul>
        </div>
      </Band>
      <Band tone="grey" id="limits">
        <div className="prose">
          <h2>Limits</h2>
          <ul>
            <li>Varsha is a prototype of a student team. For warnings, follow the India Meteorological Department.</li>
            <li>Neighbouring villages get similar numbers. The rain gauges and models do not see single showers.</li>
            <li>For 242 of the 12,769 panchayats the position of the office is not known. The middle of the panchayat or mandal is used, and the page of the village says so.</li>
            <li>Crop areas are from 2017 and 2018, the newest years published for mandals. They only decide which crop is shown first.</li>
            <li>The advice covers rainfed kharif crops. It does not know your seed, pests or prices.</li>
            <li>The Telugu and Hindi texts have been written with care but still need a review by an agriculture expert who speaks the language.</li>
          </ul>
        </div>
      </Band>
    </>
  );
}
