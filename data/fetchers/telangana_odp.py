"""
Varsha: Telangana Open Data Portal (data.telangana.gov.in), the ground truth.

Daily weather by mandal, measured by the state's gauge and automatic weather
station network (Telangana Development Planning Society):

  2004-2016  daily rainfall, June to September        (one wide file)
  2017       daily rainfall, June to November
  2018 on    daily rainfall, temperature, humidity and wind, all year, updated monthly

The files changed layout many times. This module hides that: `daily()` returns
one tidy table [date, district, mandal, rain, tmin, tmax].

Licence: Government Open Data License - India / Open Government License, India.
"""

from __future__ import annotations

import io
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import numpy as np
import pandas as pd

from data.paths import cache_dir

log = logging.getLogger("varsha.telangana")

FILES = "https://data.telangana.gov.in/sites/default/files"
CATALOGUE = "https://data.telangana.gov.in/api/1/metastore/schemas/dataset/items"
WEATHER_DATASETS = ["60fb90f9-cc37-4c6a-a160-cb76c711698f", "d0cdc94a-01c4-45fc-8b67-c61ba78dc58d"]
RAIN_2004_2016 = f"{FILES}/2004%20to%202016%20Daywise%20Rainfall%20Data.csv"
RAIN_2017 = f"{FILES}/2017%20Daywise%20Rainfall%20June%20to%20November.csv"
GP_FILE = (f"{FILES}/uploaded_resources/Telangana%20Gram%20Panchayat%20offices%20Latitude%20and%20Longitude"
           "%20As%20on%208th%20May%202023.csv")
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september",
          "october", "november", "december"]


def _get(url: str, name: str, refresh: bool = False):
    fn = cache_dir("telangana") / name
    if fn.exists() and not refresh:
        return fn
    err = None
    for attempt in range(4):
        try:
            r = httpx.get(url, timeout=90, follow_redirects=True)
            r.raise_for_status()
            if len(r.content) < 500 or r.content.lstrip()[:1] == b"<":
                raise ValueError("not a CSV file")
            fn.write_bytes(r.content)
            return fn
        except (httpx.HTTPError, ValueError) as e:
            err = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"could not download {name}: {err}")


def weather_files() -> dict[tuple[int, int], str]:
    """(year, month) -> URL for every monthly weather file now on the portal."""
    out = {}
    for ds in WEATHER_DATASETS:
        r = httpx.get(f"{CATALOGUE}/{ds}", timeout=60, follow_redirects=True)
        r.raise_for_status()
        for d in r.json().get("distribution", []):
            d = d.get("data", d)
            title, url = str(d.get("title", "")), d.get("downloadURL") or d.get("accessURL")
            t = title.lower().replace("janaury", "january").replace("feburary", "february")
            month = next((i + 1 for i, m in enumerate(MONTHS) if m in t), None)
            year = re.search(r"20\d\d", t)
            if url and month and year:
                out[int(year.group()), month] = url
    if not out:
        raise RuntimeError("the Telangana portal listed no weather files")
    return out


def _month_table(fn, year: int, month: int) -> pd.DataFrame:
    x = pd.read_csv(fn, encoding="utf-8-sig", encoding_errors="replace", dtype=str)
    names = {c: re.sub(r"[^a-z]", "", c.lower()) for c in x.columns}

    def col(*starts):
        return next((c for c, n in names.items() if n.startswith(starts)), None)

    def num(c):
        return pd.to_numeric(x[c], errors="coerce") if c else np.nan

    # Within one month's file the varying part of the date is the day, whatever
    # the written order (some files mix 05-01-2025 and 01/05/2025).
    parts = x[col("date", "odate")].astype(str).str.extract(r"(\d+)[^\dA-Za-z]+([A-Za-z]+|\d+)[^\dA-Za-z]+(\d+)")
    a, b, c = parts[0], parts[1], parts[2]
    if a.str.len().max() == 4:                                       # 2018-06-01
        day = pd.to_numeric(c, errors="coerce")
        alt = pd.to_numeric(b, errors="coerce")
        day = day.where(alt == month, alt)
    elif b.str.contains("[A-Za-z]", na=False).any():                  # 01-Nov-26
        # Two 2025 files swapped day and month before the month was spelled out,
        # so "06-Apr-25" in the June file is 4 June.
        first = pd.to_numeric(a, errors="coerce")
        named = b.str.lower().str[:3].map({m[:3]: i + 1 for i, m in enumerate(MONTHS)})
        day = first.where(named == month, named.where(first == month))
    else:
        d1, d2 = pd.to_numeric(a, errors="coerce"), pd.to_numeric(b, errors="coerce")
        day = d1 if d2.nunique() == 1 else d2 if d1.nunique() == 1 else d1.where(d2 == month, d2)
    date = pd.to_datetime({"year": year, "month": month, "day": day}, errors="coerce")
    return pd.DataFrame({
        "date": date, "district": x[col("district")].str.strip(), "mandal": x[col("mandal")].str.strip(),
        "station": x[col("location")].str.strip() if col("location") else "",
        "rain": num(col("cummrain", "cumrain", "rain")),
        "tmin": num(col("mintemp", "tempmin")), "tmax": num(col("maxtemp", "tempmax")),
    }).dropna(subset=["date", "mandal"])


def _rain_2004_2016() -> pd.DataFrame:
    x = pd.read_csv(_get(RAIN_2004_2016, "rain_2004_2016.csv"), dtype=str)
    days = [c for c in x.columns if re.fullmatch(r"\d{4}", c)]        # DDMM
    long = x.melt(id_vars=["Year", "New_DIST", "NEW_MANDAL"], value_vars=days, var_name="ddmm", value_name="rain")
    return pd.DataFrame({
        "date": pd.to_datetime(long.Year + "-" + long.ddmm.str[2:] + "-" + long.ddmm.str[:2], errors="coerce"),
        "district": long.New_DIST.str.strip(), "mandal": long.NEW_MANDAL.str.strip(), "station": "",
        "rain": pd.to_numeric(long.rain, errors="coerce"), "tmin": np.nan, "tmax": np.nan,
    }).dropna(subset=["date"])


def _rain_2017() -> pd.DataFrame:
    x = pd.read_csv(_get(RAIN_2017, "rain_2017.csv"), dtype=str)
    return pd.DataFrame({
        "date": pd.to_datetime(x["Date of Rainfall"], format="%d/%m/%y", errors="coerce"),
        "district": x.District.str.strip(), "mandal": x.Mandal.str.strip(), "station": "",
        "rain": pd.to_numeric(x["Actual Rain"], errors="coerce"), "tmin": np.nan, "tmax": np.nan,
    }).dropna(subset=["date"])


def daily(first_year: int = 2004, refresh_latest: bool = False) -> pd.DataFrame:
    """Every daily mandal record, tidy. Values outside physical limits become missing."""
    parts = []
    if first_year <= 2016:
        parts.append(_rain_2004_2016())
    if first_year <= 2017:
        parts.append(_rain_2017())
    files = {k: v for k, v in weather_files().items() if k[0] >= first_year}
    newest = max(files)

    def one(item):
        (y, m), url = item
        fn = _get(url, f"weather_{y}_{m:02d}.csv", refresh=refresh_latest and (y, m) == newest)
        return _month_table(fn, y, m)

    with ThreadPoolExecutor(6) as ex:
        parts += list(ex.map(one, sorted(files.items())))
    out = pd.concat(parts, ignore_index=True)
    out = out[(out.date.dt.year >= first_year)]
    out["rain"] = out.rain.where((out.rain >= 0) & (out.rain <= 700))        # state record is ~650 mm in a day
    out["tmax"] = out.tmax.where((out.tmax > 10) & (out.tmax < 50))
    out["tmin"] = out.tmin.where((out.tmin > 0) & (out.tmin < 40))
    swapped = out.tmin > out.tmax
    out.loc[swapped, ["tmin", "tmax"]] = np.nan
    return out.reset_index(drop=True)


def mandal_names() -> list[tuple[str, str]]:
    """Distinct (district, mandal) spellings over the whole archive."""
    d = daily()
    return sorted(set(zip(d.district, d.mandal)))


def gram_panchayats() -> pd.DataFrame:
    """Gram panchayat offices with LGD codes and coordinates (as published, not corrected)."""
    raw = _get(GP_FILE, "gram_panchayats.csv").read_bytes()
    g = pd.read_csv(io.BytesIO(raw), encoding="utf-8-sig")
    return pd.DataFrame({
        "code": g["Panchayat LGD Code"].astype(int),
        "name": g["Gram Panchayat Name"].astype(str).str.strip(),
        "block_lgd": g["Mandal LGD Code"].astype(int),
        "lat": pd.to_numeric(g["Latitude"], errors="coerce"),
        "lon": pd.to_numeric(g["Longitude"], errors="coerce"),
    })
