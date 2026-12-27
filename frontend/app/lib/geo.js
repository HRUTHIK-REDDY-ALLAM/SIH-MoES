// Map shapes: GeoJSON to SVG paths in a plane 1000 units wide, once per visit.
import { load } from "./data";

const K = 253; // units per degree of latitude
const LON0 = 77.2;
const LAT0 = 19.95;
const COS = Math.cos((17.9 * Math.PI) / 180);

export const project = (lon, lat) => [(lon - LON0) * COS * K, (LAT0 - lat) * K];

const ringsOf = (g) => (g.type === "Polygon" ? [g.coordinates] : g.coordinates);

function shape(geometry) {
  const polygons = ringsOf(geometry).map((poly) => poly.map((ring) => ring.map(([x, y]) => project(x, y))));
  const d = polygons.flatMap((poly) => poly.map((ring) => `M${ring.map((p) => `${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join("L")}Z`)).join("");
  // Middle of the largest part, for labels
  let best = [0, 0, 0];
  for (const [ring] of polygons) {
    let a = 0;
    let cx = 0;
    let cy = 0;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const k = ring[j][0] * ring[i][1] - ring[i][0] * ring[j][1];
      a += k;
      cx += (ring[j][0] + ring[i][0]) * k;
      cy += (ring[j][1] + ring[i][1]) * k;
    }
    if (Math.abs(a) > best[0]) best = [Math.abs(a), cx / (3 * a), cy / (3 * a)];
  }
  const all = polygons.flat(2);
  const xs = all.map((p) => p[0]);
  const ys = all.map((p) => p[1]);
  return { d, polygons, x: best[1], y: best[2], box: [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)] };
}

let ready = null;

/** {mandals: [{lgd, name, district, d, x, y, box}], byCode: Map, districts: [...], box} */
export function shapes() {
  ready ??= Promise.all([load("/geo/mandals.json"), load("/geo/districts.json")]).then(([m, d]) => {
    const mandals = m.features.map((f) => ({ lgd: f.properties.id, name: f.properties.n, district: f.properties.d, ...shape(f.geometry) }));
    const districts = d.features.map((f) => ({ name: f.properties.d, ...shape(f.geometry) }));
    const side = (i, f) => f(...districts.map((x) => x.box[i]));
    return {
      mandals,
      districts,
      byCode: new Map(mandals.map((x) => [x.lgd, x])),
      box: [side(0, Math.min), side(1, Math.min), side(2, Math.max), side(3, Math.max)],
    };
  });
  ready.catch(() => {
    ready = null;
  });
  return ready;
}

function inside([x, y], ring) {
  let hit = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i];
    const [xj, yj] = ring[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) hit = !hit;
  }
  return hit;
}

/** LGD code of the mandal around a position, or null outside Telangana. */
export async function mandalAt(lat, lon) {
  const p = project(lon, lat);
  const { mandals } = await shapes();
  const m = mandals.find(({ polygons }) => polygons.some(([outer, ...holes]) => inside(p, outer) && !holes.some((h) => inside(p, h))));
  return m ? m.lgd : null;
}

export function nearestVillage(mandal, lat, lon) {
  const far = (v) => Math.hypot((v.lon - lon) * COS, v.lat - lat);
  return mandal.villages.reduce((a, b) => (a && far(a) <= far(b) ? a : b), null);
}
