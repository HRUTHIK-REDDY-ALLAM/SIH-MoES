// The headline of the home page, from the published forecast only.
import { addDays, daysBetween } from "./advice";
import { dayText, num, rangeText, say } from "./site";

const count = (list, test) => list.reduce((n, v) => n + (v !== null && test(v) ? 1 : 0), 0);
export const average = (list) => {
  const ok = list.filter((v) => v !== null);
  return ok.length ? ok.reduce((a, b) => a + b, 0) / ok.length : null;
};

/** Average over all mandals as a whole number. A mandal the monsoon has already reached counts as 100%. */
export const stateMean = (values, layer, week) => Math.round(average(layer === "onset" ? values.onset[week].map((v) => v ?? 100) : values[layer][week]));

/** The usual value next to it. For the arrival: the share of mandals the monsoon had reached by then in past years. */
export const stateUsual = (latest, usual, layer, week) => (layer === "onset" ? latest.state.onset.usual[week] : usual[layer] ? stateMean(usual, layer, week) : null);

/** {title, text, layer}: what matters most in the state now. */
export function headline(t, latest, map) {
  const { values } = map;
  const n = latest.counts.mandals;
  const until = dayText(t, latest.weeks[1].end);
  if (latest.season === "monsoon") {
    const waiting = latest.onset.waiting + latest.onset.before_season;
    if (values.onset && waiting >= 0.15 * n) {
      const v = { a: num(n - waiting), n, b: count(values.onset[1], (p) => p >= 50), date: until };
      return { title: say(t.hero.onset.title, v), text: say(t.hero.onset.text, v), layer: "onset" };
    }
    const a = values.dry[0].filter((p, j) => Math.max(p ?? 0, values.dry[1][j] ?? 0) >= 50).length;
    const key = a >= 0.2 * n ? "dry" : "calm";
    return { title: say(t.hero[key].title, { a, n, date: until }), text: say(t.hero[key].text, { a, n }), layer: "dry" };
  }
  const onset = dayText(t, latest.usual_onset);
  const wet = [0, 1, 2, 3].find((w) => average(values.wet[w]) >= 40);
  const most = wet === undefined ? 0 : Math.max(...values.rain[wet]);
  if (most > 2) {
    const range = rangeText(t, latest.weeks[wet].start, latest.weeks[wet].end);
    return { title: say(t.hero.offRain.title, { mm: most, range }), text: say(t.hero.offRain.text, { onset }), layer: "wet" };
  }
  return { title: say(t.hero.off.title, { date: dayText(t, latest.weeks[3].end) }), text: say(t.hero.off.text, { onset }), layer: null };
}

/** Rain per day of the season for the chart; state -1 = break in the monsoon, 1 = active spell. */
export const seasonDays = (s) => s.days.map(([rain, normal, state], i) => ({ date: addDays(`${s.year}-06-01`, i), rain, normal, state }));

/** The first observed break of at least `days` days that began within four weeks after `issue`. */
export function breakAfter(season, issue, days = 7) {
  return season.break.find((x) => x.days >= days && daysBetween(issue, x.start) >= 1 && daysBetween(issue, x.start) <= 28) || null;
}
