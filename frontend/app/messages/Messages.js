"use client";

import { useEffect, useRef, useState } from "react";
import { Band, Choice, Heading, PageTitle, Waiting } from "@/app/components/Basics";
import { FieldSettings, PlacePicker, useField } from "@/app/components/Field";
import { Icon } from "@/app/components/Icons";
import { cropName } from "@/app/lib/advice";
import { BASE, post, remember, useData, useRemembered } from "@/app/lib/data";
import { say, useSite } from "@/app/lib/site";

const PUSH = "varsha.push";

async function browserAddress(key) {
  if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) throw new Error("pushNo");
  if ((await Notification.requestPermission()) !== "granted") throw new Error("pushDenied");
  await navigator.serviceWorker.register(`${BASE}/sw.js`);
  const worker = await navigator.serviceWorker.ready;
  const old = await worker.pushManager.getSubscription();
  if (old) return old;
  return worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
}

/** Notifications of this browser, without WhatsApp or SMS. */
function PushButton({ field, serverKey }) {
  const { t, lang } = useSite();
  const on = useRemembered(PUSH);
  const [state, setState] = useState("");
  const { m, v, crop, soil, sown, place, A } = field;
  const start = async () => {
    setState("busy");
    try {
      const { endpoint, keys } = (await browserAddress(serverKey)).toJSON();
      await post("/api/push", { endpoint, keys, m, v, crop, soil, sown, lang });
      remember(PUSH, { place, crop });
      setState("");
    } catch (e) {
      setState(["pushNo", "pushDenied"].includes(e.message) ? e.message : "pushFail");
    }
  };
  const stop = async () => {
    const worker = await navigator.serviceWorker?.getRegistration(`${BASE}/`);
    const old = await worker?.pushManager.getSubscription();
    if (old) {
      await post("/api/push/off", { endpoint: old.endpoint }).catch(() => {});
      await old.unsubscribe();
    }
    remember(PUSH, null);
  };
  return (
    <div className="stack">
      <button type="button" className="button" onClick={start} disabled={state === "busy"}>
        <Icon name="bell" /> {t.join.push}
      </button>
      {on && (
        <p className="row">
          <span className="good">{say(t.join.pushOn, { place: on.place, crop: cropName(A, on.crop, lang) })}</span>
          <button type="button" className="button" onClick={stop}>
            {t.join.pushOff}
          </button>
        </p>
      )}
      {state && state !== "busy" && (
        <p className="error" role="alert">
          {t.join[state]}
        </p>
      )}
    </div>
  );
}

function JoinButtons({ field }) {
  const { t, lang } = useSite();
  const server = useData("/api/config");
  const { m, v, crop, soil, sown } = field;
  const q = new URLSearchParams({ m, ...(v && { v }), crop, soil, ...(sown && { sown }), lang });
  const links = useData(server.data ? `/api/join?${q}` : null);
  if (server.error)
    return (
      <p className="notice" role="status">
        {t.join.noServer}
      </p>
    );
  if (!server.data || !links.data) return <Waiting error={links.error} />;
  const { whatsapp, sms, text } = links.data;
  return (
    <div className="join">
      {whatsapp && (
        <a className="button solid" href={whatsapp} target="_blank" rel="noreferrer">
          <Icon name="chat" /> {t.join.whatsapp}
        </a>
      )}
      {sms && (
        <a className="button solid" href={sms}>
          <Icon name="phone" /> {t.join.sms}
        </a>
      )}
      {(whatsapp || sms) && (
        <>
          <p>{t.join.how}</p>
          <p className="bubble">{text}</p>
        </>
      )}
      {!whatsapp && !sms && <p className="notice">{t.join.notYet}</p>}
      {server.data.channels.push && <PushButton field={field} serverKey={server.data.channels.push} />}
    </div>
  );
}

/** WhatsApp marks bold text with stars. */
const bold = (text) => text.split(/\*([^*\n]+)\*/).map((x, i) => (i % 2 ? <b key={i}>{x}</b> : x));

function Chat() {
  const { t, on } = useSite();
  const [channel, setChannel] = useState("whatsapp");
  const [log, setLog] = useState([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const list = useRef(null);
  const mine = log.filter((x) => x.me).map((x) => x.text);
  useEffect(() => {
    list.current.scrollTop = list.current.scrollHeight;
    if (log.length) list.current.parentElement.scrollIntoView({ block: "nearest" });
  }, [log]);
  const clear = () => setLog([]);
  const send = async (words) => {
    const said = words.trim();
    if (!said || busy) return;
    setBusy(true);
    setText("");
    setLog((l) => [...l, { me: true, text: said }]);
    try {
      const { reply, sms_parts: parts } = await post("/api/try", { texts: [...mine, said].slice(-15), channel, on });
      setLog((l) => [...l, { text: reply, parts }]);
    } catch {
      setLog((l) => [...l, { text: t.error.text, failed: true }]);
    }
    setBusy(false);
  };
  return (
    <div className="grid two">
      <div className="stack">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <Choice
            label={t.join.try}
            value={channel}
            onChange={(c) => {
              setChannel(c);
              clear();
            }}
            options={[["whatsapp", "WhatsApp"], ["sms", "SMS"]]}
          />
          <button type="button" className="button" onClick={clear} disabled={!log.length}>
            {t.join.clear}
          </button>
        </div>
        <div className="chat">
          {!log.length && <p className="soft">{t.join.start}</p>}
          <ol ref={list} aria-live="polite" tabIndex={0} aria-label={t.join.try}>
            {log.map((x, i) => (
              <li key={i} className={x.me ? "me" : ""}>
                {bold(x.text)}
                {x.parts && <small className="soft"> ({say(t.join.parts, { n: x.parts })})</small>}
              </li>
            ))}
            {busy && <li aria-hidden="true">…</li>}
          </ol>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              send(text);
            }}
          >
            <input className="input" value={text} onChange={(e) => setText(e.target.value)} maxLength={300} placeholder={t.join.write} aria-label={t.join.write} autoComplete="off" />
            <button type="submit" className="button solid" disabled={busy}>
              {t.join.sendIt}
            </button>
          </form>
        </div>
      </div>
      <div className="stack">
        <h3>{t.join.words}</h3>
        <ul className="list words">
          {t.join.wordList.map(([w, what]) => (
            <li key={w}>
              <button type="button" onClick={() => send(w)}>
                <span>
                  {w}
                  <small>{what}</small>
                </span>
                <Icon name="right" />
              </button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

export default function Messages() {
  const { t, on } = useSite();
  const field = useField();
  const server = useData("/api/config");
  return (
    <>
      <PageTitle title={t.join.title} text={t.join.intro} />
      {!on && (
        <Band>
          <div className="grid two">
            <div className="stack" style={{ "--gap": "20px" }}>
              <Heading icon="here" title={t.join.choose} />
              {field.m && !field.ready ? <Waiting error={field.error} /> : <PlacePicker field={field} start />}
              {field.ready && <FieldSettings key={`${field.m}-${field.v}`} field={field} />}
            </div>
            <div className="stack">
              <Heading icon="phone" title={t.join.title} />
              {field.ready ? <JoinButtons field={field} /> : <p>{t.join.how}</p>}
              <p className="small soft">{t.join.privacy}</p>
            </div>
          </div>
        </Band>
      )}
      {server.data && (
        <Band tone="grey" id="try">
          <Heading icon="chat" title={t.join.try} text={t.join.tryText} />
          <Chat />
        </Band>
      )}
    </>
  );
}
