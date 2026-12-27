// Reads the compact season files (data/replay/{year}.json, written by backend/publish.py).
const CODE = new Map([..."0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-_"].map((c, i) => [c, i]));

/** One character per mandal: percent in steps of 2, "_" = unknown. */
export const percents = (text) => Array.from(text, (c) => (c === "_" ? null : CODE.get(c) * 2));

/** One character per mandal: what happened in weeks 1 to 4 as bits. true, false or null (not known yet). */
export const happened = (text, week) => Array.from(text, (c) => (c === "_" ? null : Boolean((CODE.get(c) >> week) & 1)));

/** Mandals grouped by the class of their forecast chance: [{low, high, mandals, happened}] */
export function byClass(p, seen, up) {
  const limits = [0, ...up, 100];
  const rows = up.concat(100).map((high, i) => ({ low: limits[i], high, mandals: 0, happened: 0 }));
  p.forEach((v, j) => {
    if (v === null || seen[j] === null) return;
    const r = rows[up.filter((x) => v >= x).length];
    r.mandals += 1;
    r.happened += seen[j] ? 1 : 0;
  });
  return rows;
}
