"""
Varsha: which monsoon crops each mandal actually grows.

Source: Commissioner of Agriculture, Telangana, "Mandal Wise Crop Areas" (one
dataset per district on data.telangana.gov.in), Kharif 2017-18 and 2018-19, the
newest seasons published at this level. Writes data/reference/mandal_crops.csv:
hectares sown per mandal (mean of the two seasons) for the crops Varsha advises on.

Usage:  python -m scripts.build_crops
"""

from __future__ import annotations

import io
import re
from concurrent.futures import ThreadPoolExecutor

import httpx
import pandas as pd

from data.fetchers.telangana_odp import CATALOGUE
from data.paths import REFERENCE_DIR, cache_dir
from scripts.build_geography import key, similar

CROPS = {"cotton": "cotton", "paddy": "paddy", "maize": "maize", "red gram": "redgram", "redgram": "redgram",
         "soyabean": "soybean", "soybean": "soybean", "green gram": "greengram", "greengram": "greengram"}
SEASONS = ("2017-18", "2018-19")
# Short forms and old names used in these files (checked by hand against the LGD list)
ALIASES = {"P a pally": "Pedda Adiserla Palle", "M.nagar rural": "Mahabubnagar Rural", "M nagar urban": "Mahabubnagar Urban",
           "R.C.puram": "Ramachandrapuram", "R.c.puram": "Ramachandrapuram", "Jogipet": "Andole", "Dundigal": "Dundigal Gandimaisamma",
           "Kesavapatnam": "Shankarapatnam"}


def file_list() -> list[str]:
    r = httpx.get(CATALOGUE, timeout=120, follow_redirects=True)
    r.raise_for_status()
    urls = []
    for d in r.json():
        if re.search("mandal wise crop areas", str(d.get("title", "")), re.I):
            for f in d.get("distribution") or []:
                f = f.get("data", f)
                if re.search("kh?arif", str(f.get("title")), re.I) and any(s in str(f.get("title")) for s in SEASONS):
                    urls.append(f["downloadURL"])
    return urls


def table(url: str) -> pd.DataFrame:
    fn = cache_dir("telangana", "crops") / url.rsplit("/", 1)[1]
    if not fn.exists():
        r = httpx.get(url, timeout=90, follow_redirects=True)
        r.raise_for_status()
        fn.write_bytes(r.content)
    d = pd.read_csv(io.BytesIO(fn.read_bytes()), encoding="utf-8-sig", encoding_errors="replace", dtype=str)
    names = {"actualareasown": "area", "actualarea": "area", "districtname": "district", "mandalname": "mandal", "crop": "crop",
             "cropname": "crop"}
    d = d.rename(columns={c: names.get(re.sub("[^a-z]", "", c.lower()), c) for c in d.columns})
    if not {"area", "district", "mandal", "crop"} <= set(d.columns):
        raise ValueError(f"unexpected columns in {url}: {list(d.columns)}")
    d["area"] = pd.to_numeric(d.area.str.replace(",", ""), errors="coerce")
    d["crop"] = d.crop.str.lower().str.replace(r"\s+", " ", regex=True).str.strip().map(CROPS)
    d["season"] = next(s for s in SEASONS if s in url)
    return d.dropna(subset=["crop", "area", "mandal"])[["season", "district", "mandal", "crop", "area"]]


def areas() -> tuple[pd.DataFrame, pd.DataFrame]:
    """(hectares by mandal and crop, spellings of mandals that matched none)"""
    with ThreadPoolExecutor(6) as ex:
        d = pd.concat(list(ex.map(table, file_list())), ignore_index=True)
    d["district"], d["mandal"] = d.district.str.strip(), d.mandal.str.strip().replace(ALIASES)
    m = pd.read_csv(REFERENCE_DIR / "mandals.csv", encoding="utf-8", keep_default_na=False)
    cw = pd.read_csv(REFERENCE_DIR / "gauge_crosswalk.csv", encoding="utf-8").dropna(subset=["lgd"])
    exact = {(key(r.source_district), key(r.source_mandal)): int(r.lgd) for r in cw.itertuples()}
    by_name: dict[str, set[int]] = {}
    for r in cw.itertuples():
        by_name.setdefault(key(r.source_mandal), set()).add(int(r.lgd))
    for r in m.itertuples():
        by_name.setdefault(key(r.name), set()).add(int(r.lgd))
    district_of = dict(zip(m.lgd, m.district))

    def match(district, mandal):
        k = (key(district), key(mandal))
        if k in exact:
            return exact[k]
        c = by_name.get(k[1], set())
        if len(c) == 1:
            return next(iter(c))
        # Districts were redrawn after these files: look state-wide, but accept only a clear single winner.
        pool = sorted(((similar(k[1], key(n)) + 0.1 * (similar(k[0], key(district_of[x])) > 0.8), int(x))
                       for x, n in zip(m.lgd, m.name)), reverse=True)
        (a, first), (b, _) = pool[:2]
        return first if a >= 0.85 and a - b >= 0.05 else None

    pairs = d[["district", "mandal"]].drop_duplicates()
    pairs["lgd"] = [match(a, b) for a, b in zip(pairs.district, pairs.mandal)]
    d = d.merge(pairs, on=["district", "mandal"])
    lost = pairs[pairs.lgd.isna()]
    t = (d.dropna(subset=["lgd"]).groupby(["lgd", "season", "crop"]).area.sum().unstack("season").mean(axis=1)
         .unstack("crop").fillna(0).round(0).astype(int))
    t.index = t.index.astype(int)
    return t, lost


def main():
    t, lost = areas()
    t.to_csv(REFERENCE_DIR / "mandal_crops.csv", encoding="utf-8")
    print("unmatched", len(lost), lost.mandal.tolist()[:20])
    print("mandals with crop areas", len(t), "| hectares", t.sum().to_dict())


if __name__ == "__main__":
    main()
