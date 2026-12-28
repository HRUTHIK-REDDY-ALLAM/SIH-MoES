"use client";

import { useEffect, useState, useSyncExternalStore } from "react";

export const BASE = process.env.NEXT_PUBLIC_BASE_PATH || "";

const cache = new Map();
let saved = false;

/** Notes whether the newest answer came from the copy on this device (see public/sw.js). */
function note(response) {
  const now = response.headers.has("X-Saved-Copy");
  if (now !== saved) {
    saved = now;
    notify();
  }
  return response;
}

/** Fetch a JSON file once; later callers share the answer. A failed fetch may be tried again. */
export function load(path) {
  if (!cache.has(path)) {
    const p = fetch(BASE + path).then((r) => {
      note(r);
      if (!r.ok) throw Object.assign(new Error(`${path}: ${r.status}`), { status: r.status });
      return r.json();
    });
    p.catch(() => cache.delete(path));
    cache.set(path, p);
  }
  return cache.get(path);
}

/** {data, error, stale}. While a new path loads, the old data stays on screen (stale = true). */
export function useData(path) {
  const [state, set] = useState({ path: null, data: null, error: null });
  useEffect(() => {
    if (!path) return;
    let here = true;
    load(path).then(
      (data) => here && set({ path, data, error: null }),
      (error) => here && set({ path, data: null, error }),
    );
    return () => {
      here = false;
    };
  }, [path]);
  if (!path) return { data: null, error: null, stale: false };
  return { data: state.data, error: state.path === path ? state.error : null, stale: state.path !== path };
}

/** Several files at once, for example every mandal of a district. */
export function useAll(paths) {
  const key = paths.join("|");
  const [state, set] = useState({ key: "", data: null, error: null });
  useEffect(() => {
    if (!key) return;
    let here = true;
    Promise.all(key.split("|").map(load)).then(
      (data) => here && set({ key, data, error: null }),
      (error) => here && set({ key, data: null, error }),
    );
    return () => {
      here = false;
    };
  }, [key]);
  return state.key === key && key ? state : { data: null, error: null };
}

export async function post(path, body) {
  const r = await fetch(BASE + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}) });
  const out = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(out.detail || `${r.status}`), { status: r.status });
  return out;
}

export async function get(path) {
  const r = await fetch(BASE + path);
  const out = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(out.detail || `${r.status}`), { status: r.status });
  return out;
}

// --- The address bar holds the state worth sharing (place, crop, date) -------------------------------

const listeners = new Set();
const notify = () => listeners.forEach((f) => f());
export const refreshQuery = notify;

function subscribe(f) {
  listeners.add(f);
  window.addEventListener("popstate", f);
  return () => {
    listeners.delete(f);
    window.removeEventListener("popstate", f);
  };
}

/** [URLSearchParams, change({key: value or null}, push)]. Empty while the page is being prerendered. */
export function useQuery() {
  const search = useSyncExternalStore(subscribe, () => window.location.search, () => "");
  return [new URLSearchParams(search), changeQuery];
}

export function changeQuery(changes, push = false) {
  const q = new URLSearchParams(window.location.search);
  for (const [k, v] of Object.entries(changes)) {
    if (v === null || v === undefined || v === "") q.delete(k);
    else q.set(k, v);
  }
  const s = q.toString();
  window.history[push ? "pushState" : "replaceState"](null, "", window.location.pathname + (s ? `?${s}` : ""));
  notify();
}

/** true while the page is showing files kept on this device because there is no connection. */
export const useSavedCopy = () => useSyncExternalStore(subscribe, () => saved, () => false);

/** false while prerendering and during the first paint, true afterwards. */
export function useMounted() {
  return useSyncExternalStore(() => () => {}, () => true, () => false);
}

// --- Things remembered on this device ----------------------------------------------------------------

const stores = new Map();

export function remember(key, value) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // private mode: works for this visit only
  }
  stores.set(key, value);
  notify();
}

function recall(key) {
  if (!stores.has(key)) {
    let v = null;
    try {
      v = JSON.parse(localStorage.getItem(key));
    } catch {
      v = null;
    }
    stores.set(key, v);
  }
  return stores.get(key);
}

export function useRemembered(key) {
  return useSyncExternalStore(subscribe, () => recall(key), () => null);
}
