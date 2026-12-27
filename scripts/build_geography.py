"""
Build the official geography used by Varsha (run once, outputs are committed).

Inputs (all real, downloaded to the cache by this script):
  * LGD block and panchayat boundaries (Local Government Directory, Ministry of
    Panchayati Raj; mirrored by github.com/ramSeraph/indian_admin_boundaries)
  * Telangana gram panchayat offices with coordinates (data.telangana.gov.in)
  * Mandal names used in the Telangana rainfall files (to link gauges to LGD codes)

Outputs:
  data/reference/mandals.csv            588 LGD blocks: code, names (en/te), district, centre, area
  data/reference/gauge_crosswalk.csv    every gauge spelling -> LGD block code, with the method used
  data/reference/panchayats.csv         gram panchayats: LGD code, name, block, coordinates
  frontend/public/geo/mandals.json      simplified block polygons
  frontend/public/geo/districts.json    simplified district polygons

Usage:  python -m scripts.build_geography [--skip-map]
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import subprocess
import sys

import httpx
import numpy as np
import pandas as pd
import pyarrow.compute as pc
import pyarrow.parquet as pq
import shapely
from pyproj import Geod

from data.fetchers import telangana_odp
from data.paths import REFERENCE_DIR, ROOT, cache_dir

RELEASES = "https://github.com/ramSeraph/indian_admin_boundaries/releases/download"
FILES = {
    "blocks.parquet": f"{RELEASES}/blocks/LGD_Blocks.parquet",
    "panchayats.parquet": f"{RELEASES}/panchayats/LGD_panchayats.parquet",
}
GEO_DIR = ROOT / "frontend" / "public" / "geo"
GEOD = Geod(ellps="WGS84")

# LGD keeps a few older spellings; these are the spellings in everyday use.
DISTRICT_DISPLAY = {
    "Jagitial": "Jagtial", "Jangoan": "Jangaon", "Jayashankar Bhupalapally": "Jayashankar Bhupalpally",
    "Kumuram Bheem Asifabad": "Komaram Bheem Asifabad", "Ranga Reddy": "Rangareddy",
    "Medchal Malkajgiri": "Medchal-Malkajgiri",
}

# The LGD file cuts Telugu names at 17 letters, has a few typing errors, and leaves out towns.
# These are the full, everyday spellings.
MANDAL_DISPLAY = {"Aidilabad Rural": "Adilabad Rural"}
TELUGU_NAMES = {
    "Jangaon": "జనగామ", "Bhongir": "భువనగిరి", "Ghanpur (Station)": "ఘన్‌పూర్ (స్టేషన్)", "Annapureddypalli": "అన్నపురెడ్డిపల్లి",
    "Mutharam (Mahadevpur)": "ముత్తారం (మహాదేవపూర్)", "Mutharam (Manthani)": "ముత్తారం (మంథని)", "Kaloor Thimmandoddi": "కాలూర్ తిమ్మన్‌దొడ్డి",
    "Thimmapur (L.M.D.)": "తిమ్మాపూర్ (ఎల్.ఎం.డి.)", "Tadvai": "తాడ్వాయి", "Pedda Adiserlapally": "పెద్ద అడిశర్లపల్లి",
    "Abdullapurmet": "అబ్దుల్లాపూర్‌మెట్", "Jilled Chowdergudem": "జిల్లెడ్ చౌదర్‌గూడెం",
    "Chinthalapalem Mallareddygudem": "చింతలపాలెం (మల్లారెడ్డిగూడెం)", "Adilabad Urban": "ఆదిలాబాద్ అర్బన్",
    "Kothagudem": "కొత్తగూడెం", "Hanamkonda": "హనుమకొండ", "Khazipet": "కాజీపేట", "Khila Warangal": "ఖిలా వరంగల్", "Warangal": "వరంగల్",
    "Amberpet": "అంబర్‌పేట", "Ameerpet": "అమీర్‌పేట", "Asifnagar": "ఆసిఫ్‌నగర్", "Bahadurpura": "బహదూర్‌పురా", "Bandlaguda": "బండ్లగూడ",
    "Charminar": "చార్మినార్", "Golconda": "గోల్కొండ", "Himayathnagar": "హిమాయత్‌నగర్", "Khairthabad": "ఖైరతాబాద్",
    "Marredpally": "మారేడ్‌పల్లి", "Musheerabad": "ముషీరాబాద్", "Nampally": "నాంపల్లి", "Saidabad": "సైదాబాద్",
    "Secunderabad": "సికింద్రాబాద్", "Shaikpet": "షేక్‌పేట", "Tirumalagiry": "తిరుమలగిరి", "Karimnagar Rural": "కరీంనగర్ రూరల్",
    "Kothapally": "కొత్తపల్లి", "Khammam (Urban)": "ఖమ్మం అర్బన్", "Mahabubnagar Urban": "మహబూబ్‌నగర్ అర్బన్", "Mancherial": "మంచిర్యాల",
    "Naspur": "నస్పూర్", "Alwal": "అల్వాల్", "Bachupally": "బాచుపల్లి", "Balanagar": "బాలానగర్", "Dundigal Gandimaisamma": "దుండిగల్ గండిమైసమ్మ",
    "Kapra": "కాప్రా", "Kukatpally": "కూకట్‌పల్లి", "Malkajgiri": "మల్కాజ్‌గిరి", "Medipally": "మేడిపల్లి", "Quthbullapur": "కుత్బుల్లాపూర్",
    "Uppal": "ఉప్పల్", "Khanapur": "ఖానాపూర్", "Nirmal": "నిర్మల్", "Pembi": "పెంబి", "Nizamabad North": "నిజామాబాద్ నార్త్",
    "Nizamabad South": "నిజామాబాద్ సౌత్", "Ramagundam": "రామగుండం", "Sircilla": "సిరిసిల్ల", "Balapur": "బాలాపూర్", "Gandipet": "గండిపేట",
    "Hayathnagar": "హయత్‌నగర్", "Kothur": "కొత్తూరు", "Nandigama": "నందిగామ", "Rajendranagar": "రాజేంద్రనగర్", "Saroornagar": "సరూర్‌నగర్",
    "Serilingampally": "శేరిలింగంపల్లి", "Ramchandrapuram": "రామచంద్రాపురం", "Raipole": "రాయపోల్",
}


def fix_names(m: pd.DataFrame) -> pd.DataFrame:
    m["name"] = m["name"].replace(MANDAL_DISPLAY)
    # Tadvai and Kothapally exist twice; the fixed spelling suits both.
    m["name_te"] = [TELUGU_NAMES.get(n, t) if (n in TELUGU_NAMES) else t for n, t in zip(m["name"], m["name_te"])]
    m["name_te"] = m.name_te.str.normalize("NFC").str.replace(r"\s*\(", " (", regex=True).str.strip()
    return m


# Old (2016) district -> the present districts its mandals ended up in.
DISTRICT_SPLITS = {
    "jayashankar": ["Jayashankar Bhupalapally", "Mulugu"],
    "warangalrural": ["Warangal", "Hanumakonda"], "warangalurban": ["Hanumakonda", "Warangal"],
    "warangal": ["Warangal", "Hanumakonda"],
    "mahabubnagar": ["Mahabubnagar", "Narayanpet", "Vikarabad"],
    "bhadradrikothagudem": ["Bhadradri Kothagudem", "Khammam", "Mulugu"],
    "sangareddy": ["Sangareddy", "Medak"], "yadadribhuvanagiri": ["Yadadri Bhuvanagiri", "Jangoan"],
    "siddipet": ["Siddipet", "Jangoan"], "jangaon": ["Jangoan", "Siddipet", "Yadadri Bhuvanagiri"],
    "rangareddy": ["Ranga Reddy", "Nagarkurnool", "Vikarabad"], "jagtial": ["Jagitial", "Karimnagar"],
}

# Spellings that no string rule can settle, checked by hand against the LGD list.
# Key: mandal, or "district/mandal" where the same name exists twice. Value: LGD block code.
OVERRIDES = {
    "mutharammanthani": "Mutharam (Manthani)", "mutharammahadevpur": "Mutharam (Mahadevpur)",
    "ghanapurmulug": "Ghanapur (Mulug)", "ganpurstn": "Ghanpur (Station)", "kaddampeddur": "Kaddam (Peddur)",
    "sirpuru": "Sirpur (U)", "sirpurt": "Sirpur (T)", "anumulahaliya": "Anumula", "inole": "Inavole",
    "chinthalapalem": "Chinthalapalem Mallareddygudem", "watpalle": "Vatpally", "naykal": "Nyalkal",
    "vailpur": "Velpur", "antargoan": "Anthergaon", "gannervaram": "Ganneruvaram",
    "choudergudem": "Jilled Chowdergudem", "bheemadevarapalle": "Bheemadevarapalli", "anthakkapeta": "Akkannapet",
    "khammamrural": 5071, "khammamurban": 5072, "karimnagar": 5018, "karimnagarrural": 7215,
    "mahabubnagarrural": 5243, "mahabubnagaru": 7329, "mahabubnagarurban": 7329, "mahabubnagar": 7329,
    "siddipetrural": 5306, "siddipeturban": 7331, "adilabadurban": 4634,
    "warangal/atmakur": 5657, "yadadri/gundala": 5330, "jangaon/gundala": 5330,
}
# Mandals carved out after this LGD boundary release (or fully urban): no polygon of their own.
NO_BOUNDARY = {"alur", "jagtial/bheemaram", "kamareddy/palwancha", "sangareddy/nizampet", "bhadrachalam"}


def norm(s) -> str:
    return re.sub(r"[^a-z]", "", str(s).lower())


def key(s) -> str:
    """Rough phonetic key: Telugu names are romanised in many ways."""
    s = norm(re.sub(r"\(.*?\)", "", str(s)))
    for a, b in (("ee", "i"), ("oo", "u"), ("sh", "s"), ("th", "t"), ("dh", "d"), ("bh", "b"), ("gh", "g"),
                 ("kh", "k"), ("ph", "p"), ("ch", "c"), ("w", "v"), ("y", "i"), ("z", "j")):
        s = s.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", s)


def similar(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a, b).ratio()


_TE = dict(zip("అఆఇఈఉఊఋఎఏఐఒఓఔకఖగఘఙచఛజఝఞటఠడఢణతథదధనపఫబభమయరఱలళవశషసహంః",
               ["a", "a", "i", "i", "u", "u", "ru", "e", "e", "ai", "o", "o", "au", "k", "kh", "g", "gh", "n", "ch", "chh", "j",
                "jh", "n", "t", "th", "d", "dh", "n", "t", "th", "d", "dh", "n", "p", "ph", "b", "bh", "m", "y", "r", "r", "l",
                "l", "v", "sh", "sh", "s", "h", "m", "h"]))
_TE_SIGN = dict(zip("ాిీుూృెేైొోౌ", ["a", "i", "i", "u", "u", "ru", "e", "e", "ai", "o", "o", "au"]))


def romanise(te: str) -> str:
    """Rough Latin spelling of a Telugu name, only used to check it belongs to the English one."""
    out = []
    for i, ch in enumerate(te):
        if ch in _TE_SIGN:
            out.append(_TE_SIGN[ch])
        elif ch in _TE:
            nxt = te[i + 1] if i + 1 < len(te) else ""
            consonant = "క" <= ch <= "హ"
            out.append(_TE[ch] + ("a" if consonant and nxt not in _TE_SIGN and nxt != "్" else ""))
    return "".join(out)


def fetch_inputs():
    out = cache_dir("lgd")
    for name, url in FILES.items():
        fn = out / name
        if fn.exists():
            continue
        print("downloading", name, flush=True)
        with httpx.stream("GET", url, follow_redirects=True, timeout=120) as r:
            r.raise_for_status()
            with open(fn.with_suffix(".part"), "wb") as f:
                for chunk in r.iter_bytes(1 << 20):
                    f.write(chunk)
        fn.with_suffix(".part").replace(fn)
    return out


def telangana_rows(path, column: str) -> pd.DataFrame:
    table = pq.read_table(path)
    return table.filter(pc.equal(pc.utf8_upper(table[column]), "TELANGANA")).to_pandas()


def pretty(name: str) -> str:
    s = re.sub(r"\s+", " ", str(name).replace("(", " (").replace("  ", " ")).strip()
    s = s.title() if s.isupper() else s
    return re.sub(r"\((\w)\)", lambda m: f"({m.group(1).upper()})", s)


def build_blocks(src) -> tuple[pd.DataFrame, np.ndarray]:
    b = telangana_rows(src / "blocks.parquet", "state")
    # "structure" repairs a boundary without leaving stray line slivers behind
    geom = shapely.make_valid(shapely.from_wkb(b.geometry.to_list()), method="structure", keep_collapsed=False)
    p = telangana_rows(src / "panchayats.parquet", "stname")
    te = (p[p.pan_local.astype(str).str.contains(r"[\u0C00-\u0C7F]", regex=True)]
          .assign(code=lambda d: pd.to_numeric(d.blklgdcode)).groupby("code").pan_local.agg(lambda s: s.mode().iat[0]))
    pt = shapely.point_on_surface(geom)
    cen = shapely.centroid(geom)
    inside = shapely.contains(geom, cen)
    pt = np.where(inside, cen, pt)
    m = pd.DataFrame({
        "lgd": b.block_lgd.astype(int).to_numpy(), "name": [pretty(x) for x in b.block_name],
        "name_lgd": b.block_name.to_numpy(), "district_lgd": b.dist_lgd.astype(int).to_numpy(),
        "district_name_lgd": b.district.to_numpy(),
        "district": [DISTRICT_DISPLAY.get(x, x) for x in b.district],
        "lat": np.round(shapely.get_y(pt), 5), "lon": np.round(shapely.get_x(pt), 5),
        "area_km2": [round(abs(GEOD.geometry_area_perimeter(g)[0]) / 1e6, 1) for g in geom],
    })
    m["name_te"] = m.lgd.map(te).fillna("").str.strip()
    # New mandals sometimes still carry the Telugu name of the mandal they were split from.
    wrong = [bool(t) and similar(key(romanise(t)), key(n)) < 0.5 for t, n in zip(m.name_te, m.name)]
    m.loc[wrong, "name_te"] = ""
    m = fix_names(m)
    order = m.sort_values(["district", "name"]).index
    return m.loc[order].reset_index(drop=True), geom[order.to_numpy()]


def match_gauges(m: pd.DataFrame) -> pd.DataFrame:
    """Link every (district, mandal) spelling in the rainfall files to one LGD block, or to none."""
    names = telangana_odp.mandal_names()
    m = m.assign(k=m.name_lgd.map(key), dn=m.district_name_lgd.map(norm))
    by_name = m.drop_duplicates("name", keep=False).set_index("name").lgd
    rows = []
    for dist, mandal in names:
        if mandal.strip().isdigit():
            continue                        # new mandals the portal lists only by a running number
        dk = re.sub(r"^(jayashankar|kumurambheem|kumarambheem).*", r"\1", norm(dist))
        targets = DISTRICT_SPLITS.get(dk, [])
        pool = m[m.district_name_lgd.isin(targets)] if targets else m[[similar(norm(dist), d) > 0.72 or
                                                                      d.startswith(dk) for d in m.dn]]
        k, lgd, how = key(mandal), None, "none"
        ids = [norm(mandal)] + [f"{p}/{norm(mandal)}" for p in ("warangal", "yadadri", "jangaon", "jagtial",
                                                               "kamareddy", "sangareddy") if norm(dist).startswith(p)]
        hit = next((OVERRIDES[i] for i in ids if i in OVERRIDES), None)
        if any(i in NO_BOUNDARY for i in ids):
            rows.append({"source_district": dist, "source_mandal": mandal, "lgd": None, "method": "no-boundary"})
            continue
        if hit is not None:
            lgd, how = int(hit if isinstance(hit, int) else by_name[hit]), "manual"
        elif len(pool):
            same = pool[pool.k == k]
            if len(same) == 1:
                lgd, how = int(same.lgd.iat[0]), "exact"
            elif len(same) > 1:
                # e.g. Sirpur (T)/(U): prefer the first listed present-day district
                same = same.assign(o=[targets.index(d) if d in targets else 9 for d in same.district_name_lgd])
                lgd, how = int(same.sort_values("o").lgd.iat[0]), "exact-district-order"
            else:
                s = pd.Series([similar(k, x) for x in pool.k], index=pool.index).sort_values(ascending=False)
                if s.iat[0] >= 0.80 and (len(s) == 1 or s.iat[0] - s.iat[1] >= 0.06):
                    lgd, how = int(pool.lgd[s.index[0]]), f"spelling:{s.iat[0]:.2f}"
        if lgd is None:
            same = m[m.k == k]
            if len(same) == 1:
                lgd, how = int(same.lgd.iat[0]), "exact-other-district"
        rows.append({"source_district": dist, "source_mandal": mandal, "lgd": lgd, "method": how})
    return pd.DataFrame(rows)


def build_panchayats(m: pd.DataFrame, geom: np.ndarray, src) -> pd.DataFrame:
    g = telangana_odp.gram_panchayats()
    poly = telangana_rows(src / "panchayats.parquet", "stname")
    pc_geom = shapely.point_on_surface(shapely.make_valid(shapely.from_wkb(poly.geometry.to_list())))
    centre = pd.DataFrame({"code": pd.to_numeric(poly.gpcode, errors="coerce"),
                           "lat": shapely.get_y(pc_geom), "lon": shapely.get_x(pc_geom)}).groupby("code").first()
    idx = {c: i for i, c in enumerate(m.lgd)}
    lat, lon = g.lat.to_numpy(float).copy(), g.lon.to_numpy(float).copy()
    status = np.array(["office"] * len(g), dtype=object)
    for i, (code, block) in enumerate(zip(g.code, g.block_lgd)):
        shape = geom[idx[block]] if block in idx else None
        ok = (15.7 < lat[i] < 20.0) and (77.1 < lon[i] < 81.4)
        if ok and shape is not None and shapely.distance(shape, shapely.Point(lon[i], lat[i])) < 0.03:
            continue
        # Misplaced decimal point, e.g. 19800000 instead of 19.8
        a, b = lat[i], lon[i]
        while a > 100:
            a /= 10
        while b > 100:
            b /= 10
        if (15.7 < a < 20.0) and (77.1 < b < 81.4) and shape is not None and \
                shapely.distance(shape, shapely.Point(b, a)) < 0.03:
            lat[i], lon[i], status[i] = a, b, "office-decimal-fixed"
        elif code in centre.index:
            lat[i], lon[i], status[i] = centre.lat[code], centre.lon[code], "boundary-centre"
        elif shape is not None:
            r = m.loc[idx[block]]
            lat[i], lon[i], status[i] = r.lat, r.lon, "block-centre"
        else:
            status[i] = "drop"
    out = g.assign(lat=np.round(lat, 5), lon=np.round(lon, 5), position=status)
    out = out[(out.position != "drop") & out.block_lgd.isin(m.lgd)]
    return out.drop_duplicates("code").sort_values(["block_lgd", "name"]).reset_index(drop=True)


def write_maps(m: pd.DataFrame, geom: np.ndarray):
    """Simplify with mapshaper so neighbouring blocks keep sharing the same edges."""
    GEO_DIR.mkdir(parents=True, exist_ok=True)
    tmp = cache_dir("lgd") / "blocks_full.geojson"
    feats = [{"type": "Feature", "properties": {"id": int(r.lgd), "n": r["name"], "d": r.district},
              "geometry": shapely.geometry.mapping(g)} for (_, r), g in zip(m.iterrows(), geom)]
    tmp.write_text(json.dumps({"type": "FeatureCollection", "features": feats}), encoding="utf-8")
    npx = "npx.cmd" if sys.platform == "win32" else "npx"
    base = [npx, "--yes", "mapshaper", str(tmp), "snap", "-clean", "-simplify", "weighted", "4%", "keep-shapes", "-clean"]
    subprocess.run([*base, "-o", str(GEO_DIR / "mandals.json"), "format=geojson", "precision=0.0001",
                    "-dissolve", "d", "-o", str(GEO_DIR / "districts.json"), "format=geojson", "precision=0.0001"],
                   check=True)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--skip-map", action="store_true")
    a = a.parse_args()
    REFERENCE_DIR.mkdir(parents=True, exist_ok=True)
    src = fetch_inputs()
    m, geom = build_blocks(src)
    cw = match_gauges(m)
    gp = build_panchayats(m, geom, src)
    m.drop(columns=["name_lgd", "district_name_lgd"]).to_csv(REFERENCE_DIR / "mandals.csv", index=False, encoding="utf-8")
    cw.assign(lgd=cw.lgd.astype("Int64")).to_csv(REFERENCE_DIR / "gauge_crosswalk.csv", index=False, encoding="utf-8")
    gp.to_csv(REFERENCE_DIR / "panchayats.csv", index=False, encoding="utf-8")
    if not a.skip_map:
        write_maps(m, geom)
    print("blocks", len(m), "| Telugu names", int((m.name_te != "").sum()), "| area km2", round(m.area_km2.sum()))
    print("gauge spellings", len(cw), "| matched", int(cw.lgd.notna().sum()), "| blocks with a gauge", cw.lgd.nunique())
    print("methods", cw.method.str.split(":").str[0].value_counts().to_dict())
    print("panchayats", len(gp), gp.position.value_counts().to_dict())


if __name__ == "__main__":
    main()
