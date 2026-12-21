/** Main Tela Flow UI controller. */

import { api, subscribeRunEvents } from "/flow/api.js";
import { FlowCanvas } from "/flow/canvas.js";
import {
  renderLatentsModal,
  renderPacksModal,
  renderParamsInspector,
  renderProvenanceInspector,
  updateParamsDiagnosticsDOM,
} from "/flow/inspector.js";
import { openMediaLightbox } from "/flow/lightbox.js";
import { renderCompatiblePicker, renderWorkflowLibraryModal } from "/flow/menus.js";
import { syncWidgetContainerValue } from "/flow/nodes.js";
import { renderRunsList, renderSessionsTree } from "/flow/sessions.js";

const state = {
  nodes: [],
  portColors: {},
  catalog: { models: [] },
  templates: [],
  days: [],
  runs: [],
  sessionId: "",
  session: null,
  graph: null,
  run: null,
  runLogs: [],
  progressByNode: {},
  lastPlan: null,
  rightTab: "params",
  advancedOpen: {},
  unsubscribeSse: null,
  paletteWorldPos: null,
  paletteLinkOrigin: null,
  viewingHistoryRunId: "",
  sam3MaskPreviews: {},
};

let autosaveTimer = null;
let pendingAutosave = null;
let saveQueuePromise = Promise.resolve();
let planTimer = null;
let planAbortController = null;
let graphEditVersion = 0;
let sseToken = 0;
let sseFetchCtrl = null;
let loadToken = 0;

function enqueueSaveWorkflow(sessionId, graph) {
  if (!sessionId || !graph) return Promise.resolve({ ok: false, error: new Error("Нет активной сессии") });
  const snapshot = JSON.parse(JSON.stringify(graph));
  const next = saveQueuePromise.then(async () => {
    try {
      const data = await api.saveWorkflow(sessionId, snapshot);
      return { ok: true, data };
    } catch (err) {
      toast(`Ошибка автосохранения: ${err.message}`, true);
      return { ok: false, error: err };
    }
  });
  saveQueuePromise = next.then(() => undefined, () => undefined);
  return next;
}

async function flushPendingAutosave() {
  if (autosaveTimer) {
    clearTimeout(autosaveTimer);
    autosaveTimer = null;
  }
  const pending = pendingAutosave;
  pendingAutosave = null;
  if (pending && pending.sessionId && pending.graph) {
    return enqueueSaveWorkflow(pending.sessionId, pending.graph);
  }
  return saveQueuePromise;
}

function scheduleAutosave(immediate = false) {
  if (!state.sessionId || !state.graph) return Promise.resolve({ ok: false });
  if (autosaveTimer) {
    clearTimeout(autosaveTimer);
    autosaveTimer = null;
  }
  if (state.viewingHistoryRunId && !immediate) {
    return Promise.resolve({ ok: true, skipped: true });
  }
  const sid = state.sessionId;
  const snapshot = JSON.parse(JSON.stringify(state.graph));
  if (immediate) {
    state.viewingHistoryRunId = "";
    pendingAutosave = null;
    return enqueueSaveWorkflow(sid, snapshot);
  }
  pendingAutosave = { sessionId: sid, graph: snapshot };
  autosaveTimer = setTimeout(() => {
    autosaveTimer = null;
    const p = pendingAutosave;
    pendingAutosave = null;
    if (p && p.sessionId === sid && (!state.viewingHistoryRunId || state.sessionId !== sid)) {
      enqueueSaveWorkflow(p.sessionId, p.graph);
    }
  }, 260);
  return saveQueuePromise;
}

function schedulePlanRefresh(immediate = false) {
  if (!state.graph) return;
  if (planTimer) {
    clearTimeout(planTimer);
    planTimer = null;
  }
  if (planAbortController) {
    planAbortController.abort();
    planAbortController = null;
  }
  const runPlan = async () => {
    const ctrl = new AbortController();
    planAbortController = ctrl;
    const { signal } = ctrl;
    const graphSnap = state.graph;
    const sid = state.sessionId;
    const myVer = graphEditVersion;
    try {
      const res = await api.planGraph(
        { session_id: sid, graph: graphSnap, scope: "all", fast_preview: true },
        { signal }
      );
      if (signal.aborted || myVer !== graphEditVersion || state.sessionId !== sid) return;
      state.lastPlan = res.plan;
      canvas.setPlan(res.plan);
      if (canvas.selectedNodeId) {
        updateParamsDiagnosticsDOM(els.inspectorParams, canvas.planByNode[canvas.selectedNodeId]);
      }
    } catch (err) {
      if (err?.name !== "AbortError") {
        // Ignore transient compile preview errors during edits
      }
    }
  };
  if (immediate) {
    runPlan();
  } else {
    planTimer = setTimeout(() => {
      planTimer = null;
      runPlan();
    }, 220);
  }
}

const els = {
  sessionPill: document.getElementById("sessionPill"),
  btnAddNode: document.getElementById("btnAddNode"),
  btnTemplates: document.getElementById("btnTemplates"),
  btnWorkflowLibrary: document.getElementById("btnWorkflowLibrary"),
  btnSaveWorkflow: document.getElementById("btnSaveWorkflow"),
  btnRunAll: document.getElementById("btnRunAll"),
  btnRunSelected: document.getElementById("btnRunSelected"),
  btnCancelRun: document.getElementById("btnCancelRun"),
  btnZoomOut: document.getElementById("btnZoomOut"),
  btnZoomIn: document.getElementById("btnZoomIn"),
  btnFitView: document.getElementById("btnFitView"),
  zoomLabel: document.getElementById("zoomLabel"),
  thermalPill: document.getElementById("thermalPill"),
  gpuTempText: document.getElementById("gpuTempText"),
  btnLatents: document.getElementById("btnLatents"),
  btnPacks: document.getElementById("btnPacks"),
  importMp4Input: document.getElementById("importMp4Input"),
  btnNewSession: document.getElementById("btnNewSession"),
  btnRefreshRuns: document.getElementById("btnRefreshRuns"),
  sessionsTree: document.getElementById("sessionsTree"),
  runsList: document.getElementById("runsList"),
  canvasWrap: document.getElementById("canvasWrap"),
  dropOverlay: document.getElementById("dropOverlay"),
  canvasStage: document.getElementById("canvasStage"),
  wiresSvg: document.getElementById("wiresSvg"),
  nodesLayer: document.getElementById("nodesLayer"),
  toastArea: document.getElementById("toastArea"),
  latentBanner: document.getElementById("latentBanner"),
  latentBannerText: document.getElementById("latentBannerText"),
  btnBannerKeep: document.getElementById("btnBannerKeep"),
  btnBannerDiscard: document.getElementById("btnBannerDiscard"),
  inspectorParams: document.getElementById("inspectorParams"),
  inspectorProvenance: document.getElementById("inspectorProvenance"),
  nodePalette: document.getElementById("nodePalette"),
  paletteSearch: document.getElementById("paletteSearch"),
  closePaletteBtn: document.getElementById("closePaletteBtn"),
  paletteList: document.getElementById("paletteList"),
  templatesModal: document.getElementById("templatesModal"),
  templatesBody: document.getElementById("templatesBody"),
  packsModal: document.getElementById("packsModal"),
  packsBody: document.getElementById("packsBody"),
  btnReloadPacks: document.getElementById("btnReloadPacks"),
  latentsModal: document.getElementById("latentsModal"),
  latentsBody: document.getElementById("latentsBody"),
};

function toast(msg, isErr = false) {
  const div = document.createElement("div");
  div.className = `tf-toast${isErr ? " err" : ""}`;
  div.textContent = msg;
  els.toastArea.appendChild(div);
  setTimeout(() => div.remove(), isErr ? 5500 : 3200);
}

function collectConnectedPromptTags(promptNodeId) {
  const tags = [];
  const seen = new Set();
  const nodes = state.graph?.nodes || {};
  const consumers = new Set();
  for (const [nid, node] of Object.entries(nodes)) {
    const pRef = node?.inputs?.prompt;
    if (typeof pRef === "string" && pRef.startsWith(`${promptNodeId}.`)) {
      consumers.add(nid);
    }
  }
  const sourceIds = [];
  for (const cid of consumers) {
    for (const val of Object.values(nodes[cid]?.inputs || {})) {
      const refs = Array.isArray(val) ? val : (val ? [val] : []);
      for (const r of refs) {
        const dot = r.indexOf(".");
        if (dot > 0) sourceIds.push(r.slice(0, dot));
      }
    }
  }
  const pool = sourceIds.length ? sourceIds : Object.keys(nodes);
  for (const sid of pool) {
    const n = nodes[sid];
    if (!n) continue;
    if (n.type === "input.references") {
      const count = Array.isArray(n.params?.files) ? n.params.files.length : 0;
      for (let i = 1; i <= count; i++) {
        const t = `<Picture ${i}>`;
        if (!seen.has(t)) { seen.add(t); tags.push(t); }
      }
    } else if (n.type === "input.videos") {
      const count = Array.isArray(n.params?.files) ? n.params.files.length : 0;
      for (let i = 1; i <= count; i++) {
        const t = `<Video ${i}>`;
        if (!seen.has(t)) { seen.add(t); tags.push(t); }
      }
    } else if (n.type === "input.audio" && String(n.params?.file || "").trim()) {
      const t = "<Audio 1>";
      if (!seen.has(t)) { seen.add(t); tags.push(t); }
    }
  }
  return tags;
}

function findTargetPromptNodeId(sourceNodeId) {
  const nodes = state.graph?.nodes || {};
  if (nodes[sourceNodeId]?.type === "input.prompt") return sourceNodeId;
  for (const node of Object.values(nodes)) {
    const ins = node?.inputs || {};
    const fedBySource = Object.values(ins).some((raw) => {
      const arr = Array.isArray(raw) ? raw : (raw ? [raw] : []);
      return arr.some((ref) => typeof ref === "string" && ref.startsWith(`${sourceNodeId}.`));
    });
    if (fedBySource && typeof ins.prompt === "string") {
      const pId = ins.prompt.split(".")[0];
      if (nodes[pId]?.type === "input.prompt") return pId;
    }
  }
  for (const [nid, n] of Object.entries(nodes)) {
    if (n.type === "input.prompt") return nid;
  }
  return null;
}

function handleInsertPromptTag(sourceNodeId, tag) {
  try {
    navigator.clipboard?.writeText?.(tag).catch(() => {});
  } catch {
    // Ignore clipboard unavailability
  }
  const targetPromptId = findTargetPromptNodeId(sourceNodeId);
  if (!targetPromptId || !state.graph?.nodes?.[targetPromptId]) {
    toast(`Тег ${tag} скопирован`);
    return;
  }
  canvas.pushUndoSnapshot();
  state.viewingHistoryRunId = "";
  graphEditVersion += 1;
  const pNode = state.graph.nodes[targetPromptId];
  pNode.params = pNode.params || {};
  const cur = String(pNode.params.text || "");
  const next = cur ? (/\s$/.test(cur) ? `${cur}${tag}` : `${cur} ${tag}`) : tag;
  pNode.params.text = next;
  syncWidgetContainerValue(els.nodesLayer, targetPromptId, "text", next);
  if (canvas.selectedNodeId === targetPromptId) {
    syncWidgetContainerValue(els.inspectorParams, null, "text", next);
  }
  scheduleAutosave(false);
  schedulePlanRefresh(false);
  toast(`Тег ${tag} добавлен в промт (${targetPromptId})`);
}

function handleOpenMedia({ item, slotIndex = 0, totalCount = 1, mediaKind = "image", widget, nodeId }) {
  if (!state.sessionId || !item) return;
  const viewItem = { ...item };
  if (widget?.kind === "file") {
    const savedOrig = state.graph?.nodes?.[nodeId]?.params?._crop_origins?.[widget.name];
    if (savedOrig && typeof savedOrig === "object") {
      Object.assign(viewItem, savedOrig);
    }
  }
  if (!viewItem.url && viewItem.rel_path) {
    viewItem.url = `/sessions/${state.sessionId}/${viewItem.rel_path}`;
  }

  openMediaLightbox({
    item: viewItem,
    slotIndex,
    totalCount,
    mediaKind,
    sessionId: state.sessionId,
    onToast: toast,
    onCropCommit: async ({ item: curItem, slotIndex: sIdx, rect, snap, mode }) => {
      const srcId = curItem.id || "";
      const srcRel = curItem.rel_path || "";
      const res = await api.cropSessionImage(state.sessionId, {
        source_input_id: srcId,
        source_rel_path: srcRel,
        x: Math.round(rect.x),
        y: Math.round(rect.y),
        width: Math.round(rect.width),
        height: Math.round(rect.height),
        snap,
        role: widget?.upload_role || "ref",
      });
      const croppedItem = {
        ...res.file,
        origin_file: curItem.origin_file || res.file.origin_file || srcRel,
        origin_input_id: curItem.origin_input_id || res.file.origin_input_id || srcId,
        origin_name: curItem.origin_name || curItem.name,
        origin_abs_path: curItem.origin_abs_path || curItem.abs_path,
        origin_sha256: curItem.origin_sha256 || curItem.sha256,
        origin_width: curItem.origin_width || curItem.width,
        origin_height: curItem.origin_height || curItem.height,
        prompt_only: Boolean(curItem.prompt_only),
      };
      const node = state.graph?.nodes?.[nodeId];
      if (!node) return { ok: false, error: "Нода не найдена" };
      if (widget?.kind === "file" && mode !== "replace") {
        toast(`Копия сохранена в inputs/ сессии: ${croppedItem.name}`);
        return { ok: true };
      }
      canvas.pushUndoSnapshot();
      state.viewingHistoryRunId = "";
      graphEditVersion += 1;
      node.params = node.params || {};
      if (widget?.kind === "file") {
        node.params._crop_origins = node.params._crop_origins || {};
        node.params._crop_origins[widget.name] = {
          origin_file: croppedItem.origin_file,
          origin_input_id: croppedItem.origin_input_id,
          origin_name: croppedItem.origin_name,
          origin_abs_path: croppedItem.origin_abs_path,
          origin_sha256: croppedItem.origin_sha256,
          origin_width: croppedItem.origin_width,
          origin_height: croppedItem.origin_height,
        };
        node.params[widget.name] = croppedItem.abs_path;
      } else {
        const list = Array.isArray(node.params[widget?.name || "files"]) ? [...node.params[widget?.name || "files"]] : [];
        if (mode === "replace" && sIdx >= 0 && sIdx < list.length) {
          list[sIdx] = croppedItem;
        } else {
          if (list.length >= 9) {
            return { ok: false, error: "Достигнут лимит 9 картинок (<Picture 1..9>)" };
          }
          list.push(croppedItem);
        }
        node.params[widget?.name || "files"] = list;
      }
      canvas.renderNodes();
      renderRightInspector();
      await scheduleAutosave(true);
      schedulePlanRefresh(true);
      toast(`Кадрировано: ${croppedItem.width}×${croppedItem.height}`);
      return { ok: true };
    },
    onResetOriginal: async (sIdx, curItem) => {
      const node = state.graph?.nodes?.[nodeId];
      if (!node) return { ok: false, error: "Нода не найдена" };
      const savedOrig = widget?.kind === "file" ? node.params?._crop_origins?.[widget.name] : null;
      const origFile = savedOrig?.origin_file || curItem?.origin_file;
      const origAbs = savedOrig?.origin_abs_path || curItem?.origin_abs_path;
      if (!origFile && !origAbs) return { ok: false, error: "Исходный файл не найден" };
      canvas.pushUndoSnapshot();
      state.viewingHistoryRunId = "";
      graphEditVersion += 1;
      node.params = node.params || {};
      if (widget?.kind === "file") {
        node.params[widget.name] = origAbs || origFile;
        if (node.params._crop_origins) delete node.params._crop_origins[widget.name];
      } else {
        const list = Array.isArray(node.params[widget?.name || "files"]) ? [...node.params[widget?.name || "files"]] : [];
        const restored = {
          id: curItem.origin_input_id || curItem.id,
          name: curItem.origin_name || origFile.split("/").pop(),
          rel_path: origFile,
          abs_path: origAbs || curItem.abs_path,
          sha256: curItem.origin_sha256 || "",
          width: curItem.origin_width,
          height: curItem.origin_height,
          url: `/sessions/${state.sessionId}/${origFile}`,
          prompt_only: Boolean(curItem.prompt_only),
        };
        if (sIdx >= 0 && sIdx < list.length) list[sIdx] = restored;
        node.params[widget?.name || "files"] = list;
      }
      canvas.renderNodes();
      renderRightInspector();
      await scheduleAutosave(true);
      schedulePlanRefresh(true);
      toast("Восстановлено исходное изображение");
      return { ok: true };
    },
  });
}

const canvas = new FlowCanvas({
  wrapEl: els.canvasWrap,
  stageEl: els.canvasStage,
  svgEl: els.wiresSvg,
  nodesEl: els.nodesLayer,
  callbacks: {
    onZoomChanged: (z) => { els.zoomLabel.textContent = `${Math.round(z * 100)}%`; },
    onSelectNode: () => renderRightInspector(),
    onGraphChanged: async (graph, { rerenderInspector = false, immediatePlan = false } = {}) => {
      state.graph = graph;
      state.viewingHistoryRunId = "";
      graphEditVersion += 1;
      if (rerenderInspector) renderRightInspector();
      scheduleAutosave(false);
      schedulePlanRefresh(Boolean(immediatePlan));
    },
    onParamEdited: (nid, key, val) => {
      state.viewingHistoryRunId = "";
      graphEditVersion += 1;
      const targetNode = state.graph?.nodes?.[nid];
      if (key === "file" && targetNode?.params?._crop_origins) {
        delete targetNode.params._crop_origins[key];
      }
      if (nid === canvas.selectedNodeId) {
        syncWidgetContainerValue(els.inspectorParams, null, key, val);
        if (key === "files" || key === "file") renderRightInspector();
      }
      scheduleAutosave(false);
      schedulePlanRefresh(false);
    },
    onRunBranch: (nid) => executeRun({ targets: [nid] }),
    onForceNode: (nid) => executeRun({ targets: null, forceNodes: [nid] }),
    onUploadFile: async (file, role = "ref") => {
      await ensureActiveSession();
      const res = await api.uploadSessionFile(state.sessionId, file, role || "ref");
      toast(`Загружен файл: ${res.file.name}`);
      return res.file;
    },
    onOpenMedia: (payload) => handleOpenMedia(payload),
    onInsertPromptTag: (nid, tag) => handleInsertPromptTag(nid, tag),
    onOpenPaletteAt: (cx, cy, worldPos) => openNodePalette(cx, cy, worldPos, null),
    onDropWireOnEmptyCanvas: (origin) => openNodePalette(origin.clientX, origin.clientY, origin.worldPos, origin),
    onToast: (m, err) => toast(m, err),
  },
});

function openModal(id) { document.getElementById(id)?.classList.remove("hidden"); }
function closeModal(id) { document.getElementById(id)?.classList.add("hidden"); }
document.querySelectorAll("[data-close-modal]").forEach((btn) => {
  btn.onclick = () => closeModal(btn.dataset.closeModal);
});

function setRightTab(tab) {
  state.rightTab = tab;
  document.querySelectorAll(".tf-tab").forEach((b) => b.classList.toggle("active", b.dataset.rtab === tab));
  els.inspectorParams.classList.toggle("hidden", tab !== "params");
  els.inspectorProvenance.classList.toggle("hidden", tab !== "provenance");
  renderRightInspector();
}
document.querySelectorAll(".tf-tab").forEach((btn) => {
  btn.onclick = () => setRightTab(btn.dataset.rtab);
});

function renderRightInspector() {
  const nid = canvas.selectedNodeId;
  const nodeData = nid ? state.graph?.nodes?.[nid] : null;
  const spec = nodeData ? canvas.getSpec(nodeData) : null;
  const promptTags = nodeData?.type === "input.prompt" ? collectConnectedPromptTags(nid) : [];

  renderParamsInspector({
    container: els.inspectorParams,
    nodeId: nid,
    nodeData,
    spec,
    sessionId: state.sessionId,
    catalog: state.catalog,
    planState: nid ? canvas.planByNode[nid] : null,
    connectedPromptTags: promptTags,
    advancedOpen: Boolean(nid && state.advancedOpen[nid]),
    onToggleAdvanced: (id, open) => {
      if (id) state.advancedOpen[id] = Boolean(open);
    },
    onParamChange: (id, k, v) => {
      const targetNode = state.graph?.nodes?.[id];
      if (!targetNode) return;
      canvas.pushUndoSnapshot();
      state.viewingHistoryRunId = "";
      graphEditVersion += 1;
      targetNode.params = targetNode.params || {};
      targetNode.params[k] = v;
      if (k === "file" && targetNode.params._crop_origins) {
        delete targetNode.params._crop_origins[k];
      }
      syncWidgetContainerValue(els.nodesLayer, id, k, v);
      if (k === "files" || k === "file") {
        canvas.renderNodes();
        renderRightInspector();
      }
      scheduleAutosave(false);
      schedulePlanRefresh(false);
    },
    onUploadFile: async (file, role = "ref") => {
      await ensureActiveSession();
      const res = await api.uploadSessionFile(state.sessionId, file, role || "ref");
      return res.file;
    },
    onOpenMedia: (payload) => handleOpenMedia(payload),
    onInsertPromptTag: (id, tag) => handleInsertPromptTag(id, tag),
    onRunBranch: (id) => executeRun({ targets: [id] }),
    onForceNode: (id) => executeRun({ targets: null, forceNodes: [id] }),
    onDuplicateNode: () => canvas.duplicateSelected(),
    onDeleteNode: (id) => canvas.deleteNode(id),
    sam3MaskPreview: nid ? (state.sam3MaskPreviews[nid] || null) : null,
    onPreviewSam3Mask: (id) => handlePreviewSam3Mask(id),
    runState: nid ? (state.run?.nodes?.[nid] || null) : null,
  });

  renderProvenanceInspector({
    container: els.inspectorProvenance,
    run: state.run,
    nodeId: nid,
    logs: state.runLogs,
  });
}

function isActiveRunStatus(status) {
  return status === "running" || status === "queued";
}

async function handlePreviewSam3Mask(nodeId) {
  if (!nodeId || !state.graph?.nodes?.[nodeId]) return;
  try {
    await ensureActiveSession();
    await flushPendingAutosave();
  } catch (err) {
    toast(`Ошибка подготовки сессии: ${err.message}`, true);
    return;
  }
  state.sam3MaskPreviews[nodeId] = { loading: true, data: null, error: "" };
  renderRightInspector();
  try {
    const data = await api.previewSam3Mask({
      session_id: state.sessionId,
      graph: state.graph,
      node_id: nodeId,
    });
    state.sam3MaskPreviews[nodeId] = { loading: false, data, error: "" };
    const clipped = (data.clipped_frames || []).length;
    if (clipped > 0) {
      toast(`⚠ Маска обрезается кропом на ${clipped} к. — см. красную рамку!`, true);
    } else {
      toast("Превью рабочей маски готово");
    }
  } catch (err) {
    state.sam3MaskPreviews[nodeId] = { loading: false, data: null, error: err.message || String(err) };
    toast(`Ошибка превью маски: ${err.message}`, true);
  }
  if (canvas.selectedNodeId === nodeId) {
    renderRightInspector();
  }
}

function updateLatentBanner(latents) {
  const avail = (latents || []).filter((l) => l.latent_available && !l.pinned);
  if (!avail.length || isActiveRunStatus(state.run?.status)) {
    els.latentBanner.classList.add("hidden");
    return;
  }
  const mb = (avail.reduce((a, b) => a + b.latent_bytes + (b.cache_bytes || 0), 0) / (1024 * 1024)).toFixed(1);
  els.latentBannerText.textContent = `В сессии ${avail.length} незакреплённых черновых латентов (${mb} МБ). Оставить для ветвления или удалить для экономии места?`;
  els.latentBanner.classList.remove("hidden");
}

function updateRunButtons() {
  const running = isActiveRunStatus(state.run?.status);
  els.btnCancelRun.classList.toggle("hidden", !running);
  els.btnRunAll.disabled = running;
  els.btnRunSelected.disabled = running;
}

function stopSse() {
  sseToken += 1;
  if (sseFetchCtrl) {
    sseFetchCtrl.abort();
    sseFetchCtrl = null;
  }
  if (state.unsubscribeSse) {
    state.unsubscribeSse();
    state.unsubscribeSse = null;
  }
}

function attachRunSse(runId) {
  stopSse();
  const myTok = ++sseToken;
  state.unsubscribeSse = subscribeRunEvents(runId, {
    onEvent: async (ev) => {
      if (myTok !== sseToken || state.run?.id !== runId) return;
      state.runLogs.push(ev);
      if (ev.node_id && ev.event === "progress") {
        state.progressByNode[ev.node_id] = { step: ev.step || 0, steps: ev.steps || 0, message: ev.message || "" };
        canvas.progressByNode = state.progressByNode;
        canvas.syncProgressInPlace();
      }
      if (ev.event?.startsWith("node_")) {
        if (sseFetchCtrl) sseFetchCtrl.abort();
        sseFetchCtrl = new AbortController();
        const res = await api.getRun(runId, { signal: sseFetchCtrl.signal }).catch(() => null);
        if (myTok !== sseToken || state.run?.id !== runId) return;
        if (res?.run) {
          state.run = res.run;
          canvas.setState({ graph: state.graph, run: state.run, progressByNode: state.progressByNode });
        }
      }
      if (state.rightTab === "provenance") renderRightInspector();
    },
    onDone: async () => {
      if (myTok !== sseToken || state.run?.id !== runId) return;
      if (sseFetchCtrl) sseFetchCtrl.abort();
      sseFetchCtrl = new AbortController();
      const res = await api.getRun(runId, { signal: sseFetchCtrl.signal }).catch(() => null);
      if (myTok !== sseToken || state.run?.id !== runId) return;
      if (res?.run) {
        state.run = res.run;
        canvas.setState({ graph: state.graph, run: state.run, progressByNode: {} });
        updateLatentBanner(res.latents);
      }
      updateRunButtons();
      await refreshSidebar();
      renderRightInspector();
      toast(state.run?.status === "completed" ? "Выполнение завершено" : `Статус: ${state.run?.status}`);
    },
  });
}

async function loadSessionAndGraph(sessionId, preferredRunId = "") {
  const myLoad = ++loadToken;
  stopSse();
  await flushPendingAutosave();
  if (myLoad !== loadToken) return;
  const data = await api.getSession(sessionId);
  if (myLoad !== loadToken) return;
  const s = data.session;
  state.sessionId = s.session_id;
  state.session = s;
  state.graph = s.workflow;
  state.viewingHistoryRunId = "";
  graphEditVersion += 1;
  state.runLogs = [];
  state.progressByNode = {};
  els.sessionPill.textContent = `${s.session_id} · ${s.title}`;

  const runs = s.runs || [];
  let chosenRun = null;
  if (preferredRunId) {
    chosenRun = runs.find((r) => r.id === preferredRunId) || null;
    if (!chosenRun) {
      const full = await api.getRun(preferredRunId).catch(() => null);
      if (myLoad !== loadToken) return;
      chosenRun = full?.run || null;
    }
    state.viewingHistoryRunId = preferredRunId;
  } else if (runs.length) {
    chosenRun = runs[0];
  }
  state.run = chosenRun;
  if (chosenRun?.graph && (preferredRunId || !state.graph || !Object.keys(state.graph.nodes || {}).length)) {
    state.graph = chosenRun.graph;
  }

  const nodeIds = Object.keys(state.graph?.nodes || {});
  canvas.setState({
    sessionId: s.session_id,
    graph: state.graph,
    run: state.run,
    progressByNode: {},
    selectedNodeId: nodeIds[0] || null,
    resetHistory: true,
  });
  requestAnimationFrame(() => canvas.fitView());

  renderRightInspector();
  updateRunButtons();
  updateLatentBanner(s.latents_summary);
  renderSessionsTree(els.sessionsTree, state.days, state.sessionId, (sid) => loadSessionAndGraph(sid));
  renderRunsList(els.runsList, state.runs, state.run?.id || "", (rid, sid) => loadRun(rid, sid));
  schedulePlanRefresh(true);

  if (isActiveRunStatus(state.run?.status)) {
    attachRunSse(state.run.id);
  }
}

async function loadRun(runId, sessionId) {
  if (sessionId && sessionId !== state.sessionId) {
    await loadSessionAndGraph(sessionId, runId);
    return;
  }
  const myLoad = ++loadToken;
  stopSse();
  await flushPendingAutosave();
  if (myLoad !== loadToken) return;
  const res = await api.getRun(runId);
  if (myLoad !== loadToken) return;
  state.run = res.run;
  state.graph = res.run.graph || state.graph;
  state.viewingHistoryRunId = runId;
  graphEditVersion += 1;
  state.runLogs = [];
  canvas.setState({ sessionId: state.sessionId, graph: state.graph, run: state.run, progressByNode: {}, resetHistory: true });
  updateRunButtons();
  updateLatentBanner(res.latents);
  renderRunsList(els.runsList, state.runs, state.run?.id || "", (rid, sid) => loadRun(rid, sid));
  renderRightInspector();
  schedulePlanRefresh(true);
  if (isActiveRunStatus(state.run?.status)) attachRunSse(state.run.id);
}

async function ensureActiveSession() {
  if (state.sessionId) return state.sessionId;
  const tplId = state.templates[0]?.id || "open_h3_ic_up4_nosharp";
  const res = await api.createSession({ template_id: tplId });
  await refreshSidebar();
  await loadSessionAndGraph(res.session.session_id);
  return state.sessionId;
}

async function executeRun({ targets = null, forceNodes = null } = {}) {
  try {
    await ensureActiveSession();
    if (!state.viewingHistoryRunId) await scheduleAutosave(true);
    const res = await api.runGraph({
      session_id: state.sessionId,
      graph: state.graph,
      targets,
      force_nodes: forceNodes,
    });
    state.run = res.run;
    state.runLogs = [];
    state.progressByNode = {};
    canvas.setState({ sessionId: state.sessionId, graph: state.graph, run: state.run, progressByNode: {} });
    updateRunButtons();
    setRightTab("provenance");
    await refreshSidebar();
    attachRunSse(res.run_id);
    toast(`Запущено: ${res.run_id}`);
  } catch (err) {
    toast(`Ошибка запуска: ${err.message}`, true);
  }
}

async function refreshSidebar() {
  const [sessRes, runsRes] = await Promise.all([api.getSessions(), api.getRuns("", 60)]);
  state.days = sessRes.days || [];
  state.runs = runsRes.runs || [];
  renderSessionsTree(els.sessionsTree, state.days, state.sessionId, (sid) => loadSessionAndGraph(sid));
  renderRunsList(els.runsList, state.runs, state.run?.id || "", (rid, sid) => loadRun(rid, sid));
}

function isPortTypesCompat(outType, inType, accepts = []) {
  if (outType === "ANY" || inType === "ANY") return true;
  if (outType === inType) return true;
  return Array.isArray(accepts) && accepts.includes(outType);
}

function buildPaletteEntries(filterText, linkOrigin) {
  const q = String(filterText || "").trim().toLowerCase().replaceAll("ё", "е");
  const entries = [];
  for (const spec of state.nodes) {
    if (!linkOrigin) {
      const hay = `${spec.title} ${spec.type_id} ${spec.category} ${spec.description || ""}`.toLowerCase().replaceAll("ё", "е");
      if (q && !hay.includes(q)) continue;
      entries.push({ spec, targetPort: "", targetLabel: "", direction: "", compatLabel: "" });
      continue;
    }
    const matchingPorts = linkOrigin.originDirection === "out"
      ? (spec.inputs || []).filter((inp) => isPortTypesCompat(linkOrigin.originType, inp.type, inp.accepts || []))
      : (spec.outputs || []).filter((outp) => isPortTypesCompat(outp.type, linkOrigin.originType, linkOrigin.originAccepts || []));
    if (!matchingPorts.length) continue;

    for (const p of matchingPorts) {
      const targetLabel = matchingPorts.length > 1
        ? `${spec.title} → ${p.label || p.name}`
        : spec.title;
      const compatLabel = linkOrigin.originDirection === "out"
        ? `→ ${p.label || p.name} (${p.type})`
        : `${p.label || p.name} (${p.type}) →`;
      const hay = `${spec.title} ${targetLabel} ${spec.type_id} ${spec.category} ${spec.description || ""}`.toLowerCase().replaceAll("ё", "е");
      if (q && !hay.includes(q)) continue;
      entries.push({
        spec,
        targetPort: p.name,
        targetLabel,
        direction: linkOrigin.originDirection,
        compatLabel,
      });
    }
  }
  return entries;
}

function renderPaletteEntries(filterText) {
  const origin = state.paletteLinkOrigin;
  const headerText = origin
    ? `Подключить от «${origin.originTitle}» (${origin.originPortLabel}: ${origin.originType})`
    : "";
  const entries = buildPaletteEntries(filterText, origin);
  renderCompatiblePicker(els.paletteList, entries, {
    headerText,
    emptyText: origin
      ? `Нет нод, совместимых с типом ${origin.originType}`
      : "Ничего не найдено",
    onSelect: (entry) => {
      els.nodePalette.classList.add("hidden");
      if (origin && entry.targetPort) {
        canvas.addNodeAndConnect({
          typeId: entry.spec.type_id,
          targetPort: entry.targetPort,
          worldPos: state.paletteWorldPos,
          linkOrigin: origin,
        });
      } else {
        canvas.addNode(entry.spec.type_id, state.paletteWorldPos);
      }
      state.paletteLinkOrigin = null;
    },
  });
}

function openNodePalette(cx, cy, worldPos, linkOrigin = null) {
  state.paletteWorldPos = worldPos || null;
  state.paletteLinkOrigin = linkOrigin || null;
  els.nodePalette.style.left = `${Math.min(window.innerWidth - 360, Math.max(12, cx))}px`;
  els.nodePalette.style.top = `${Math.min(window.innerHeight - 440, Math.max(56, cy))}px`;
  els.paletteSearch.value = "";
  renderPaletteEntries("");
  els.nodePalette.classList.remove("hidden");
  els.paletteSearch.focus();
}

async function openTemplatesGallery() {
  try {
    const fresh = await api.getTemplates();
    if (fresh?.templates) state.templates = fresh.templates;
  } catch {
    // Use cached templates if refresh fails
  }
  renderWorkflowLibraryModal(els.templatesBody, state.templates, {
    onCreateSession: async (tpl) => {
      const res = await api.createSession({ template_id: tpl.id });
      closeModal("templatesModal");
      await refreshSidebar();
      await loadSessionAndGraph(res.session.session_id);
      toast(`Создана сессия: ${tpl.title}`);
    },
  });
  openModal("templatesModal");
}

async function openPacksModal(initialTab = "engine") {
  const [data, freshCat] = await Promise.all([
    api.getPacks(),
    state.catalog?.engine ? Promise.resolve(state.catalog) : api.getCatalog().catch(() => state.catalog),
  ]);
  if (freshCat) state.catalog = freshCat;
  renderPacksModal(els.packsBody, data, {
    catalog: state.catalog,
    initialTab,
    onToggle: async (pid, enabled) => {
      const [res, tplRes] = await Promise.all([api.togglePack(pid, enabled), api.getTemplates()]);
      state.nodes = res.nodes;
      state.templates = tplRes.templates || state.templates;
      canvas.setCatalog(state.nodes, state.portColors, state.catalog);
      canvas.renderNodes();
      schedulePlanRefresh(true);
      await openPacksModal("packs");
      toast(`Пак ${pid}: ${enabled ? "включён" : "выключен"}`);
    },
    onRefreshCatalog: async (curTab) => {
      const [cat, tpl] = await Promise.all([
        api.refreshCatalog(),
        api.getTemplates().catch(() => ({ templates: state.templates })),
      ]);
      state.catalog = cat || state.catalog;
      state.templates = tpl.templates || state.templates;
      canvas.setCatalog(state.nodes, state.portColors, state.catalog);
      canvas.renderNodes();
      schedulePlanRefresh(true);
      await openPacksModal(curTab || initialTab);
      toast("Интроспекция Tela и каталог моделей обновлены");
    },
  });
  openModal("packsModal");
}

async function openLatentsModal() {
  await ensureActiveSession();
  const res = await api.getLatents(state.sessionId);
  const rerender = async () => {
    const fresh = await api.getLatents(state.sessionId);
    renderLatentsModal(els.latentsBody, fresh.latents, handlers);
    updateLatentBanner(fresh.latents);
    await refreshSidebar();
  };
  const handlers = {
    onPin: async (aid, pinned) => {
      await api.pinLatent(state.sessionId, aid, pinned);
      await rerender();
    },
    onDiscard: async (aid) => {
      const out = await api.discardLatent(state.sessionId, aid);
      toast(`Латент удалён (${(out.result.freed_bytes / (1024 * 1024)).toFixed(1)} МБ освобождено)`);
      await rerender();
    },
    onFinish: async (discardUnpinned) => {
      const out = await api.finishSession(state.sessionId, discardUnpinned);
      toast(`Сессия завершена · освобождено ${(out.result.freed_bytes / (1024 * 1024)).toFixed(1)} МБ`);
      await rerender();
    },
  };
  renderLatentsModal(els.latentsBody, res.latents, handlers);
  openModal("latentsModal");
}

async function handleImportedFile(file) {
  if (!file) return;
  try {
    if (file.name.toLowerCase().endsWith(".json")) {
      const graph = JSON.parse(await file.text());
      const res = await api.importGraph(graph, file.name.replace(/\.json$/i, ""));
      await refreshSidebar();
      await loadSessionAndGraph(res.session.session_id);
      toast(`Граф импортирован: ${file.name}`);
      return;
    }
    const res = await api.importMp4File(file);
    await refreshSidebar();
    await loadSessionAndGraph(res.session.session_id);
    toast(`Воркфлоу восстановлен из MP4: ${file.name}`);
  } catch (err) {
    toast(`Ошибка импорта ${file.name}: ${err.message}`, true);
  }
}

async function pollThermal() {
  try {
    const th = await api.getThermal();
    const temp = th.temperature;
    const lim = th.effective_limit;
    els.gpuTempText.textContent = temp != null ? `GPU ${temp}°C · ${lim}%` : `GPU ${lim}%`;
    els.thermalPill.classList.toggle("hot", temp != null && temp >= 82);
  } catch {
    // Ignore transient poll errors
  }
}

async function init() {
  const [nodesRes, tplRes, catRes] = await Promise.all([
    api.getNodes(),
    api.getTemplates(),
    api.getCatalog().catch(() => ({ models: [] })),
  ]);
  state.nodes = nodesRes.nodes || [];
  state.portColors = nodesRes.port_colors || {};
  state.templates = tplRes.templates || [];
  state.catalog = catRes || { models: [] };
  canvas.setCatalog(state.nodes, state.portColors, state.catalog);

  await refreshSidebar();
  if (state.days.length && state.days[0].sessions.length) {
    await loadSessionAndGraph(state.days[0].sessions[0].session_id);
  } else {
    const created = await api.createSession({ template_id: "open_h3_ic_up4_nosharp" });
    await refreshSidebar();
    await loadSessionAndGraph(created.session.session_id);
  }

  // Controls binding
  els.btnAddNode.onclick = () => openNodePalette(els.btnAddNode.getBoundingClientRect().left, 56, null, null);
  els.closePaletteBtn.onclick = () => {
    els.nodePalette.classList.add("hidden");
    state.paletteLinkOrigin = null;
  };
  els.paletteSearch.oninput = () => renderPaletteEntries(els.paletteSearch.value);

  els.btnTemplates.onclick = () => openTemplatesGallery();
  if (els.btnWorkflowLibrary) els.btnWorkflowLibrary.onclick = () => openTemplatesGallery();
  els.btnNewSession.onclick = () => openTemplatesGallery();

  els.btnRefreshRuns.onclick = () => refreshSidebar();
  els.btnSaveWorkflow.onclick = async () => {
    if (!state.sessionId || !state.graph) return;
    const res = await scheduleAutosave(true);
    if (res?.ok) toast("Воркфлоу сохранён");
  };
  els.btnRunAll.onclick = () => executeRun({ targets: null });
  els.btnRunSelected.onclick = () => {
    if (!canvas.selectedNodeId) return toast("Сначала выберите блок", true);
    executeRun({ targets: [canvas.selectedNodeId] });
  };
  els.btnCancelRun.onclick = async () => {
    if (!state.run?.id) return;
    try {
      const res = await api.cancelRun(state.run.id);
      if (res?.canceled) {
        toast("Запрошена остановка процесса...");
      } else {
        toast("Не удалось отменить — проверяем статус...", true);
      }
      const cur = await api.getRun(state.run.id).catch(() => null);
      if (cur?.run) {
        state.run = cur.run;
        updateRunButtons();
        canvas.setState({ graph: state.graph, run: state.run, progressByNode: state.progressByNode });
      }
    } catch (err) {
      toast(`Ошибка отмены: ${err.message}`, true);
    }
  };
  els.btnZoomOut.onclick = () => canvas.setZoom(canvas.zoom * 0.85);
  els.btnZoomIn.onclick = () => canvas.setZoom(canvas.zoom * 1.15);
  els.btnFitView.onclick = () => canvas.fitView();

  els.btnPacks.onclick = () => openPacksModal();
  els.btnReloadPacks.onclick = async () => {
    const [res, cat, tpl] = await Promise.all([
      api.reloadPacks(),
      api.refreshCatalog().catch(() => state.catalog),
      api.getTemplates().catch(() => ({ templates: state.templates })),
    ]);
    state.nodes = res.nodes;
    state.catalog = cat || state.catalog;
    state.templates = tpl.templates || state.templates;
    canvas.setCatalog(state.nodes, state.portColors, state.catalog);
    canvas.renderNodes();
    schedulePlanRefresh(true);
    await openPacksModal("packs");
    toast("Системы, паки и каталог моделей обновлены");
  };
  els.btnLatents.onclick = () => openLatentsModal();
  els.btnBannerKeep.onclick = () => els.latentBanner.classList.add("hidden");
  els.btnBannerDiscard.onclick = async () => {
    if (!state.sessionId) return;
    const out = await api.finishSession(state.sessionId, true);
    toast(`Удалено незакреплённых латентов на ${(out.result.freed_bytes / (1024 * 1024)).toFixed(1)} МБ`);
    els.latentBanner.classList.add("hidden");
    await refreshSidebar();
    await loadSessionAndGraph(state.sessionId);
  };

  els.importMp4Input.onchange = async () => {
    await handleImportedFile(els.importMp4Input.files?.[0]);
    els.importMp4Input.value = "";
  };

  // Drag-and-drop MP4/JSON anywhere onto canvas
  els.canvasWrap.addEventListener("dragover", (e) => {
    e.preventDefault();
    els.dropOverlay.classList.remove("hidden");
  });
  els.canvasWrap.addEventListener("dragleave", (e) => {
    if (!els.canvasWrap.contains(e.relatedTarget)) els.dropOverlay.classList.add("hidden");
  });
  els.canvasWrap.addEventListener("drop", async (e) => {
    e.preventDefault();
    els.dropOverlay.classList.add("hidden");
    const file = e.dataTransfer?.files?.[0];
    if (file) await handleImportedFile(file);
  });

  // Keyboard shortcuts
  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !els.nodePalette.classList.contains("hidden")) {
      e.preventDefault();
      els.nodePalette.classList.add("hidden");
      state.paletteLinkOrigin = null;
      return;
    }
    if (e.target.closest("input, textarea, select")) return;
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
      e.preventDefault();
      if (e.shiftKey) canvas.redo();
      else canvas.undo();
    } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") {
      e.preventDefault();
      canvas.redo();
    } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "d") {
      e.preventDefault();
      canvas.duplicateSelected();
    } else if (e.key === "Delete" || e.key === "Backspace") {
      if (canvas.selectedNodeId) canvas.deleteNode(canvas.selectedNodeId);
    } else if (e.key === "Escape") {
      els.nodePalette.classList.add("hidden");
      state.paletteLinkOrigin = null;
    }
  });

  pollThermal();
  const timer = setInterval(pollThermal, 3000);
  window.addEventListener("beforeunload", () => {
    clearInterval(timer);
    stopSse();
  });
}

init().catch((err) => {
  toast(`Ошибка инициализации: ${err.message}`, true);
});
