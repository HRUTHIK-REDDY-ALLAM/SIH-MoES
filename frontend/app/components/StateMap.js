"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { project, shapes } from "@/app/lib/geo";
import { districtName, mandalName, useSite } from "@/app/lib/site";
import { useWidth } from "./charts/useWidth";
import { Icon } from "./Icons";

export function useShapes() {
  const [s, set] = useState(null);
  useEffect(() => {
    let here = true;
    shapes().then((x) => here && set(x), () => {});
    return () => {
      here = false;
    };
  }, []);
  return s;
}

const boxOf = ([x0, y0, x1, y1], pad) => {
  const w = x1 - x0;
  const h = y1 - y0;
  const p = Math.max(w, h) * pad;
  return [x0 - p, y0 - p, w + 2 * p, h + 2 * p];
};

/** A picture of the whole state: one path per colour, no interaction. */
export function MiniMap({ colorOf, label }) {
  const s = useShapes();
  const [x, y, w, h] = s ? boxOf(s.box, 0.01) : [0, 0, 1000, 1040];
  const byColor = useMemo(() => {
    const out = new Map();
    for (const m of s?.mandals || []) {
      const c = colorOf(m.lgd);
      out.set(c, (out.get(c) || "") + m.d);
    }
    return [...out];
  }, [s, colorOf]);
  return (
    <svg viewBox={`${x} ${y} ${w} ${h}`} role="img" aria-label={label} style={{ width: "100%", height: "auto" }}>
      {byColor.map(([c, d]) => (
        <path key={c} d={d} fill={c} stroke={c} strokeWidth="1" />
      ))}
      {s && <path d={s.districts.map((d) => d.d).join("")} fill="none" stroke="#162f6a" strokeWidth="2" strokeOpacity="0.45" />}
    </svg>
  );
}

/** Names that fit without touching each other, most important first. */
function placeLabels(items, size) {
  const taken = [];
  const ruler = document.createElement("canvas").getContext("2d");
  ruler.font = `600 100px ${getComputedStyle(document.body).fontFamily}`;
  return items.filter(({ x, y, text }) => {
    const w = (ruler.measureText(text).width / 100 + 0.4) * size;
    const b = [x - w / 2, y - size, x + w / 2, y + size * 0.35];
    if (taken.some((q) => b[0] < q[2] && b[2] > q[0] && b[1] < q[3] && b[3] > q[1])) return false;
    taken.push(b);
    return true;
  });
}

/**
 * The map of the 588 mandals. Zoom with the buttons, two fingers or Ctrl and the wheel; drag to move.
 * colorOf(lgd) and tip(lgd) give the colour and the text; `focus` opens the map on one mandal,
 * where `dots` [{key, lat, lon, color, tip}] shows its villages.
 */
export default function StateMap({ colorOf, tip, label, selected = null, onSelect, focus = null, dots = null, names = null, district = null }) {
  const { t, lang } = useSite();
  const s = useShapes();
  const [ref, width] = useWidth();
  const svg = useRef(null);
  const [view, setView] = useState(null);
  const [hover, setHover] = useState(null);
  const pointers = useRef(new Map());
  const drag = useRef(null);

  const whole = useMemo(() => {
    if (!s) return [0, 0, 1000, 1040];
    if (district) {
      const d = s.districts.find((x) => x.name === district);
      return boxOf(d.box, 0.04);
    }
    return focus ? boxOf(s.byCode.get(focus).box, 0.35) : boxOf(s.box, 0.01);
  }, [s, focus, district]);
  const [x, y, w, h] = view || whole;
  const px = width ? w / width : 1; // map units per screen pixel
  const moved = Boolean(view);

  const zoom = (k, at) => {
    const [cx, cy] = at || [x + w / 2, y + h / 2];
    const full = s ? boxOf(s.box, 0.01) : whole;
    const nw = Math.min(Math.max(w / k, 60), full[2]);
    if (nw >= full[2] && !focus && !district) {
      setView(null);
      return;
    }
    const f = nw / w;
    setView([cx - (cx - x) * f, cy - (cy - y) * f, nw, h * f]);
  };
  const toMap = (e) => {
    const r = svg.current.getBoundingClientRect();
    return [x + ((e.clientX - r.left) / r.width) * w, y + ((e.clientY - r.top) / r.height) * h];
  };

  useEffect(() => {
    const el = svg.current;
    const wheel = (e) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      zoom(e.deltaY < 0 ? 1.25 : 0.8, toMap(e));
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  });

  const down = (e) => {
    pointers.current.set(e.pointerId, [e.clientX, e.clientY]);
    drag.current = { from: [e.clientX, e.clientY], view: [x, y, w, h], far: false, gap: null };
    if (pointers.current.size === 2) {
      const [a, b] = [...pointers.current.values()];
      drag.current.gap = Math.hypot(a[0] - b[0], a[1] - b[1]);
      drag.current.far = true;
    }
  };
  const move = (e) => {
    const d = drag.current;
    if (d && pointers.current.has(e.pointerId)) {
      pointers.current.set(e.pointerId, [e.clientX, e.clientY]);
      if (pointers.current.size === 2 && d.gap) {
        const [a, b] = [...pointers.current.values()];
        const gap = Math.hypot(a[0] - b[0], a[1] - b[1]);
        if (Math.abs(gap - d.gap) > 12) {
          const r = svg.current.getBoundingClientRect();
          zoom(gap / d.gap, [x + (((a[0] + b[0]) / 2 - r.left) / r.width) * w, y + (((a[1] + b[1]) / 2 - r.top) / r.height) * h]);
          d.gap = gap;
        }
        return;
      }
      const dx = e.clientX - d.from[0];
      const dy = e.clientY - d.from[1];
      if (Math.hypot(dx, dy) > 6) d.far = true;
      if (moved && d.far) {
        setHover(null);
        setView([d.view[0] - dx * px, d.view[1] - dy * px, w, h]);
        return;
      }
    }
    if (e.pointerType === "touch") return;
    const code = e.target.dataset?.lgd || e.target.dataset?.dot;
    const r = ref.current.getBoundingClientRect();
    setHover(code ? { code, dot: Boolean(e.target.dataset.dot), x: e.clientX - r.left, y: e.clientY - r.top } : null);
  };
  const up = (e) => {
    pointers.current.delete(e.pointerId);
    if (drag.current?.far && pointers.current.size === 0) setTimeout(() => (drag.current = null), 0);
    else if (pointers.current.size === 0) drag.current = null;
  };
  const click = (e) => {
    if (drag.current?.far) return;
    if (e.target.dataset?.lgd) onSelect?.(Number(e.target.dataset.lgd));
  };

  const paths = useMemo(
    () => s?.mandals.map((m) => <path key={m.lgd} data-lgd={m.lgd} d={m.d} fill={colorOf(m.lgd)} opacity={district && m.district !== district ? 0.18 : 1} />),
    [s, colorOf, district],
  );
  const labels = useMemo(() => {
    if (!s || !width) return [];
    const size = 11.5 * px;
    const close = w < 420 || district;
    if (!close && width < 460) return [];
    const inView = (m) => m.x > x && m.x < x + w && m.y > y && m.y < y + h;
    const area = (m) => (m.box[2] - m.box[0]) * (m.box[3] - m.box[1]);
    const items = close
      ? s.mandals.filter((m) => inView(m) && (!district || m.district === district)).map((m) => ({ ...m, text: names?.has(m.lgd) ? mandalName(names.get(m.lgd), lang) : m.name }))
      : s.districts.map((d) => ({ ...d, text: districtName(d.name, lang) }));
    return placeLabels(items.sort((a, b) => area(b) - area(a)), size).map((m) => (
      <text key={m.lgd || m.name} x={m.x} y={m.y} fontSize={size} strokeWidth={3 * px}>
        {m.text}
      </text>
    ));
  }, [s, width, px, x, y, w, h, lang, names, district]);
  const chosen = s && selected ? s.byCode.get(selected) : null;
  const dot = hover?.dot ? dots?.find((d) => String(d.key) === hover.code) : null;
  const text = hover && (dot ? dot.tip : !hover.dot && tip?.(Number(hover.code)));

  return (
    <div className="map" ref={ref}>
      <svg
        ref={svg} className={`state ${moved ? "moved" : ""}`} viewBox={`${x} ${y} ${w} ${h}`} role="img" aria-label={label}
        onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onPointerLeave={() => setHover(null)} onClick={click}
      >
        <g className="mandals">{paths}</g>
        <g className="districts">{s?.districts.map((d) => <path key={d.name} d={d.d} />)}</g>
        {chosen && <path className="hot" d={chosen.d} />}
        <g>{labels}</g>
        {dots && (
          <g className="dots">
            {dots.map((d) => {
              const [cx, cy] = project(d.lon, d.lat);
              return <circle key={d.key} data-dot={d.key} cx={cx} cy={cy} r={6 * px} fill={d.color} onClick={d.open} />;
            })}
          </g>
        )}
      </svg>
      <div className="zoom no-print">
        <button type="button" onClick={() => zoom(1.6)} aria-label={t.map.zoomIn} title={t.map.zoomIn}>
          <Icon name="plus" />
        </button>
        <button type="button" onClick={() => zoom(0.62)} aria-label={t.map.zoomOut} title={t.map.zoomOut}>
          <Icon name="minus" />
        </button>
        {moved && (
          <button type="button" onClick={() => setView(null)} aria-label={t.map.reset} title={t.map.reset}>
            <Icon name="whole" />
          </button>
        )}
      </div>
      {text && (
        <div className="tip" style={{ left: hover.x > width / 2 ? undefined : hover.x + 14, right: hover.x > width / 2 ? width - hover.x + 14 : undefined, top: hover.y + 12 }}>
          {text}
        </div>
      )}
    </div>
  );
}
