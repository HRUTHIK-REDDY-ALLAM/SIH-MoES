// Colour classes of the maps. One hue per layer, light to dark: orange = dry, blue = wet, green = monsoon arrival.
// Ramps checked for even, one-way lightness steps. The compare scale has two hues around a neutral grey.

const ORANGE = ["#fdf1e8", "#fbd3b5", "#f7ac7c", "#ea7a3a", "#b9500f", "#742f07"];
const BLUE = ["#edf4fc", "#c5dcf6", "#8dbcee", "#4590de", "#1c5ca9", "#0d3772"];
const GREEN = ["#ebf7f1", "#bfe6d4", "#82cbae", "#33a37f", "#0f7256", "#054636"];
const DIVERGING = ["#a94411", "#e58a50", "#f8d0b4", "#ececec", "#c0d9f5", "#5b9ce0", "#1a57a3"];

export const NO_DATA = "#d4d4d4";

// `up` gives the class limits; a value on a limit belongs to the higher class.
export const LAYERS = {
  onset: { colors: GREEN, up: [10, 25, 50, 75, 90], unit: "%", wetter: 1 },
  dry: { colors: ORANGE, up: [10, 25, 40, 60, 80], unit: "%", wetter: -1 },
  heavy: { colors: BLUE, up: [2, 5, 10, 20, 35], unit: "%", wetter: 1 },
  rain: { colors: BLUE, up: [2, 10, 25, 50, 100], unit: "mm", wetter: 1 },
  below: { colors: ORANGE, up: [20, 30, 40, 50, 65], unit: "%", wetter: -1 },
  wet: { colors: BLUE, up: [10, 25, 40, 60, 80], unit: "%", wetter: 1 },
};

const COMPARE = { "%": [-25, -15, -5, 5, 15, 25], mm: [-40, -20, -5, 5, 20, 40] };

const classOf = (v, up) => up.filter((x) => v >= x).length;

export function colorOf(layer, value) {
  const s = LAYERS[layer];
  return value === null || value === undefined ? NO_DATA : s.colors[classOf(value, s.up)];
}

/** Difference from the usual value: orange = drier, blue = wetter, grey = about as usual. */
export function colorOfChange(layer, value, usual) {
  if (value === null || value === undefined || usual === null || usual === undefined) return NO_DATA;
  const s = LAYERS[layer];
  const diff = (value - usual) * s.wetter;
  const up = COMPARE[s.unit];
  return DIVERGING[diff > 0 ? up.filter((x) => diff >= x).length : 6 - up.filter((x) => -diff >= x).length];
}

export function legend(layer) {
  const { colors, up, unit } = LAYERS[layer];
  const top = unit === "%" ? 100 : null;
  return colors.map((color, i) => ({
    color,
    label: i === 0 ? `0–${up[0]}` : i === up.length ? (top ? `${up[i - 1]}–${top}` : `${up[i - 1]}+`) : `${up[i - 1]}–${up[i]}`,
  }));
}

export function legendOfChange(layer, words) {
  const u = COMPARE[LAYERS[layer].unit];
  const unit = LAYERS[layer].unit === "%" ? "" : " mm";
  const label = [`> ${u[5]}${unit}`, `${u[4]}–${u[5]}`, `${u[3]}–${u[4]}`, words.same, `${u[3]}–${u[4]}`, `${u[4]}–${u[5]}`, `> ${u[5]}${unit}`];
  return DIVERGING.map((color, i) => ({ color, label: label[i] }));
}

/** Ink that can be read on a map colour. */
export function inkOn(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.19 ? "#150202" : "#ffffff"; // At 0.19 both inks have the same contrast.
}

export const SERIES = { forecast: "#2370cd", usual: "#8a8a8a", dry: "#d9641f", wet: "#2370cd", good: "#0f7256" };
