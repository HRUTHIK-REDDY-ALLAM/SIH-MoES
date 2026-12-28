"use client";

import { useEffect, useRef, useState } from "react";
import { letter } from "@/app/lib/advice";
import { BASE } from "@/app/lib/data";
import { dayText, say, useSite } from "@/app/lib/site";
import { Icon } from "./Icons";

export const LEVELS = {
  go: { tone: "var(--go)", icon: "tick" },
  wait: { tone: "var(--wait)", icon: "clock" },
  act: { tone: "var(--act)", icon: "alert" },
  info: { tone: "var(--info)", icon: "info" },
};

/** A voice of the device for this language, or null. Some browsers list their voices only after a moment. */
function findVoice(lang) {
  const s = window.speechSynthesis;
  if (!s) return Promise.resolve(null);
  const pick = () => {
    const mine = s.getVoices().filter((v) => v.lang.toLowerCase().startsWith(lang));
    return mine.find((v) => /[-_]in$/i.test(v.lang)) || mine[0] || null;
  };
  if (s.getVoices().length) return Promise.resolve(pick());
  return new Promise((done) => {
    const late = setTimeout(() => done(pick()), 1500);
    s.addEventListener(
      "voiceschanged",
      () => {
        clearTimeout(late);
        done(pick());
      },
      { once: true },
    );
  });
}

function Listen({ lines }) {
  const { t, lang } = useSite();
  const [state, setState] = useState("");
  const turn = useRef(0);
  useEffect(
    () => () => {
      turn.current++;
      window.speechSynthesis?.cancel();
    },
    [],
  );
  const click = async () => {
    const mine = ++turn.current;
    window.speechSynthesis?.cancel();
    if (state === "speaking") {
      setState("");
      return;
    }
    const voice = await findVoice(lang);
    if (mine !== turn.current) return;
    if (!voice) {
      setState("none");
      return;
    }
    setState("speaking");
    // One piece per sentence: some phones cut off a long text.
    lines.forEach((text, i) => {
      const u = new SpeechSynthesisUtterance(text);
      u.voice = voice;
      u.lang = voice.lang;
      u.rate = 0.92;
      if (i === lines.length - 1) u.onend = () => mine === turn.current && setState("");
      u.onerror = () => mine === turn.current && setState("");
      window.speechSynthesis.speak(u);
    });
  };
  return (
    <>
      <button type="button" className="button" onClick={click}>
        <Icon name={state === "speaking" ? "stop" : "speaker"} /> {state === "speaking" ? t.farmer.stop : t.farmer.listen}
      </button>
      {state === "none" && (
        <span className="small" role="status">
          {say(t.farmer.noVoice, { language: t.name })}
        </span>
      )}
    </>
  );
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    // Pages opened over plain http (a phone on the same network) have no clipboard object.
    const box = document.createElement("textarea");
    box.value = text;
    box.style.position = "fixed";
    box.style.opacity = "0";
    document.body.append(box);
    box.select();
    document.execCommand("copy");
    box.remove();
  }
}

export function ShareButtons({ text }) {
  const { t } = useSite();
  const [copied, setCopied] = useState(false);
  const share = async () => {
    if (!navigator.share) {
      window.open(`https://wa.me/?text=${encodeURIComponent(text)}`, "_blank", "noopener");
      return;
    }
    try {
      await navigator.share({ text });
    } catch {
      // closed without sharing
    }
  };
  const copy = async () => {
    await copyText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2500);
  };
  return (
    <>
      <button type="button" className="button" onClick={share}>
        <Icon name="share" /> {t.farmer.share}
      </button>
      <button type="button" className="button" onClick={copy}>
        <Icon name={copied ? "tick" : "copy"} /> <span role="status">{copied ? t.farmer.copied : t.farmer.copy}</span>
      </button>
    </>
  );
}

function Piece({ x, main }) {
  const Title = main ? "h2" : "h3";
  return (
    <>
      <Title>{x.title}</Title>
      <p>{x.text}</p>
      <ul className="do">
        {x.do.map((d) => (
          <li key={d}>
            <Icon name="tick" size={22} width={2.4} />
            {d}
          </li>
        ))}
      </ul>
    </>
  );
}

function Record({ A, rule, check }) {
  const { t } = useSite();
  const r = A.record.rules[rule];
  if (!check || !r) return null;
  const pct = (x) => Math.round(100 * x);
  const values = { n: r.given.toLocaleString("en-IN"), a: A.record.seasons[0], b: A.record.seasons.at(-1), right: pct(r.right), usual: pct(r.usual) };
  return <p className="small soft">{say(t.farmer.record[check], values)}</p>;
}

function Sources({ A, ids }) {
  const { t } = useSite();
  return (
    <p className="small soft">
      {t.farmer.source}:{" "}
      {ids.map((s, i) => (
        <span key={s}>
          {i > 0 && ", "}
          <a href={A.sources[s].url} target="_blank" rel="noreferrer">
            {A.sources[s].name}
          </a>
        </span>
      ))}
    </p>
  );
}

export function AdviceCard({ field, advice }) {
  const { t, lang, on } = useSite();
  const { A, mandal, village, m, v, crop, soil, mapped, sown } = field;
  const { main, extra } = advice;
  const level = LEVELS[main.level];
  const q = new URLSearchParams({ m, ...(v && { v }), c: crop, ...(soil !== mapped && { g: soil }), ...(sown && { s: sown }), l: lang, ...(on && { on }) });
  const text = letter(A, { head: A.letter.head[lang], more: A.letter.more[lang] }, mandal, village, advice, lang, `${window.location.origin}${BASE}/farmer/?${q}`);
  const ids = [...new Set([...main.source, ...(extra?.source || [])])];
  return (
    <article className="advice" style={{ "--tone": level.tone }} aria-live="polite">
      <header>
        <Icon name={level.icon} size={30} width={2.2} />
        <span>
          <b>{t.farmer.levels[main.level]}</b>
          <small>{say(t.farmer.advice, { date: dayText(t, mandal.issue, true) })}</small>
        </span>
      </header>
      <div className="body">
        <Piece x={main} main />
        <Record A={A} rule={main.rule} check={main.check} />
        {extra && (
          <div className="also stack">
            <p className="soft">{t.farmer.also}</p>
            <Piece x={extra} />
            <Record A={A} rule={extra.rule} check={extra.check} />
          </div>
        )}
        <Sources A={A} ids={ids} />
        <div className="row no-print">
          <Listen key={`${lang}-${main.title}-${m}-${crop}`} lines={[main, extra].filter(Boolean).flatMap((x) => [`${x.title}.`, x.text, ...x.do])} />
          <ShareButtons text={text} />
        </div>
      </div>
    </article>
  );
}
