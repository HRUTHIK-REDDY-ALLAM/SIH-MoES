"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Band, Choice, Dialog, Heading, PageTitle, TableBox, Waiting } from "@/app/components/Basics";
import { Icon } from "@/app/components/Icons";
import { addDays, adviceFor, capital, cropName } from "@/app/lib/advice";
import { get, post, useAll, useData } from "@/app/lib/data";
import { colorOf, inkOn } from "@/app/lib/scales";
import { dayText, timeText, useSite } from "@/app/lib/site";

const CHANNELS = { whatsapp: "WhatsApp", sms: "SMS", push: "Notification" };
const STATES = { sent: "Sent", delivered: "Delivered", read: "Read", failed: "Failed", received: "Received", queued: "Waiting", gone: "Address closed" };
const RESULT = [["sent", "sent"], ["failed", "failed"], ["gone", "no longer reachable"], ["unchanged", "left out, nothing new"], ["waiting_for_review", "waiting for approval"]];
const people = (x) => Object.values(x || {}).reduce((a, b) => a + b, 0);

function SignIn({ onDone }) {
  const [state, setState] = useState("");
  const submit = async (e) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    setState("busy");
    try {
      onDone(await post("/api/officer/login", { username: form.get("username"), password: form.get("password") }));
    } catch (x) {
      setState(x.message);
    }
  };
  return (
    <div className="grid two">
      <form className="card stack" onSubmit={submit}>
        <h2 className="place-name">Sign in</h2>
        <label className="field" style={{ display: "block" }}>
          <span className="label">User name</span>
          <input className="input" name="username" autoComplete="username" required />
        </label>
        <label className="field" style={{ display: "block" }}>
          <span className="label">Password</span>
          <input className="input" name="password" type="password" autoComplete="current-password" required />
        </label>
        {state && state !== "busy" && (
          <p className="error" role="alert">
            {state}
          </p>
        )}
        <button type="submit" className="button solid" disabled={state === "busy"}>
          Sign in
        </button>
      </form>
      <div className="prose">
        <h2>For extension officers</h2>
        <p>After signing in you can check the advice of your district, add a note from your own knowledge, hold what does not fit, and send the rest to the farmers who asked for it.</p>
        <p>Accounts are made by the person who runs this server. Everyone else can read <Link href="/bulletin/">the district bulletins</Link> without an account.</p>
      </div>
    </div>
  );
}

function PasswordDialog({ open, onClose }) {
  const [state, setState] = useState("");
  const submit = async (e) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    try {
      await post("/api/officer/password", { old: form.get("old"), new: form.get("new") });
      setState("done");
    } catch (x) {
      setState(x.message);
    }
  };
  return (
    <Dialog title="Change password" open={open} onClose={onClose}>
      {state === "done" ? (
        <p className="good">The password was changed. Please sign in again.</p>
      ) : (
        <form className="stack" onSubmit={submit}>
          <label className="field" style={{ display: "block" }}>
            <span className="label">Old password</span>
            <input className="input" name="old" type="password" autoComplete="current-password" required />
          </label>
          <label className="field" style={{ display: "block" }}>
            <span className="label">New password, 10 letters or more</span>
            <input className="input" name="new" type="password" autoComplete="new-password" minLength={10} required />
          </label>
          {state && (
            <p className="error" role="alert">
              {state}
            </p>
          )}
          <button type="submit" className="button solid">
            Change password
          </button>
        </form>
      )}
    </Dialog>
  );
}

const Chip = ({ layer, value }) => {
  const c = colorOf(layer, value);
  return (
    <span className="chip" style={{ background: c, color: inkOn(c) }}>
      {value}%
    </span>
  );
};

function NoteDialog({ open, onClose, onSave, count }) {
  const [state, setState] = useState("");
  const submit = async (e) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    try {
      await onSave({ te: form.get("te"), hi: form.get("hi"), en: form.get("en") });
      onClose();
    } catch (x) {
      setState(x.message);
    }
  };
  return (
    <Dialog title={`Approve with a note, ${count} ${count === 1 ? "mandal" : "mandals"}`} open={open} onClose={onClose}>
      <form className="stack" onSubmit={submit}>
        <p className="small">The note is added below the advice. Farmers get it in their own language; leave a language empty to send the advice without a note there.</p>
        {[["te", "Telugu"], ["hi", "Hindi"], ["en", "English"]].map(([l, name]) => (
          <label key={l} className="field" style={{ display: "block" }}>
            <span className="label">{name}</span>
            <textarea name={l} lang={l} maxLength={200} style={{ minHeight: 64 }} />
          </label>
        ))}
        {state && (
          <p className="error" role="alert">
            {state}
          </p>
        )}
        <button type="submit" className="button solid">
          Approve
        </button>
      </form>
    </Dialog>
  );
}

const STAGES = [["not_sown", "not sown yet"], ["initial", "seedlings"], ["development", "growing"], ["mid", "flowering and fruiting"], ["late", "ripening"]];

function dateFor(A, crop, stage, issue) {
  if (stage === "not_sown") return null;
  const days = Object.entries(A.crops[crop].stages);
  const i = days.findIndex(([s]) => s === stage);
  return addDays(issue, -(days.slice(0, i).reduce((n, [, d]) => n + d, 0) + Math.floor(days[i][1] / 2)));
}

function Review({ officer, over, refresh }) {
  const { t } = useSite();
  const search = useData("/data/search.json");
  const A = useData("/data/advice.json");
  const districts = useMemo(() => [...new Set((search.data?.mandals || []).map((r) => r[3]))].sort(), [search.data]);
  const [chosen, setChosen] = useState(officer.district);
  const district = chosen || districts[0];
  const rows = (search.data?.mandals || []).filter((r) => r[3] === district);
  const files = useAll(rows.map((r) => `/data/mandal/${r[0]}.json`));
  const [crop, setCrop] = useState("cotton");
  const [stage, setStage] = useState("not_sown");
  const [marked, setMarked] = useState([]);
  const [asking, setAsking] = useState(null);
  const [error, setError] = useState("");
  if (!search.data || !A.data || !files.data) return <Waiting error={search.error || A.error || files.error} />;
  const list = files.data.map((x) => ({ ...x, advice: adviceFor(A.data, x, null, { crop, sown: dateFor(A.data, crop, stage, x.issue), lang: "en" }).main }));
  const codes = rows.map((r) => r[0]);
  const picked = marked.filter((c) => codes.includes(c));
  const target = picked.length ? picked : codes;
  const save = async (status, note = {}, lgds = target) => {
    await post("/api/officer/review", { lgds, status, note });
    setMarked([]);
    await refresh();
  };
  const act = (fn) => async () => {
    setError("");
    try {
      await fn();
    } catch (x) {
      setError(x.message);
    }
  };
  const ready = Object.entries(over.open).filter(([c]) => (over.review_first ? over.reviews[c]?.status === "approved" : over.reviews[c]?.status !== "held"));
  const reachable = ready.reduce((n, [, x]) => n + x, 0);
  const words = picked.length ? `${picked.length} marked` : `all ${codes.length}`;
  return (
    <div className="stack">
      <div className="row end">
        <label className="field">
          <span className="label">District</span>
          <select value={district} onChange={(e) => setChosen(e.target.value)} disabled={Boolean(officer.district)}>
            {districts.map((d) => (
              <option key={d}>{d}</option>
            ))}
          </select>
        </label>
        <label className="field">
          <span className="label">Show the advice for</span>
          <select value={crop} onChange={(e) => setCrop(e.target.value)}>
            {Object.keys(A.data.crops).map((c) => (
              <option key={c} value={c}>
                {capital(cropName(A.data, c, "en"))}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span className="label">Growth stage</span>
          <select value={stage} onChange={(e) => setStage(e.target.value)}>
            {STAGES.map(([s, name]) => (
              <option key={s} value={s}>
                {capital(name)}
              </option>
            ))}
          </select>
        </label>
      </div>
      <p className="small soft">Each farmer gets the advice for their own crop, soil and sowing date. A decision here counts for the whole mandal and for today&apos;s forecast only.</p>
      <div className="row">
        <button type="button" className="button solid" onClick={act(() => save("approved"))}>
          <Icon name="tick" /> Approve {words}
        </button>
        <button type="button" className="button" onClick={() => setAsking("note")}>
          Approve with a note
        </button>
        <button type="button" className="button" onClick={act(() => save("held"))}>
          <Icon name="pause" size={18} /> Hold {words}
        </button>
        <button type="button" className="button" onClick={act(() => save("none"))}>
          Take back
        </button>
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <TableBox label="Mandals" tall>
        <table className="table">
          <thead>
            <tr>
              <th scope="col">
                <input type="checkbox" aria-label="Mark all" checked={picked.length === codes.length} onChange={(e) => setMarked(e.target.checked ? codes : [])} />
              </th>
              <th scope="col">Mandal</th>
              <th scope="col">Decision</th>
              <th scope="col" className="not-phone">
                Advice for {cropName(A.data, crop, "en")}
              </th>
              <th scope="col" className="not-phone">
                Dry spell, weeks 1 and 2
              </th>
              <th scope="col" className="not-phone">
                Heavy rain
              </th>
              <th scope="col" className="n">
                People
              </th>
            </tr>
          </thead>
          <tbody>
            {list.map((x) => {
              const r = over.reviews[x.lgd];
              return (
                <tr key={x.lgd}>
                  <td>
                    <input type="checkbox" aria-label={`Mark ${x.name}`} checked={picked.includes(x.lgd)} onChange={(e) => setMarked(e.target.checked ? [...picked, x.lgd] : picked.filter((c) => c !== x.lgd))} />
                  </td>
                  <th scope="row">
                    <Link href={`/farmer/?m=${x.lgd}&c=${crop}`} prefetch={false}>
                      {x.name}
                    </Link>
                    <span className="only-phone">
                      {x.advice.title}
                      <br />
                      <span className="soft">
                        Dry spell {x.here.p.dry[0]}% and {x.here.p.dry[1]}%, heavy rain {x.here.p.heavy[0]}%
                      </span>
                    </span>
                  </th>
                  <td>
                    {r ? (
                      <>
                        <span className={r.status === "approved" ? "good" : "error"}>{r.status === "approved" ? "Approved" : "On hold"}</span>
                        <br />
                        <span className="small soft">by {r.officer}</span>
                        {r.note && (
                          <p className="small" style={{ maxWidth: 260 }}>
                            {Object.values(r.note).join(" / ")}
                          </p>
                        )}
                      </>
                    ) : (
                      <span className="soft">Not decided</span>
                    )}
                  </td>
                  <td className="not-phone">{x.advice.title}</td>
                  <td className="not-phone">
                    <Chip layer="dry" value={x.here.p.dry[0]} /> <Chip layer="dry" value={x.here.p.dry[1]} />
                  </td>
                  <td className="not-phone">
                    <Chip layer="heavy" value={x.here.p.heavy[0]} />
                  </td>
                  <td className="n">{people(over.people[x.lgd])}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </TableBox>
      <div className="card">
        <h3>Send</h3>
        <p>
          {reachable} {reachable === 1 ? "person" : "people"} in {ready.length} {over.review_first && "approved "}
          {ready.length === 1 ? "mandal" : "mandals"} {reachable === 1 ? "has" : "have"} no message of this forecast yet. Those whose advice has not changed since their last message are left out.
        </p>
        <div className="row">
          <button type="button" className="button solid" onClick={() => setAsking("send")} disabled={!reachable || over.sending}>
            <Icon name="chat" /> Send now
          </button>
          {over.today.failed > 0 && (
            <button type="button" className="button" disabled={over.sending} onClick={act(async () => { await post("/api/officer/send", { retry_failed: true }); await refresh(); })}>
              Try the {over.today.failed} failed again
            </button>
          )}
          {over.sending && <span role="status">Sending</span>}
        </div>
        {over.result && (
          <p className="small" role="status">
            Last sending: {over.result.error ? `stopped by an error (${over.result.error})` : RESULT.filter(([k]) => over.result[k]).map(([k, text]) => `${over.result[k]} ${text}`).join(", ") || "nobody to write to"}.
          </p>
        )}
      </div>
      <NoteDialog key={asking === "note" ? "open" : "shut"} open={asking === "note"} onClose={() => setAsking(null)} count={target.length} onSave={(note) => save("approved", note)} />
      <Dialog title="Send the advice now?" open={asking === "send"} onClose={() => setAsking(null)}>
        <div className="stack">
          <p>
            The advice of {dayText(t, over.issue, true)} goes to up to {reachable} {reachable === 1 ? "person" : "people"}. It cannot be called back.
          </p>
          <button type="button" className="button solid" onClick={act(async () => { setAsking(null); await post("/api/officer/send", {}); await refresh(); })}>
            Send now
          </button>
        </div>
      </Dialog>
    </div>
  );
}

function Log({ search }) {
  const { t } = useSite();
  const [status, setStatus] = useState("");
  const [list, setList] = useState(null);
  const [error, setError] = useState(null);
  const names = useMemo(() => new Map(search.mandals.map((r) => [r[0], r[1]])), [search]);
  const read = useCallback((before) => get(`/api/officer/messages?${new URLSearchParams({ ...(before && { before }), ...(status && { status }) })}`), [status]);
  useEffect(() => {
    let here = true;
    read().then((x) => here && setList(x), (e) => here && setError(e));
    return () => {
      here = false;
    };
  }, [read]);
  if (!list) return <Waiting error={error} />;
  return (
    <div className="stack">
      <Choice label="State" value={status} onChange={setStatus} options={[["", "All"], ["sent", "Sent"], ["delivered", "Delivered"], ["read", "Read"], ["failed", "Failed"], ["gone", "Address closed"], ["received", "Received"]]} />
      {list.length === 0 ? (
        <p className="soft">No messages yet.</p>
      ) : (
        <TableBox label="Message log">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">When</th>
                <th scope="col">Way</th>
                <th scope="col">To or from</th>
                <th scope="col">Mandal</th>
                <th scope="col">Text</th>
                <th scope="col">State</th>
              </tr>
            </thead>
            <tbody>
              {list.map((m) => (
                <tr key={m.id}>
                  <td>{timeText(t, m.at)}</td>
                  <td>
                    {CHANNELS[m.channel]}
                    {m.parts > 1 && <span className="small soft"> {m.parts} parts</span>}
                  </td>
                  <td>{m.to}</td>
                  <td>{names.get(m.lgd) || "–"}</td>
                  <td>
                    <details>
                      <summary lang={m.lang}>{(m.body || "").slice(0, 48)}</summary>
                      <p lang={m.lang} style={{ whiteSpace: "pre-line" }}>
                        {m.body}
                      </p>
                    </details>
                  </td>
                  <td>
                    <span className={m.status === "failed" ? "error" : ""}>{m.direction === "in" ? "Received" : STATES[m.status] || m.status}</span>
                    {m.error && <p className="small soft">{m.error}</p>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableBox>
      )}
      {list.length > 0 && list.length % 50 === 0 && (
        <button type="button" className="button" onClick={() => read(list.at(-1).id).then((x) => setList([...list, ...x]), setError)}>
          Older messages
        </button>
      )}
    </div>
  );
}

function Reports({ officer }) {
  const { t } = useSite();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let here = true;
    get("/api/officer/reports").then((x) => here && setData(x), (e) => here && setError(e));
    return () => {
      here = false;
    };
  }, []);
  if (!data) return <Waiting error={error} />;
  return (
    <div className="stack">
      <h3>Rain reported by farmers, last 14 days</h3>
      {data.rain.length === 0 ? (
        <p className="soft">No reports.</p>
      ) : (
        <TableBox label="Rain reported by farmers">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Day</th>
                <th scope="col">Place</th>
                <th scope="col">Report</th>
                <th scope="col">Measured in the mandal</th>
                <th scope="col">Came by</th>
              </tr>
            </thead>
            <tbody>
              {data.rain.map((r, i) => (
                <tr key={i}>
                  <td>{dayText(t, r.day, true)}</td>
                  <td>
                    {r.place}
                    {r.place !== r.mandal && `, ${r.mandal}`}
                  </td>
                  <td>{r.rained ? (r.mm === null ? "Rain" : `Rain, ${r.mm} mm`) : "No rain"}</td>
                  <td>{r.measured_mm === null ? "not known yet" : `${r.measured_mm} mm`}</td>
                  <td>{r.source === "web" ? "Website" : CHANNELS[r.source] || r.source}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableBox>
      )}
      {!officer.district && (
        <>
          <h3 style={{ marginTop: 28 }}>Feedback about the website</h3>
          {data.feedback.length === 0 ? (
            <p className="soft">No feedback yet.</p>
          ) : (
            <TableBox label="Feedback about the website">
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">When</th>
                    <th scope="col">About</th>
                    <th scope="col">Rating</th>
                    <th scope="col">Words</th>
                  </tr>
                </thead>
                <tbody>
                  {data.feedback.map((f, i) => (
                    <tr key={i}>
                      <td>{timeText(t, f.at)}</td>
                      <td>{f.topic}</td>
                      <td>{f.rating ? `${f.rating} of 5` : "–"}</td>
                      <td>{f.text}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableBox>
          )}
        </>
      )}
    </div>
  );
}

function Office({ officer, onLeave }) {
  const { t } = useSite();
  const search = useData("/data/search.json");
  const [over, setOver] = useState(null);
  const [error, setError] = useState(null);
  const [tab, setTab] = useState("review");
  const [password, setPassword] = useState(false);
  const refresh = useCallback(
    () =>
      get("/api/officer/overview").then(setOver, (e) => {
        if (e.status === 401) onLeave();
        else setError(e);
      }),
    [onLeave],
  );
  const sending = over?.sending;
  useEffect(() => {
    refresh();
  }, [refresh]);
  useEffect(() => {
    if (!sending) return;
    const timer = setInterval(refresh, 1500);
    return () => clearInterval(timer);
  }, [sending, refresh]);
  if (!over || !search.data) return <Waiting error={error || search.error} />;
  const on = Object.entries(over.channels).filter(([, v]) => v).map(([k]) => CHANNELS[k]);
  const total = Object.values(over.people).reduce((n, x) => n + people(x), 0);
  return (
    <>
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 20 }}>
        <div>
          <h2 className="place-name">{officer.name}</h2>
          <p className="soft">{officer.district || "All districts"}</p>
        </div>
        <div className="row">
          <button type="button" className="button" onClick={() => setPassword(true)}>
            Change password
          </button>
          <button type="button" className="button" onClick={() => post("/api/officer/logout").finally(onLeave)}>
            Sign out
          </button>
        </div>
      </div>
      <dl className="grid four" style={{ marginBottom: 24 }}>
        {[
          ["Forecast", dayText(t, over.issue, true), over.review_first ? "sent only after an officer approves it" : "sent automatically after the daily run"],
          ["People", total, "get advice from Varsha here"],
          ["Sent today", (over.today.sent || 0) + (over.today.delivered || 0) + (over.today.read || 0), over.today.failed ? `${over.today.failed} failed` : "none failed"],
          ["Ways to send", on.length || "None", on.join(", ") || "no provider is set up on this server"],
        ].map(([label, value, more]) => (
          <div key={label}>
            <dt className="small">{label}</dt>
            <dd className="big">{value}</dd>
            <dd className="small soft">{more}</dd>
          </div>
        ))}
      </dl>
      <div className="tabs" role="group" aria-label="Part of the console">
        {[["review", "Today's advice"], ["log", "Messages"], ["reports", "Reports"]].map(([k, name]) => (
          <button key={k} type="button" aria-pressed={k === tab} onClick={() => setTab(k)}>
            {name}
          </button>
        ))}
      </div>
      <div className="sheet">
        {tab === "review" && <Review officer={officer} over={over} refresh={refresh} />}
        {tab === "log" && <Log search={search.data} />}
        {tab === "reports" && <Reports officer={officer} />}
      </div>
      <PasswordDialog
        open={password}
        onClose={() => {
          setPassword(false);
          refresh();
        }}
      />
    </>
  );
}

export default function Console() {
  const server = useData("/api/config");
  const [officer, setOfficer] = useState(undefined); // undefined = not known yet, null = signed out
  const leave = useCallback(() => setOfficer(null), []);
  useEffect(() => {
    let here = true;
    get("/api/officer/me").then((x) => here && setOfficer(x), () => here && setOfficer(null));
    return () => {
      here = false;
    };
  }, []);
  return (
    <>
      <PageTitle title="Extension officers" text="Review the advice of your mandals before it goes to farmers." />
      <Band>
        {server.error ? (
          <div className="stack">
            <Heading icon="people" title="No message service here" />
            <p className="notice">This copy of the website shows the forecast only. Officers sign in on the full server.</p>
          </div>
        ) : officer === undefined ? (
          <Waiting />
        ) : officer ? (
          <Office officer={officer} onLeave={leave} />
        ) : (
          <SignIn onDone={setOfficer} />
        )}
      </Band>
    </>
  );
}
