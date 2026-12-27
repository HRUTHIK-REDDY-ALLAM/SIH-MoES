// Runs the website's own code for tests/test_parity.py and tests/test_texts.py: node run.mjs advice|texts < input.json
import { readFileSync } from "node:fs";

const app = new URL("../../frontend/app/", import.meta.url);
// As a data: address, so that Node reads the file as a module whatever the nearest package.json says.
const load = (name) => import(`data:text/javascript;base64,${readFileSync(new URL(name, app)).toString("base64")}`);
const input = JSON.parse(readFileSync(0, "utf8"));
const out = {};

if (process.argv[2] === "advice") {
  const { adviceFor, letter, placeName } = await load("lib/advice.js");
  const read = (path) => JSON.parse(readFileSync(path, "utf8"));
  const A = read(`${input.folder}/advice.json`);
  const mandals = {};
  out.answers = input.cases.map(({ m, v, crop, soil, sown, lang }) => {
    const mandal = (mandals[m] ??= read(`${input.folder}/mandal/${m}.json`));
    const village = v ? mandal.villages.find((x) => x.code === v) : null;
    const a = adviceFor(A, mandal, village, { crop, soil, sown, lang });
    const words = { head: A.letter.head[lang], more: A.letter.more[lang] };
    return [a.main.rule, a.extra && a.extra.rule, a.stage, placeName(mandal, village, lang), letter(A, words, mandal, village, a, lang, "https://x.example/")];
  });
} else {
  for (const lang of ["en", "te", "hi"]) out[lang] = (await load(`text/${lang}.js`)).default;
}
process.stdout.write(JSON.stringify(out));
