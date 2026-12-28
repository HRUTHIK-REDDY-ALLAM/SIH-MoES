"use client";

import { useEffect, useId, useRef, useState } from "react";
import { changeQuery } from "@/app/lib/data";
import { dayText, say, TEXT, useSite } from "@/app/lib/site";
import { Icon } from "./Icons";

export function Heading({ icon, title, text, children }) {
  return (
    <div className="heading">
      {icon && <Icon name={icon} size={48} width={1.2} />}
      <div>
        <h2>{title}</h2>
        {text && <p>{text}</p>}
      </div>
      {children}
    </div>
  );
}

export function Band({ tone = "", children, ...rest }) {
  return (
    <section className={`band ${tone}`} {...rest}>
      <div className="wrap">{children}</div>
    </section>
  );
}

export function PageTitle({ title, text }) {
  const { lang, chosen } = useSite();
  return (
    <div className="page-title">
      <div className="wrap">
        <h1>{title}</h1>
        {text && <p>{text}</p>}
        {chosen !== lang && (
          <p className="soft" lang={chosen}>
            {TEXT[chosen].englishOnly}
          </p>
        )}
      </div>
    </div>
  );
}

/** What to show while a file loads or when it did not arrive. */
export function Waiting({ error }) {
  const { t, on } = useSite();
  const missing = error?.status === 404 || error?.status === 503;
  const first = missing && !on;                                     // a new server: its first forecast takes a few minutes
  useEffect(() => {
    if (!first) return;
    const timer = setTimeout(() => window.location.reload(), 20000);
    return () => clearTimeout(timer);
  }, [first]);
  if (!error)
    return (
      <p className="soft" role="status">
        {t.loading}
      </p>
    );
  return (
    <div className="notice warn stack" role="alert">
      <p>
        <strong>{first ? t.error.soon : missing ? say(t.past.none, { date: dayText(t, on, true) }) : t.error.title}</strong>
      </p>
      {(first || !missing) && <p>{first ? t.error.soonText : t.error.text}</p>}
      <button type="button" className="button" onClick={() => (missing && on ? changeQuery({ on: null }, true) : window.location.reload())}>
        {missing && on ? t.past.back : t.error.again}
      </button>
    </div>
  );
}

const focus = (el) => el?.focus();

/** Takes the place of a form that was sent. It gets the focus, so it is on the screen and is read aloud. */
export function Sent({ className, children }) {
  return (
    <p className={className} role="status" tabIndex={-1} ref={focus}>
      {children}
    </p>
  );
}

/** Buttons of which exactly one is pressed. options: [[value, label, second line], ...] */
export function Choice({ label, value, options, onChange }) {
  return (
    <div className="choice" role="group" aria-label={label}>
      {options.map(([v, text, more]) => (
        <button key={v} type="button" aria-pressed={v === value} onClick={() => onChange(v)}>
          {text}
          {more && <small>{more}</small>}
        </button>
      ))}
    </div>
  );
}

export function Dialog({ title, open, onClose, children }) {
  const { t } = useSite();
  const ref = useRef(null);
  const id = useId();
  useEffect(() => {
    const d = ref.current;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog ref={ref} aria-labelledby={id} onClose={onClose} onClick={(e) => e.target === ref.current && onClose()}>
      <header>
        <h2 id={id}>{title}</h2>
        <button type="button" className="tool" onClick={onClose} aria-label={t.close}>
          <Icon name="close" />
        </button>
      </header>
      <div className="body">{children}</div>
    </dialog>
  );
}

/** Frame around a table. If the table does not fit, the frame can also be reached and scrolled with the keyboard. */
export function TableBox({ label, tall = false, style, children }) {
  const { t } = useSite();
  const ref = useRef(null);
  const [scrolls, setScrolls] = useState(false);
  useEffect(() => {
    const box = ref.current;
    const watch = new ResizeObserver(() => setScrolls(box.scrollWidth > box.clientWidth + 1 || box.scrollHeight > box.clientHeight + 1));
    watch.observe(box);
    watch.observe(box.firstElementChild);
    return () => watch.disconnect();
  }, []);
  return (
    <div ref={ref} className={tall ? "table-box tall" : "table-box"} style={style} {...(scrolls && { tabIndex: 0, role: "region", "aria-label": label || t.map.table })}>
      {children}
    </div>
  );
}

/** A table behind a small button, so that every chart can also be read as numbers. */
export function AsTable({ columns, rows }) {
  const { t } = useSite();
  return (
    <details className="small">
      <summary>{t.map.table}</summary>
      <TableBox tall style={{ marginTop: 8 }}>
        <table className="table">
          <thead>
            <tr>
              {columns.map((c) => (
                <th key={c} scope="col">
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}>
                {r.map((x, k) => (k === 0 ? <th key={k} scope="row">{x}</th> : <td key={k}>{x ?? "–"}</td>))}
              </tr>
            ))}
          </tbody>
        </table>
      </TableBox>
    </details>
  );
}
