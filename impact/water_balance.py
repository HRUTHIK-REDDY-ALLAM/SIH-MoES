"""
Varsha: daily soil water balance (FAO-56 single crop coefficient, one bucket).

Used for the soil moisture shown for each mandal and for the question that
matters at sowing time: if I sow today, will the seedlings survive? The bucket is
run on every ensemble member; the share of members in which seedlings live is the
survival chance.

Rain, evapotranspiration and water depths are in mm. Time is always axis 0.
"""

from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache

import numpy as np
import yaml

from data.paths import CONFIG_DIR, PROCESSED_DIR


@lru_cache(maxsize=1)
def crop_params() -> dict:
    with open(CONFIG_DIR / "crop_params.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


CROPS = tuple(crop_params()["crops"])
RAINFED = tuple(c for c in CROPS if crop_params()["crops"][c]["rainfed"])
SOILS = ("light", "heavy")


def sowing_window(crop: str, year: int) -> tuple[date, date]:
    w = crop_params()["crops"][crop]["window"]
    return date(year, *w["start"]), date(year, *w["end"])


def crop_stage(crop: str, days_since_sowing: int) -> str:
    """not_sown, initial, development, mid, late or harvested."""
    if days_since_sowing < 0:
        return "not_sown"
    total = 0
    for name, days in crop_params()["crops"][crop]["stages"].items():
        total += days
        if days_since_sowing < total:
            return name
    return "harvested"


# --- Evapotranspiration ----------------------------------------------------------

def hargreaves(tmin, tmax, doy, lat_deg):
    """Reference evapotranspiration, mm/day (FAO-56 eq. 52, with Ra from eq. 21)."""
    lat = np.radians(lat_deg)
    dr = 1 + 0.033 * np.cos(2 * np.pi * doy / 365)
    decl = 0.409 * np.sin(2 * np.pi * doy / 365 - 1.39)
    ws = np.arccos(np.clip(-np.tan(lat) * np.tan(decl), -1, 1))
    ra = (24 * 60 / np.pi) * 0.0820 * dr * (ws * np.sin(lat) * np.sin(decl) + np.cos(lat) * np.cos(decl) * np.sin(ws))
    return 0.0023 * ((tmin + tmax) / 2 + 17.8) * np.sqrt(np.clip(tmax - tmin, 0.5, None)) * 0.408 * ra


@lru_cache(maxsize=1)
def _temperature_normals() -> tuple[np.ndarray, np.ndarray]:
    with np.load(PROCESSED_DIR / "temperature_normals.npz") as z:
        return z["tmin"], z["tmax"]                                        # [month, mandal]


def usual_eto(first: date, days: int, lat: np.ndarray) -> np.ndarray:
    """[day, mandal] reference evapotranspiration from each mandal's normal temperatures."""
    tmin, tmax = _temperature_normals()
    ds = [first + timedelta(days=i) for i in range(days)]
    month = np.array([d.month - 1 for d in ds])
    doy = np.array([d.timetuple().tm_yday for d in ds])[:, None]
    return hargreaves(tmin[month], tmax[month], doy, lat[None]).astype(np.float32)


# --- The bucket --------------------------------------------------------------------

def infiltration(rain):
    return rain - crop_params()["seedling"]["runoff_share"] * np.clip(rain - 5.0, 0, None)


def soil_moisture(rain: np.ndarray, eto: np.ndarray, fc, wp, depth_m: float = 0.30, kc: float = 0.6) -> np.ndarray:
    """Water left in the root zone on the last day, as a share of what it can hold (0-1). Starts dry."""
    taw = (np.asarray(fc) - np.asarray(wp)) * depth_m * 1000.0
    w = np.zeros(rain.shape[1:], np.float32)
    gain = infiltration(rain)
    for t in range(len(rain)):
        w = np.minimum(w + gain[t], taw)
        w = np.maximum(w - kc * eto[t] * np.clip(w / (0.5 * taw), 0, 1), 0)
    return np.clip(w / taw, 0, 1).astype(np.float32)


def seedlings_survive(rain: np.ndarray, eto: np.ndarray, start: np.ndarray, crop: str, soil: str) -> np.ndarray:
    """
    Would seedlings sown just before day 0 live through the crop's initial stage?

    rain   [day, ..., mandal]     one or many rainfall scenarios
    eto    [day, mandal]
    start  [mandal]               topsoil water at sowing, share of capacity (0-1)
    Returns a bool array [..., mandal].
    """
    cp, sp, s = crop_params()["crops"][crop], crop_params()["soils"][soil], crop_params()["seedling"]
    days = min(cp["stages"]["initial"], len(rain))
    taw = (sp["fc"] - sp["wp"]) * s["root_depth_m"] * 1000.0
    easy = (1 - cp["depletion"]) * taw                                     # below this the crop feels stress
    kc = cp["kc"]["initial"] + s["evaporation_kc"]
    gain = infiltration(rain[:days])
    w = np.broadcast_to(start * taw, rain.shape[1:]).astype(np.float32)
    run = np.zeros(rain.shape[1:], np.int16)
    lost = np.zeros(rain.shape[1:], bool)
    for t in range(days):
        w = np.minimum(w + gain[t], taw)
        ks = np.clip(w / easy, 0, 1)
        w = np.maximum(w - kc * eto[t] * ks, 0)
        run = np.where(ks < s["stress_ks"], run + 1, 0).astype(np.int16)
        lost |= run > s["stress_days"]
    return ~lost
