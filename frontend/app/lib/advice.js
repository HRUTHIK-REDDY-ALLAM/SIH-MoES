// The advice for one place, crop and sowing date, from the published files.
// The message service does the same in backend/advice.py; tests/test_parity.py checks that both give the same words.

const DAY = 86400000;
const time = (iso) => Date.parse(`${iso}T00:00:00Z`);
const iso = (y, [m, d]) => `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;

export const daysBetween = (a, b) => Math.round((time(b) - time(a)) / DAY);
export const addDays = (d, n) => new Date(time(d) + n * DAY).toISOString().slice(0, 10);

export function fill(text, values) {
  return text.replace(/\{(\w+)\}/g, (all, k) => (values[k] === undefined || values[k] === null ? all : values[k]));
}

export const capital = (s) => s.slice(0, 1).toUpperCase() + s.slice(1);

export function formatDay(A, day, lang) {
  return `${Number(day.slice(8))} ${A.months[lang][Number(day.slice(5, 7)) - 1]}`;
}

export function cropName(A, crop, lang) {
  const name = A.crops[crop] ? A.crops[crop].name[lang] : A.crop_names[crop][lang];
  return lang === "en" ? name.toLowerCase() : name;
}

export function sowingWindow(A, crop, year) {
  const w = A.crops[crop].window;
  return [iso(year, w.start), iso(year, w.end)];
}

export function stageOn(A, crop, sown, issue) {
  if (!sown || sown > issue) return "not_sown";
  const days = daysBetween(sown, issue);
  let total = 0;
  for (const [name, n] of Object.entries(A.crops[crop].stages)) {
    total += n;
    if (days < total) return name;
  }
  return "harvested";
}

function lateCrops(A, crop, day) {
  const y = day.slice(0, 4);
  const list = day <= `${y}-07-31` ? A.late_crops.until_jul_31 : day <= `${y}-08-20` ? A.late_crops.until_aug_20 : [];
  return list.filter((c) => c !== crop);
}

/** [main rule, extra rule or null] for a published block (a mandal's `here`, or a village). */
export function rulesFor(A, here, crop, soil, stage) {
  const crops = Object.keys(A.crops);
  const soils = Object.keys(A.soils);
  const k = (crops.indexOf(crop) * soils.length + soils.indexOf(soil)) * A.stages.length + A.stages.indexOf(stage);
  const main = A.order[A.chars.indexOf(here.main[k])];
  return [main, here.extra[k] === "_" ? null : A.order[A.chars.indexOf(here.extra[k])]];
}

export function valuesFor(A, mandal, here, crop, soil, lang) {
  const issue = mandal.issue;
  const year = Number(issue.slice(0, 4)) + (issue.slice(5) > "10-15" ? 1 : 0);
  const [first, last] = sowingWindow(A, crop, year);
  const combo = A.combos.indexOf(`${crop}:${soil}`);
  return {
    p_dry1: here.p.dry[0],
    p_dry2: here.p.dry[1],
    u_dry2: here.usual.dry[1],
    p_heavy1: here.p.heavy[0],
    u_heavy1: here.usual.heavy[0],
    rain14: here.rain14,
    survival: here.survival && combo >= 0 ? here.survival[combo] : null,
    spell: here.longest[2],
    soil_water: here.water[Object.keys(A.soils).indexOf(soil)],
    false_rate: mandal.onset.false_rate,
    usual_onset: formatDay(A, mandal.onset.usual[1], lang),
    crop: cropName(A, crop, lang),
    start: formatDay(A, first, lang),
    end: formatDay(A, last, lang),
    need: A.soils[soil].need,
    alternatives: lateCrops(A, crop, issue > last ? issue : last).map((c) => cropName(A, c, lang)).join(", "),
  };
}

export function render(A, rule, values, lang) {
  const r = A.rules[rule];
  const f = (t) => capital(fill(t[lang], values));
  return { rule, level: r.level, title: f(r.title), text: f(r.text), do: r.do.map(f), source: r.source, check: r.check };
}

export function adviceFor(A, mandal, village, { crop, soil, sown, lang }) {
  const here = village || mandal.here;
  const ground = soil || (village || mandal).soil;
  const stage = stageOn(A, crop, sown, mandal.issue);
  const [main, extra] = rulesFor(A, here, crop, ground, stage);
  const values = valuesFor(A, mandal, here, crop, ground, lang);
  return { crop, soil: ground, stage, values, main: render(A, main, values, lang), extra: extra && render(A, extra, values, lang) };
}

// --- Place names ---------------------------------------------------------------------------------------

const SHORT = { 0x0c0e: 0x090f, 0x0c12: 0x0913, 0x0c46: 0x0947, 0x0c4a: 0x094b, 0x0c31: 0x0930, 0x0c33: 0x0932 };

/** A Telugu place name in Devanagari (same rules as hindi_name in backend/advice.py). */
export function hindiName(te) {
  const word = (w) => {
    if (!w.replace(/[()]/g, "")) return w;
    let bare = w.replace(/\)+$/, "");
    if (bare.endsWith("్")) bare = bare.slice(0, -1);
    else if (bare.endsWith("ం")) bare = `${bare.slice(0, -1)}మ`;
    else if (bare.endsWith("ి")) bare = `${bare.slice(0, -1)}ీ`;
    else if (/[క-హ]$/.test(bare) && !/(పేట|గామ)$/.test(bare)) bare += "ా";
    const all = bare + ")".repeat((w.match(/\)/g) || []).length);
    return Array.from(all, (c) => {
      const n = c.charCodeAt(0);
      if (n === 0x200c) return "";
      return n >= 0x0c00 && n < 0x0c70 ? String.fromCharCode(SHORT[n] || n - 0x300) : c;
    }).join("");
  };
  return te.split(" ").map(word).join(" ");
}

export function placeName(mandal, village, lang) {
  if (village) return village.name;
  if (lang === "te" && mandal.te) return mandal.te;
  return lang === "hi" && mandal.te ? hindiName(mandal.te) : mandal.name;
}

/** The text a farmer can pass on. Same as `letter` in backend/advice.py, without the STOP line. */
export function letter(A, words, mandal, village, advice, lang, url) {
  const name = placeName(mandal, village, lang);
  const lines = [fill(words.head, { place: name, date: formatDay(A, mandal.issue, lang) }), ""];
  for (const x of [advice.main, advice.extra]) {
    if (!x) continue;
    const head = x === advice.main ? `${capital(advice.values.crop)}: ${x.title}` : x.title;
    lines.push(`*${head}*`, x.text, ...x.do.map((d) => `• ${d}`), "");
  }
  lines.push(fill(words.more, { url }));
  return lines.join("\n");
}
