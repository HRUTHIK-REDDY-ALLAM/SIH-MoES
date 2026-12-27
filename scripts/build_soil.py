"""
Varsha: soil water holding and clay for every mandal and panchayat.

Source: ISRIC SoilGrids 2.0 (Poggio et al. 2021, SOIL 7), 0-30 cm, CC-BY 4.0:
volumetric water at field capacity (33 kPa) and wilting point (1500 kPa), clay.
Read at about 1 km. Adds columns to data/reference/{mandals,panchayats}.csv:

  fc, wp      water held at field capacity and wilting point (m3/m3)
  clay        percent
  soil        "heavy" (black, clayey) or "light" (red, sandy to loamy)

Usage:  python -m scripts.build_soil        (needs tifffile; run after build_geography)
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import httpx
import numpy as np
import pandas as pd
import shapely

from data.paths import REFERENCE_DIR, cache_dir
from scripts.build_geography import build_blocks, fetch_inputs

URL = "https://maps.isric.org/mapserv"
WEST, EAST, SOUTH, NORTH, NX, NY = 77.0, 81.5, 15.7, 20.0, 450, 430
DEPTHS = {"0-5cm": 5, "5-15cm": 10, "15-30cm": 15}
HEAVY_CLAY = 38.0            # percent; gives a quarter of mandals black soil, as in ICAR-CRIDA's district plans


def layer(prop: str, depth: str) -> np.ndarray:
    import tifffile

    fn = cache_dir("soilgrids") / f"{prop}_{depth}.tif"
    if not fn.exists():
        epsg = "http://www.opengis.net/def/crs/EPSG/0/4326"
        q = [("map", f"/map/{prop}.map"), ("SERVICE", "WCS"), ("VERSION", "2.0.1"), ("REQUEST", "GetCoverage"),
             ("COVERAGEID", f"{prop}_{depth}_mean"), ("FORMAT", "GEOTIFF_INT16"), ("SUBSET", f"long({WEST},{EAST})"),
             ("SUBSET", f"lat({SOUTH},{NORTH})"), ("SUBSETTINGCRS", epsg), ("OUTPUTCRS", epsg),
             ("SCALESIZE", f"long({NX}),lat({NY})"), ("INTERPOLATION", "AVERAGE")]
        r = httpx.get(URL, params=q, timeout=120, headers={"User-Agent": "varsha-monsoon-outlook/1.0"})
        r.raise_for_status()
        if r.content[:2] not in (b"II", b"MM"):
            raise RuntimeError(f"SoilGrids did not return a map for {prop} {depth}: {r.text[:200]}")
        fn.write_bytes(r.content)
    a = tifffile.imread(fn).astype(float)
    if a.shape != (NY, NX):
        raise ValueError(f"unexpected raster size {a.shape}")
    return np.where(a <= 0, np.nan, a)


def topsoil(prop: str) -> np.ndarray:
    """Depth-weighted mean over 0-30 cm."""
    return sum(layer(prop, d) * w for d, w in DEPTHS.items()) / sum(DEPTHS.values())


def fill_near(a: np.ndarray, steps: int = 6) -> np.ndarray:
    """Water bodies and towns have no soil value: use the nearest mapped soil within a few km."""
    a = a.copy()
    for _ in range(steps):
        p = np.pad(a, 1, constant_values=np.nan)
        near = np.stack([p[1 + dy:p.shape[0] - 1 + dy, 1 + dx:p.shape[1] - 1 + dx] for dy in (-1, 0, 1) for dx in (-1, 0, 1)])
        with np.errstate(all="ignore"):
            m = np.nanmean(near, axis=0)
        a = np.where(np.isnan(a), m, a)
    return a


def main():
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(lambda x: layer(*x), [(p, d) for p in ("wv0033", "wv1500", "clay") for d in DEPTHS]))
    fields = {"fc": topsoil("wv0033") / 1000, "wp": topsoil("wv1500") / 1000, "clay": topsoil("clay") / 10}
    fields = {k: fill_near(v) for k, v in fields.items()}
    lon = WEST + (np.arange(NX) + 0.5) * (EAST - WEST) / NX
    lat = NORTH - (np.arange(NY) + 0.5) * (NORTH - SOUTH) / NY

    m, geom = build_blocks(fetch_inputs())
    old = pd.read_csv(REFERENCE_DIR / "mandals.csv", encoding="utf-8", keep_default_na=False)
    assert (old.lgd.to_numpy() == m.lgd.to_numpy()).all()
    X, Y = np.meshgrid(lon, lat)
    pts = shapely.points(X.ravel(), Y.ravel())
    block, cell = shapely.STRtree(pts).query(geom, predicate="contains")
    for k, v in fields.items():
        s = pd.Series(v.ravel()[cell]).groupby(block).mean().reindex(range(len(m)))
        i = np.clip(((NORTH - m.lat) / (NORTH - SOUTH) * NY).astype(int), 0, NY - 1)
        j = np.clip(((m.lon - WEST) / (EAST - WEST) * NX).astype(int), 0, NX - 1)
        old[k] = s.fillna(pd.Series(v[i, j])).round(3 if k != "clay" else 1).to_numpy()
    old["soil"] = np.where(old.clay >= HEAVY_CLAY, "heavy", "light")

    gp = pd.read_csv(REFERENCE_DIR / "panchayats.csv", encoding="utf-8", keep_default_na=False)
    i = np.clip(((NORTH - gp.lat) / (NORTH - SOUTH) * NY).astype(int), 1, NY - 2)
    j = np.clip(((gp.lon - WEST) / (EAST - WEST) * NX).astype(int), 1, NX - 2)
    for k, v in fields.items():
        near = np.stack([v[i + a, j + b] for a in (-1, 0, 1) for b in (-1, 0, 1)])
        gp[k] = np.nanmean(near, axis=0).round(3 if k != "clay" else 1)
    gp["soil"] = np.where(gp.clay >= HEAVY_CLAY, "heavy", "light")
    old.to_csv(REFERENCE_DIR / "mandals.csv", index=False, encoding="utf-8")
    gp.to_csv(REFERENCE_DIR / "panchayats.csv", index=False, encoding="utf-8")
    print(old[["fc", "wp", "clay"]].describe().round(3).loc[["min", "25%", "50%", "75%", "max"]].to_string())
    print("heavy-soil mandals:", int((old.soil == "heavy").sum()), "| missing:", int(old[["fc", "wp", "clay"]].isna().sum().sum()),
          int(gp[["fc", "wp", "clay"]].isna().sum().sum()))
    print(old.groupby("district").clay.mean().sort_values().round(1).to_dict())


if __name__ == "__main__":
    main()
