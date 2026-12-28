// Finding a place by name. Spellings of Telugu names in Latin letters vary, so names are compared by their sound.
import { load } from "./data";

const RULES = [
  [/[^a-z\u0c00-\u0c7f\u0900-\u097f0-9]/g, ""],
  [/aa+/g, "a"],
  [/ee+|ii+/g, "i"],
  [/oo+|uu+/g, "u"],
  [/([bcdgkpt])h/g, "$1"],
  [/w/g, "v"],
  [/ks/g, "x"],
  [/z/g, "j"],
  [/(.)\1+/g, "$1"],
];

export const sound = (s) => RULES.reduce((x, [a, b]) => x.replace(a, b), s.normalize("NFC").toLowerCase());

const toTelugu = (s) => Array.from(s, (c) => (c >= "ऀ" && c <= "ॿ" ? String.fromCharCode(c.charCodeAt(0) + 0x300) : c)).join("");

let index = null;

async function build() {
  const s = await load("/data/search.json");
  const rows = s.mandals.map((m) => ({ lgd: m[0], village: null, name: m[1], te: m[2], district: m[3], keys: [sound(m[1]), sound(m[2] || "-")], m }));
  for (const m of s.mandals) {
    for (const [code, name] of s.villages[m[0]] || []) rows.push({ lgd: m[0], village: code, name, district: m[3], keys: [sound(name)], m });
  }
  return rows;
}

/** Mandals first, then villages; names that begin with the text before names that contain it. */
export async function findPlaces(text, limit = 14) {
  index ??= build();
  const rows = await index.catch((e) => {
    index = null;
    throw e;
  });
  const raw = text.trim();
  if (/^\d{3,8}$/.test(raw)) return rows.filter((r) => String(r.village || r.lgd).startsWith(raw)).slice(0, limit);
  const q = sound(toTelugu(raw));
  if (q.length < 2) return [];
  const rank = (r) => Math.min(...r.keys.map((k) => (k === q ? 0 : k.startsWith(q) ? 1 : k.includes(q) ? 3 : 9))) + (r.village ? 0.5 : 0);
  return rows
    .map((r) => [rank(r), r])
    .filter(([k]) => k < 9)
    .sort((a, b) => a[0] - b[0] || a[1].name.localeCompare(b[1].name))
    .slice(0, limit)
    .map(([, r]) => r);
}
