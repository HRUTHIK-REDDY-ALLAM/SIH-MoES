"""
Varsha: is a village value better than the plain mandal value?

In 2018 the state network published rain for more gauges than mandals. Each gauge
that shares its mandal with another gauge is hidden in turn, and its rain is
estimated in two ways from the mandal means that remain:

  mandal   the value of its own mandal
  village  the distance-weighted mean Varsha uses (models.forecast.panchayat_weights)

Writes data/reference/village_check.json, shown on the "How it works" page.

Usage:  python -m scripts.check_villages
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from data.fetchers import telangana_odp
from data.observations import mandals
from data.paths import REFERENCE_DIR
from models.forecast import panchayat_weights
from scripts.build_geography import key, similar


def located_gauges() -> tuple[pd.DataFrame, np.ndarray]:
    """2018 monsoon gauges placed at the panchayat office of the same name, and their daily rain."""
    d = telangana_odp.daily(2018)
    d = d[(d.date.dt.year == 2018) & d.date.dt.month.isin([6, 7, 8, 9]) & (d.station.astype(str).str.len() > 1)]
    cw = pd.read_csv(REFERENCE_DIR / "gauge_crosswalk.csv", encoding="utf-8").dropna(subset=["lgd"])
    d = d.merge(cw, left_on=["district", "mandal"], right_on=["source_district", "source_mandal"])
    rain = d.groupby(["date", "lgd", "station"]).rain.mean().unstack(["lgd", "station"])
    rain = rain.loc[:, rain.notna().sum() >= 115]
    gp = pd.read_csv(REFERENCE_DIR / "panchayats.csv", encoding="utf-8", keep_default_na=False)
    by = dict(tuple(gp.groupby("block_lgd")))
    rows = []
    for lgd, station in rain.columns:
        c = by.get(int(lgd))
        scores = [] if c is None else [(similar(key(station), key(n)), la, lo) for n, la, lo in zip(c.name, c.lat, c.lon)]
        best = max(scores, default=(0, None, None))
        rows.append((int(lgd), station, *(best[1:] if best[0] >= 0.86 else (np.nan, np.nan))))
    return pd.DataFrame(rows, columns=["lgd", "station", "lat", "lon"]).astype({"lat": float, "lon": float}), rain.fillna(0).to_numpy(float)


def main():
    g, rain = located_gauges()
    codes = mandals().lgd.to_numpy()
    col = {c: i for i, c in enumerate(codes)}
    own = np.array([col[x] for x in g.lgd])
    total, count = np.zeros((len(rain), len(codes))), np.zeros(len(codes))
    for i, m in enumerate(own):
        total[:, m] += rain[:, i]
        count[m] += 1
    test = [i for i in range(len(g)) if count[own[i]] >= 2 and np.isfinite(g.lat[i])]
    cols, w = panchayat_weights(g.lat.to_numpy()[test], g.lon.to_numpy()[test], own[test])
    est = {"mandal": [], "village": []}
    for k, i in enumerate(test):
        t, c = total.copy(), count.copy()
        t[:, own[i]] -= rain[:, i]                              # the hidden gauge must not help
        c[own[i]] -= 1
        have = c > 0
        mean = np.divide(t, c, out=np.zeros_like(t), where=have)
        ww = np.where(have[cols[k]], w[k], 0)
        est["mandal"].append(mean[:, own[i]])
        est["village"].append((mean[:, cols[k]] * ww).sum(axis=1) / ww.sum())
    week = lambda x: np.stack([x[a:a + 7].sum(axis=0) for a in range(0, len(x) - 6, 7)])  # noqa: E731
    y = rain[:, test]
    out = {"season": "June to September 2018", "gauges": len(test)}
    for name, e in est.items():
        e = np.stack(e, axis=1)
        out[name] = {"weekly_error_mm": round(float(np.abs(week(e) - week(y)).mean()), 1),
                     "weekly_correlation": round(float(np.mean([np.corrcoef(a, b)[0, 1] for a, b in zip(week(e).T, week(y).T)])), 3)}
    diff = np.abs(week(np.stack(est["mandal"], 1)) - week(y)).mean(0) - np.abs(week(np.stack(est["village"], 1)) - week(y)).mean(0)
    out["gauges_improved_share"] = round(float((diff > 0).mean()), 2)
    (REFERENCE_DIR / "village_check.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
