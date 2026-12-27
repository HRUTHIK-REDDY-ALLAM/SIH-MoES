"use client";

import { useEffect } from "react";
import { BASE } from "@/app/lib/data";

/** Registers the small worker that keeps the last forecast readable without a connection and shows notifications. */
export default function Offline() {
  useEffect(() => {
    if (process.env.NODE_ENV === "production" && "serviceWorker" in navigator) navigator.serviceWorker.register(`${BASE}/sw.js`).catch(() => {});
  }, []);
  return null;
}
