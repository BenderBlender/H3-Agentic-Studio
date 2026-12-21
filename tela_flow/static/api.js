/** API & resumable SSE client for Tela Flow. */

async function requestJson(url, options = {}) {
  const res = await fetch(url, options);
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { detail: text };
  }
  if (!res.ok) {
    const detail = data && data.detail
      ? (typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail))
      : `${res.status} ${res.statusText}`;
    throw new Error(detail);
  }
  return data;
}

function splitSessionId(sessionId) {
  const idx = sessionId.indexOf("/");
  if (idx <= 0) throw new Error(`Invalid sessionId: ${sessionId}`);
  return [sessionId.slice(0, idx), sessionId.slice(idx + 1)];
}

export const api = {
  getNodes: () => requestJson("/api/flow/nodes"),
  getCatalog: () => requestJson("/api/flow/catalog"),
  refreshCatalog: () => requestJson("/api/flow/catalog/refresh", { method: "POST" }),
  getTemplates: () => requestJson("/api/flow/templates"),
  getPacks: () => requestJson("/api/flow/packs"),
  togglePack: (packId, enabled) =>
    requestJson(`/api/flow/packs/${encodeURIComponent(packId)}/toggle`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled }),
    }),
  reloadPacks: () => requestJson("/api/flow/packs/reload", { method: "POST" }),
  getSessions: () => requestJson("/api/flow/sessions"),
  createSession: (payload) =>
    requestJson("/api/flow/sessions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
    }),
  getSession: (sessionId) => {
    const [day, folder] = splitSessionId(sessionId);
    return requestJson(`/api/flow/sessions/${encodeURIComponent(day)}/${encodeURIComponent(folder)}`);
  },
  saveWorkflow: (sessionId, graph) => {
    const [day, folder] = splitSessionId(sessionId);
    return requestJson(`/api/flow/sessions/${encodeURIComponent(day)}/${encodeURIComponent(folder)}/workflow`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ graph }),
    });
  },
  uploadSessionFile: (sessionId, file, role = "ref") => {
    const [day, folder] = splitSessionId(sessionId);
    const fd = new FormData();
    fd.append("file", file);
    return requestJson(
      `/api/flow/sessions/${encodeURIComponent(day)}/${encodeURIComponent(folder)}/upload?role=${encodeURIComponent(role)}`,
      { method: "POST", body: fd }
    );
  },
  cropSessionImage: (sessionId, payload) => {
    const [day, folder] = splitSessionId(sessionId);
    return requestJson(
      `/api/flow/sessions/${encodeURIComponent(day)}/${encodeURIComponent(folder)}/crop`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload || {}),
      }
    );
  },
  getLatents: (sessionId) => {
    const [day, folder] = splitSessionId(sessionId);
    return requestJson(`/api/flow/sessions/${encodeURIComponent(day)}/${encodeURIComponent(folder)}/latents`);
  },
  pinLatent: (sessionId, artifactId, pinned) => {
    const [day, folder] = splitSessionId(sessionId);
    return requestJson(
      `/api/flow/sessions/${encodeURIComponent(day)}/${encodeURIComponent(folder)}/latents/${encodeURIComponent(artifactId)}/pin`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pinned }),
      }
    );
  },
  discardLatent: (sessionId, artifactId) => {
    const [day, folder] = splitSessionId(sessionId);
    return requestJson(
      `/api/flow/sessions/${encodeURIComponent(day)}/${encodeURIComponent(folder)}/latents/${encodeURIComponent(artifactId)}/discard`,
      { method: "POST" }
    );
  },
  finishSession: (sessionId, discardUnpinned) => {
    const [day, folder] = splitSessionId(sessionId);
    return requestJson(
      `/api/flow/sessions/${encodeURIComponent(day)}/${encodeURIComponent(folder)}/finish`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ discard_unpinned_latents: Boolean(discardUnpinned) }),
      }
    );
  },
  planGraph: (payload, { signal } = {}) =>
    requestJson("/api/flow/plan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal,
    }),
  runGraph: (payload) =>
    requestJson("/api/flow/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  getRuns: (sessionId = "", limit = 60) =>
    requestJson(`/api/flow/runs?session_id=${encodeURIComponent(sessionId)}&limit=${limit}`),
  getRun: (runId, opts = {}) => requestJson(`/api/flow/runs/${encodeURIComponent(runId)}`, opts),
  cancelRun: (runId) => requestJson(`/api/flow/runs/${encodeURIComponent(runId)}/cancel`, { method: "POST" }),
  importMp4File: (file) => {
    const fd = new FormData();
    fd.append("file", file);
    return requestJson("/api/flow/import-mp4", { method: "POST", body: fd });
  },
  importGraph: (graph, title = "") =>
    requestJson("/api/flow/import-graph", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ graph, title }),
    }),
  getThermal: () => requestJson("/api/thermal"),
  rebuildIndex: () => requestJson("/api/flow/index/rebuild", { method: "POST" }),
  previewSam3Mask: (payload) =>
    requestJson("/api/flow/sam3/preview-mask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
    }),
};

export function subscribeRunEvents(runId, { onEvent, onDone, onError, afterSeq = 0 }) {
  const es = new EventSource(`/api/flow/runs/${encodeURIComponent(runId)}/events?after_seq=${afterSeq}`);
  es.addEventListener("flow", (ev) => {
    try {
      const parsed = JSON.parse(ev.data);
      onEvent?.(parsed);
    } catch {
      // Ignore malformed chunk
    }
  });
  es.addEventListener("done", (ev) => {
    es.close();
    try {
      onDone?.(JSON.parse(ev.data));
    } catch {
      onDone?.({});
    }
  });
  es.onerror = (err) => {
    onError?.(err);
  };
  return () => es.close();
}
