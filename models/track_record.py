"""
Varsha: score every advice on the 2021-2026 seasons, from the out-of-sample hindcasts.

Writes data/processed/advice_record.json, shown next to each advice on the website.

Usage:  python -m models.track_record
"""

from __future__ import annotations

import json
from datetime import date, timedelta

import numpy as np

from data import observations
from data.paths import PROCESSED_DIR
from impact import advisory_engine as ae, sowing, water_balance as wb


def percent(a: np.ndarray) -> np.ndarray:
    return np.where(a == 255, np.nan, a / 100.0)


def hindcast_states() -> tuple[list[ae.State], list[dict], np.lib.npyio.NpzFile]:
    obs = observations.load(include_recent=False)
    m = observations.mandals()
    lat, soil_code = m.lat.to_numpy(), (m.soil.to_numpy() == "heavy").astype(int)
    h = np.load(PROCESSED_DIR / "hindcast.npz")
    issues = [date.fromisoformat(s) for s in h["issues"]]
    dry, long_dry, heavy, alive = (percent(h[k]) for k in ("p_dry", "p_long_dry", "p_heavy", "survival"))
    seen_alive = percent(h["survival_seen"])
    flag = lambda a: np.where(a == 255, np.nan, a).astype(float)  # noqa: E731
    seen_dry, seen_heavy = flag(h["y_dry"]), flag(h["y_heavy"])
    states, seen = [], []
    for i, d in enumerate(issues):
        k = obs.index(d)
        eto = wb.usual_eto(d - timedelta(days=119), 120, lat)
        root = {s: wb.soil_moisture(obs.rain[k - 119:k + 1], eto, v["fc"], v["wp"], depth_m=0.9, kc=0.8)
                for s, v in wb.crop_params()["soils"].items()}
        a = alive[i] if np.isfinite(alive[i, 0, 0]) else None
        states.append(ae.State(d, dry[i], long_dry[i, 0], heavy[i, 0], sowing.sowing_rain(obs, d), root, a))
        seen.append({"dry": seen_dry[i], "heavy": seen_heavy[i], "soil_code": soil_code,
                     "alive": np.round(seen_alive[i]) if np.isfinite(seen_alive[i, 0, 0]) else None})
    return states, seen, h


def main():
    states, seen, _ = hindcast_states()
    use = [i for i, (s, o) in enumerate(zip(states, seen)) if np.isfinite(s.dry[0, 0]) and np.isfinite(o["dry"][0, 0])
           and (s.survival is not None or not sowing.in_season(s.issue))]
    r = ae.track_record([states[i] for i in use], [seen[i] for i in use])
    years = sorted({states[i].issue.year for i in use})
    out = {"seasons": years, "forecasts": len(use), "rules": r}
    (PROCESSED_DIR / "advice_record.json").write_text(json.dumps(out, indent=1))
    for k, v in r.items():
        print(f"{k:14s} given {v['given']:7d}  right {v['right']:.0%}  usual {v['usual']:.0%}")


if __name__ == "__main__":
    main()
