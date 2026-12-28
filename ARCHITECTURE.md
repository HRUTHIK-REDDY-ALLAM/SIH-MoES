# How Varsha is built

Smart India Hackathon 2026, problem statement 26086. Built by Team Utkarsh, winners of Smart India Hackathon 2025.

The [README](README.md) says what Varsha does and how to run it. This document says how it works and why it was
built that way.

## From the problem statement to the code

| Asked for | Where it is |
|---|---|
| Probabilistic outlook for 7 to 30 days | `models/forecast.py`: chances for each of the next four weeks |
| Block and panchayat scale | 588 blocks (mandals) and 12,769 gram panchayats of Telangana, by their official LGD codes |
| ENSO, IOD and MJO | `data/drivers.py`, together with regional winds, pressure and moisture |
| Hybrid of machine learning and mathematical models | Climatology, gradient-boosted trees, two weather-model ensembles, a hidden Markov model and a soil water balance |
| Onset thresholds, active and break durations | `config/event_thresholds.yaml`, `models/events.py`, `models/regime.py` |
| Colour-coded risk maps, one to four weeks ahead | `frontend/app/maps` |
| Expert system for crops | `config/advisory_rules.yaml`, `impact/advisory_engine.py` |
| SMS and WhatsApp in regional languages | `backend/messages.py`, `backend/gateway.py`, `backend/understand.py` |
| Farmers and extension officers | Village page, messages, printable bulletins, officer console |

## The way of the data

```mermaid
flowchart LR
  G["Telangana mandal gauges"] --> OBS["Daily rain of 588 mandals,<br/>1991 to today"]
  I["IMD rain grids"] --> OBS
  O["ENSO, Indian Ocean Dipole, MJO"] --> T["Gradient-boosted trees"]
  R["Regional winds and moisture"] --> T
  E["GEFS and ECMWF ensembles"] --> Q["Rain corrected<br/>for each mandal"]
  OBS --> C["Climatology"]
  OBS --> T
  OBS --> Q
  C --> B["Blend"]
  T --> B
  Q --> B
  Q --> W["Soil water balance<br/>on every member"]
  B --> A["Expert system"]
  W --> A
  B --> P["Published files"]
  A --> P
  P --> S["Website"]
  P --> D["API and open data"]
  P --> M["WhatsApp, SMS, notifications"]
  F["Extension officer"] -- approves --> M
```

Website, messages and API read the same published files, so they cannot disagree. Percentages are rounded before the
rules look at them, so an advice always agrees with the number it quotes.

## The forecast, step by step

1. **Observed rain** (`data/observations.py`). The state's own gauges by mandal from 2004 on. The IMD 0.25° grid fills
   the years before, the months the early files leave out, the last few weeks, and days when a gauge was not working.
   A grid average drizzles too often and rains too gently, so it is first adjusted to the gauge climate of the mandal
   (local intensity scaling). Every value carries a flag that says which source it came from.
2. **Drivers** (`data/drivers.py`). Niño 3.4 and RONI, the Dipole Mode Index computed from ERSSTv5, the MJO indices
   RMM1 and RMM2, and from the GEFS analysis the low-level jet, the pressure gradient and moisture in five regions.
   Each index has a publication delay. `known_at(day)` returns only what a forecaster could have had on that day, in
   training as well as live.
3. **Climatology** (`models/climatology.py`). How often each event happened around this date in past years, from a
   21-day window and nearby mandals. This is the baseline that every forecast has to beat.
4. **Trees** (`models/statistical.py`). LightGBM starts from the climatological odds and learns how drivers and recent
   local rain shift them. Without a useful signal the result is exactly the climatology.
5. **Ensembles** (`models/dynamical.py`). A model cell of 25 to 150 km is not a gauge. Each member is interpolated to
   the mandal, and each rain amount is replaced by the one with the same rank in the mandal's own record. There are
   separate maps for each model, group of months and lead time. The member is then joined to the rain that already fell,
   and the same event definitions are applied to it as to the observations.
6. **Blend** (`models/blend.py`). In log-odds, separately for each event and week:

   `forecast = climatology + a + b1 (trees - climatology) + b2 (GEFS - climatology) + b3 (ECMWF - climatology)`

   The weights start from a plain average and move away from it only as far as past seasons support. They are never
   negative. Other sets of weights were fitted for the case that one or both weather models are missing.
7. **Active and break phases** (`models/regime.py`). The chance of a break of 5, 7, 10 or 14 days comes from the
   ensembles. A two-state hidden Markov model of the last weeks' rain says whether a break is under way now.
8. **Villages**. A village value is the distance-weighted mean of the mandals around it. In 2018 the state published
   more gauges than mandals; hiding 361 of them one by one, the weekly error fell from 11.5 mm with the plain mandal
   value to 10.1 mm, and 67% of the gauges improved (`scripts/check_villages.py`).

### What the events mean

| Event | Definition |
|---|---|
| Arrival of the monsoon | From 15 May: the first five days that start with rain and bring at least the mandal's usual wet spell (28 to 77 mm) |
| False start | After it, ten days with less than 5 mm in all, within 30 days |
| Dry spell week | At least five of the seven days lie in a run of seven or more days with less than 2.5 mm |
| Heavy rain | A day with 64.5 mm or more in the week (IMD class) |
| Drier or wetter than usual | Rain of the week in the lowest or highest third of past years |
| Break | Five or more days in June to September with a state average below 2.5 mm |

The arrival follows Moron and Robertson (2014) and the active phase Rajeevan et al. (2010). The rule for a break is our
own: the national rule cannot be met over an area this small, because daily rain cannot fall below zero.

## How it was checked

For each monsoon from 2021 to 2026, everything was fitted again without that season: rain maps, climatology, trees and
blend. The 209 forecasts made this way were compared with the gauges. The website shows all results, also as a replay
of each season next to what happened. The full report is `artifacts/models/skill_report.json`.

Where the skill comes from, for a dry spell week (improvement over climatology, Brier skill score in percent):

| | Week 1 | Week 2 | Week 3 | Week 4 |
|---|---|---|---|---|
| Trees alone | 3.8 | 3.8 | 4.7 | 2.9 |
| GEFS alone | 11.7 | 3.8 | 3.5 | 0.4 |
| ECMWF alone (since 2023, runs about six days old) | -1.3 | -5.7 | -3.8 | -4.4 |
| **Blend** | **17.1** | **9.0** | **8.5** | **5.9** |

No part is good enough alone; together they beat the climatology in all four weeks. What does not work yet is said
as well: breaks of ten or more days are not forecast better than their usual chance, and very heavy rain hardly is.

## From forecast to advice

- **Soil water** (`impact/water_balance.py`): the FAO-56 daily balance, for light and heavy soil.
- **Would seedlings survive if sown today?** (`impact/sowing.py`): the balance runs on every ensemble member for the
  first 30 days of the crop. Varsha says "sow" only when enough rain has fallen (55 mm on light and 70 mm on heavy soil
  in 14 days) and the chance of survival is at least 75%.
- **Rules** (`config/advisory_rules.yaml`): 20 rules for six crops and all growth stages, with texts in three languages
  and their source, the ICAR-CRIDA contingency plans or PJTSAU. Advice includes waiting, protecting seedlings, a
  life-saving irrigation, saving soil moisture, changing the crop and harvesting before rain.
- **Track record** (`models/track_record.py`): how often each advice was right on the seasons 2021 to 2026 is shown with
  the advice itself.

An agronomist can change thresholds and texts in the YAML files without touching the program.

## Messages

- **Joining.** The website never asks for a phone number. A farmer writes from their own phone, for example
  `HANWADA COTTON` or `హన్వాడ పత్తి`, which proves the number and records consent.
- **Sending.** Only when the advice changed, or once a week, and only for mandals an officer approved
  (`VARSHA_SEND=auto` sends without review). A database rule makes a second message for the same forecast impossible.
- **Leaving.** STOP deletes the number. The log keeps the last four digits, for 180 days.
- **Channels.** WhatsApp from Meta or Twilio, SMS from MSG91 with registered templates or Twilio, and browser
  notifications that need no account. A channel without keys is not offered, and nothing pretends to be sent.
- **Reports.** `RAIN 12` or `NO RAIN` stores what a farmer saw, next to the gauge value in the officer console.

## Server

One container runs everything: FastAPI serves the website, the files and the API, and starts the daily run as a separate
process at 07:00, 11:00, 15:00 and 19:00 Indian time. Forecasts are files. The database (SQLite, or PostgreSQL) only
holds officers, subscribers, reviews, the message log, rain reports and feedback.

| If this fails | This happens |
|---|---|
| One weather model is late or down | The blend made for that case is used; the data status page says so |
| Both are down | In the monsoon the trees alone; in the dry season the last forecast stays online |
| Rain or drivers cannot be updated | The last known values are used and their dates are shown |
| The daily run stops half way | Files are replaced one by one and only when complete |
| No new forecast for more than three days | A bar on every page says how old the forecast is; `/api/health` reports an error |
| The reader is offline | The pages and the forecast opened last stay readable |

**Security.** No default account. Passwords are hashed with scrypt, sessions last 12 hours and only a hash of the cookie
is stored. The officer of a district sees and approves only that district. Calls from message providers are checked by
signature or secret. Forms are limited by address, and a content security policy keeps foreign scripts off the website.
The limits are kept in memory, so run one server process.

## Website

Next.js, exported as plain files, so the same site works behind the server, on a free static host or on a computer
without internet. `deploy/static.sh` makes such a copy with a new forecast; `vercel.json` and
`.github/workflows/public-copy.yml` use it. Maps and charts are drawn as SVG without a map service. Texts are in
`frontend/app/text` in English, Telugu and Hindi. The rules are applied in the browser as well as on the server;
`tests/test_parity.py` checks that both give the same words.

## Published files

Under `/data`, free to use: `latest.json` (dates, sources, drivers, state outlook), `map.json` (all mandals),
`mandal/{code}.json` (one mandal and its villages), `search.json`, `advice.json`, `skill.json`, `replay/{year}.json`,
`past/{date}/` and `status.json`. `/api/docs` describes the API.

## Rebuilding everything from the sources

The compact data and the trained models are part of this repository. To make them again (several GB of downloads):

```
pip install -r scripts/requirements.txt
python -m scripts.build_geography
python -m scripts.build_soil
python -m scripts.build_crops
python -m data.observations
python -m data.drivers
python -m data.fetchers.s2s_ensembles gefs
python -m data.fetchers.s2s_ensembles ecmwf
python -m models.train all
python -m models.past
python -m models.track_record
```

## Folders

| Folder | Content |
|---|---|
| `config/` | Event definitions, crops, rules, message texts |
| `data/` | Readers of the sources, compact observations and reference tables |
| `models/` | Climatology, trees, ensembles, blend, verification, live forecast |
| `impact/` | Soil water, sowing, expert system |
| `artifacts/models/` | Trained models, weights, verification report |
| `backend/` | Daily run, publishing, API, messages, officer console |
| `frontend/` | Website |
| `scripts/` | Reference tables, and the check of the data against its sources |
| `tests/` | Offline tests, and live tests marked `network` |

## Limits

- Six seasons are a small sample, and 2026 was harder to forecast than the others.
- The open ECMWF feed is about six days old when it arrives, which costs skill. Runs without this delay would help.
- Another state needs daily rain by block. The method stays the same, the models have to be trained again.
- The Telugu and Hindi texts need a review by an agronomist who speaks the language.
