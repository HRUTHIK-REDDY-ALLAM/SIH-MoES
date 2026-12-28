# Varsha (వర్ష)

Monsoon outlook and crop advice for every mandal and village of Telangana, one to four weeks ahead.

**Built by Team Utkarsh, winners of Smart India Hackathon 2025**, for Smart India Hackathon 2026, problem
statement 26086: *Hyperlocal Monsoon Onset & Break Prediction System (Block/Village Scale)*, Ministry of Earth
Sciences / NCMRWF. This is a prototype, not an official website of the Government of India.

**Open the website: https://hruthik-reddy-allam.github.io/SIH-MoES/** It gets a new forecast twice a day. Messages,
feedback and the officer console need the full server (see [Run it](#run-it)).

![Home page with the forecast of 2 July 2026](docs/home.jpg)

## What it does

- **Risk maps** of all 588 mandals for weeks 1 to 4: arrival of the monsoon, dry spells, heavy rain, rainfall,
  drier than usual. Each as a chance in percent, also compared with the usual chance for that place and date.
- **Crop advice** for 12,769 gram panchayats, from the rain that fell, the soil, the sowing date and the forecast,
  with its reason and source, in Telugu, Hindi and English.
- **Messages** by WhatsApp, SMS or phone notification, only when the advice changes or once a week. Farmers join by
  writing first; STOP deletes their number.
- **Officer console** to approve, hold or annotate the advice of a district before it is sent, and to read the rain
  that farmers report.
- **District bulletins** for printing, a **replay** of the monsoons 2021 to 2026 next to what the gauges measured,
  and an **accuracy** page that shows the weak results too.

| Dry spell forecast of 2 July 2026 | The same forecast and what happened | Advice in Telugu |
|---|---|---|
| ![Risk map](docs/map.jpg) | ![Replay](docs/replay.jpg) | ![Advice on a phone](docs/advice-telugu.jpg) |

## Data

| Data | Source |
|---|---|
| Daily rain of the mandal gauges since 2004, crop areas | Telangana Open Data Portal |
| Daily rain on a 0.25° grid | India Meteorological Department |
| Ensemble forecasts for 35 and 46 days | NOAA GEFS (31 members) and ECMWF (101 members), via dynamical.org, CC BY 4.0 |
| ENSO, Indian Ocean Dipole, MJO | NOAA CPC, NOAA ERSSTv5, Bureau of Meteorology |
| Soil | ISRIC SoilGrids 2.0, CC BY 4.0 |
| Mandals and villages | Local Government Directory, Telangana panchayat offices |
| Crop rules | ICAR-CRIDA contingency plans, PJTSAU |

Rain, climate indices, crop areas and places come from these sources only; nothing is made up.
`python -m scripts.prove_data` downloads a random sample from the official sources again and compares it with the files
in this repository, value by value.

## How the forecast is made

1. The usual chance of each event for the mandal and date (climatology).
2. LightGBM models that add ENSO, IOD, MJO, regional winds and moisture, and recent rain.
3. Both weather-model ensembles, corrected for each mandal by quantile mapping.
4. A blend of the three. If a weather model is late, a blend made without it is used.
5. A hidden Markov model for active and break phases, a FAO-56 soil water balance, and an expert system whose rules
   are in `config/advisory_rules.yaml`. Event definitions are in `config/event_thresholds.yaml`.

Website, messages and API all read the same published files. [ARCHITECTURE.md](ARCHITECTURE.md) explains each step.

## How good it is

For each monsoon from 2021 to 2026 the system was trained without that season and then made 209 forecasts in all,
compared with the gauges. Improvement over the usual chance (Brier skill score, in percent):

| Event | Week 1 | Week 2 | Week 3 | Week 4 |
|---|---|---|---|---|
| Monsoon arrival | 13.7 | 9.7 | 7.3 | 5.0 |
| Dry spell | 17.1 | 9.0 | 8.5 | 5.9 |
| Heavy rain | 6.4 | 4.1 | 2.6 | 1.7 |
| Drier than usual | 18.4 | 12.5 | 9.2 | 6.6 |

- In 2026 alone the dry spell forecast was weak: 8, 1, 1 and -3.
- Would the seedlings have survived? Tested for five rainfed crops in every mandal with the measured rain and a soil
  water balance: sowing at the first rain failed in 17.9% of cases, the plain rain rule in 6.4%, Varsha in 5.1%. In
  2026 the plain rain rule did better (10.9% against 12.8%).

## Run it

Needs about 2 GB of memory. With Docker:

```
cp .env.example .env
docker compose up -d --build
```

Open http://localhost:8000. A new server makes its first forecast by itself in a few minutes, and then a new one four
times a day.

For a public server set `VARSHA_DOMAIN` and `VARSHA_PUBLIC_URL` in `.env` and use
`docker compose --profile https up -d --build`. It gets its HTTPS certificate by itself.

Without Docker (Python 3.12, Node 22; on Windows set `PYTHONUTF8=1`):

```
pip install -r requirements-dev.txt
cd frontend && npm ci && npm run build && cd ..
python -m uvicorn backend.main:app --port 8000
```

- **Officers:** `docker compose exec -u varsha varsha python -m backend.manage add-officer NAME --district Nalgonda`
- **WhatsApp and SMS** need your own provider account; each setting is explained in `.env.example`.
  `python -m backend.manage channels` shows what is set up, `test-message` sends a test.
- **SMS in India** must be registered text by text (DLT). `python -m backend.manage dlt-templates > templates.csv` lists
  every text. Write the approved template numbers into `config/dlt_templates.yaml` before you build the image:

  ```yaml
  sow_now:
    te: "NUMBER OF THE TELUGU TEMPLATE"
    hi: "NUMBER OF THE HINDI TEMPLATE"
    en: "NUMBER OF THE ENGLISH TEMPLATE"
  ```

- **Health:** `/api/config` for the host's health check, `/api/health` for monitoring. API documentation: `/api/docs`.
- **Where to host:** any computer or cloud server with Docker, best in India. The Telangana portal did not answer when we
  tested from abroad; Varsha then takes the latest weeks from the IMD grid and says so on its data status page.
- **Free public copy**, without messages and officer console: `.github/workflows/public-copy.yml` publishes the website
  with a new forecast on GitHub Pages, twice a day and at every push to `main`. In a copy of this repository choose
  "GitHub Actions" under Settings, Pages, and set the variable `PAGES_ENABLED` to `true`. Vercel works too, with
  `vercel.json`.

## Tests

```
ruff check .
pytest
pytest -m network
```

The last one downloads today's data and makes a full forecast.

## Known limits

- The Telugu and Hindi texts have not been reviewed by an agronomist who speaks the language.
- Weeks three and four carry little information; the website says so.
