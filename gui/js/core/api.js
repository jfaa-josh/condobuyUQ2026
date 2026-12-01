// The local API (src/condobuyuq2026/server.py; every endpoint is listed in its docstring). The GUI is served by that
// server, so every request is same-origin.

import { sleep } from "./dom.js";

export const enc = encodeURIComponent;

export async function api(method, path, body) {
  const opts = { method, headers: {} };
  if (body !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
  const res = await fetch("/api" + path, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = data.detail;
    const msg = d == null ? "HTTP " + res.status : typeof d === "string" ? d : d.message
      || (Array.isArray(d) ? d.map((x) => (x.loc || []).join(".") + ": " + x.msg).join("; ") : JSON.stringify(d));
    const e = new Error(msg); e.status = res.status; e.detail = d; throw e;
  }
  return data;
}

// Polls a background job (a run or a stage re-run) until it finishes; onUpdate gets each view of it.
export async function pollJob(jobId, onUpdate) {
  for (;;) {
    let j;
    try { j = await api("GET", "/jobs/" + enc(jobId)); }
    catch (e) { const lost = { job_id: jobId, status: "lost", error: e.message, log: "" }; onUpdate(lost); return lost; }
    onUpdate(j);
    if (j.status === "completed" || j.status === "failed") return j;
    await sleep(1000);
  }
}
