/** Free-canvas engine: pan, zoom, node dragging, resizing, bidirectional Bezier wires, undo/redo. */

import {
  createNodeElement,
  updateNodeFeaturesDOM,
  updateNodeProgressDOM,
} from "/flow/nodes.js";

function bezierPath(x1, y1, x2, y2) {
  const dx = Math.max(55, Math.abs(x2 - x1) * 0.55);
  return `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
}

export class FlowCanvas {
  constructor({ wrapEl, stageEl, svgEl, nodesEl, callbacks }) {
    this.wrapEl = wrapEl;
    this.stageEl = stageEl;
    this.svgEl = svgEl;
    this.nodesEl = nodesEl;
    this.cb = callbacks;

    this.pan = { x: 40, y: 40 };
    this.zoom = 1;
    this.graph = null;
    this.run = null;
    this.progressByNode = {};
    this.nodeSpecs = {};
    this.portColors = {};
    this.catalog = { models: [] };
    this.planByNode = {};
    this.selectedNodeId = null;
    this.sessionId = "";

    this.undoStack = [];
    this.redoStack = [];

    this._dragNode = null;
    this._resizeDrag = null;
    this._panning = null;
    this._wireDrag = null;
    this._rafWires = 0;

    this._bindEvents();
    this._applyTransform();
  }

  setCatalog(nodes, portColors, catalog = null) {
    this.nodeSpecs = {};
    for (const n of nodes) this.nodeSpecs[n.type_id] = n;
    this.portColors = portColors || {};
    if (catalog) this.catalog = catalog;
  }

  setPlan(plan) {
    const next = {};
    const nodeErrors = plan?.node_errors || {};
    for (const [nid, np] of Object.entries(plan?.nodes || {})) {
      next[nid] = {
        features: Array.isArray(np.features) ? np.features : [],
        warnings: Array.isArray(np.warnings) ? np.warnings : [],
        errors: Array.isArray(nodeErrors[nid]) ? nodeErrors[nid] : [],
      };
    }
    for (const [nid, errs] of Object.entries(nodeErrors)) {
      if (!next[nid]) {
        next[nid] = { features: [], warnings: [], errors: Array.isArray(errs) ? errs : [] };
      }
    }
    this.planByNode = next;
    this.syncNodeFeaturesInPlace();
  }

  syncNodeFeaturesInPlace() {
    for (const card of this.nodesEl.querySelectorAll(".tf-node[data-node-id]")) {
      const nid = card.dataset.nodeId;
      const p = this.planByNode[nid] || { features: [], warnings: [], errors: [] };
      updateNodeFeaturesDOM(card, p.features, p.warnings, p.errors);
    }
    this.scheduleWireRender();
  }

  syncProgressInPlace() {
    const runNodes = this.run?.nodes || {};
    for (const card of this.nodesEl.querySelectorAll(".tf-node[data-node-id]")) {
      const nid = card.dataset.nodeId;
      const status = runNodes[nid]?.status || "pending";
      updateNodeProgressDOM(card, status, this.progressByNode[nid] || null);
    }
  }

  getSpec(node) {
    const found = this.nodeSpecs[node.type];
    if (found) return found;
    return {
      type_id: node.type,
      version: node.version || 1,
      title: `${node.type} (отключён)`,
      color: "#78350f",
      available: false,
      unavailable_reason: "Этот пак отключён или удалён",
      inputs: Object.keys(node.inputs || {}).map((k) => ({ name: k, type: "ANY", label: k, color: "#94a3b8" })),
      outputs: [{ name: "out", type: "ANY", label: "out", color: "#94a3b8" }],
      widgets: [],
    };
  }

  setState({ sessionId, graph, run, progressByNode, selectedNodeId, plan, resetHistory = false }) {
    this.sessionId = sessionId ?? this.sessionId;
    this.graph = graph;
    if (run !== undefined) this.run = run;
    if (progressByNode !== undefined) this.progressByNode = progressByNode;
    if (selectedNodeId !== undefined) this.selectedNodeId = selectedNodeId;
    if (plan !== undefined) this.setPlan(plan);
    if (resetHistory) {
      this.undoStack = [];
      this.redoStack = [];
    }
    this.renderNodes();
  }

  pushUndoSnapshot(serialized = null) {
    if (!this.graph && !serialized) return;
    this.undoStack.push(serialized ?? JSON.stringify(this.graph));
    if (this.undoStack.length > 60) this.undoStack.shift();
    this.redoStack = [];
  }

  undo() {
    if (!this.undoStack.length || !this.graph) return false;
    this.redoStack.push(JSON.stringify(this.graph));
    this.graph = JSON.parse(this.undoStack.pop());
    if (this.selectedNodeId && !this.graph?.nodes?.[this.selectedNodeId]) {
      this.selectedNodeId = Object.keys(this.graph?.nodes || {})[0] || null;
    }
    this.renderNodes();
    this.cb.onGraphChanged?.(this.graph, { snapshotUndo: false, rerenderInspector: true, immediatePlan: true });
    this.cb.onSelectNode?.(this.selectedNodeId);
    return true;
  }

  redo() {
    if (!this.redoStack.length || !this.graph) return false;
    this.undoStack.push(JSON.stringify(this.graph));
    this.graph = JSON.parse(this.redoStack.pop());
    if (this.selectedNodeId && !this.graph?.nodes?.[this.selectedNodeId]) {
      this.selectedNodeId = Object.keys(this.graph?.nodes || {})[0] || null;
    }
    this.renderNodes();
    this.cb.onGraphChanged?.(this.graph, { snapshotUndo: false, rerenderInspector: true, immediatePlan: true });
    this.cb.onSelectNode?.(this.selectedNodeId);
    return true;
  }

  screenToWorld(clientX, clientY) {
    const r = this.wrapEl.getBoundingClientRect();
    return {
      x: (clientX - r.left - this.pan.x) / this.zoom,
      y: (clientY - r.top - this.pan.y) / this.zoom,
    };
  }

  _applyTransform() {
    this.stageEl.style.transform = `translate(${this.pan.x}px, ${this.pan.y}px) scale(${this.zoom})`;
    this.cb.onZoomChanged?.(this.zoom);
  }

  setZoom(nextZoom, anchorClient = null) {
    const clamped = Math.max(0.28, Math.min(2.0, nextZoom));
    if (anchorClient) {
      const before = this.screenToWorld(anchorClient.x, anchorClient.y);
      this.zoom = clamped;
      const r = this.wrapEl.getBoundingClientRect();
      this.pan.x = anchorClient.x - r.left - before.x * this.zoom;
      this.pan.y = anchorClient.y - r.top - before.y * this.zoom;
    } else {
      this.zoom = clamped;
    }
    this._applyTransform();
  }

  fitView() {
    const entries = Object.entries(this.graph?.nodes || {});
    if (!entries.length) {
      this.pan = { x: 40, y: 40 };
      this.zoom = 1;
      this._applyTransform();
      return;
    }
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (const [nid, n] of entries) {
      const [x, y] = n.xy || [0, 0];
      const card = this.nodesEl.querySelector(`.tf-node[data-node-id="${CSS.escape(nid)}"]`);
      const w = card?.offsetWidth || n.size?.[0] || 310;
      const h = card?.offsetHeight || n.size?.[1] || 300;
      minX = Math.min(minX, x);
      minY = Math.min(minY, y);
      maxX = Math.max(maxX, x + w);
      maxY = Math.max(maxY, y + h);
    }
    const r = this.wrapEl.getBoundingClientRect();
    const pad = 56;
    const spanW = Math.max(200, maxX - minX);
    const spanH = Math.max(200, maxY - minY);
    const zx = (r.width - pad * 2) / spanW;
    const zy = (r.height - pad * 2) / spanH;
    this.zoom = Math.max(0.28, Math.min(1.05, Math.min(zx, zy)));
    const usedW = spanW * this.zoom;
    const usedH = spanH * this.zoom;
    const offX = Math.max(pad, (r.width - usedW) / 2);
    const offY = Math.max(pad, (r.height - usedH) / 2);
    this.pan.x = offX - minX * this.zoom;
    this.pan.y = offY - minY * this.zoom;
    this._applyTransform();
    this.scheduleWireRender();
  }

  _bindEvents() {
    this.wrapEl.addEventListener("pointerdown", (e) => {
      if (e.button === 1 || (e.button === 0 && !e.target.closest(".tf-node") && !e.target.closest(".tf-wire-hit"))) {
        this._panning = { startX: e.clientX, startY: e.clientY, origPanX: this.pan.x, origPanY: this.pan.y };
        this.wrapEl.classList.add("panning");
      }
    });

    this.wrapEl.addEventListener("contextmenu", (e) => {
      if (e.target.closest(".tf-node")) return;
      e.preventDefault();
      this.cb.onOpenPaletteAt?.(e.clientX, e.clientY, this.screenToWorld(e.clientX, e.clientY));
    });

    this.wrapEl.addEventListener("dblclick", (e) => {
      if (e.target.closest(".tf-node")) return;
      this.cb.onOpenPaletteAt?.(e.clientX, e.clientY, this.screenToWorld(e.clientX, e.clientY));
    });

    this.wrapEl.addEventListener("wheel", (e) => {
      if (e.target.closest("textarea, .tf-log-box, select")) return;
      e.preventDefault();
      const factor = e.deltaY < 0 ? 1.1 : 0.9;
      this.setZoom(this.zoom * factor, { x: e.clientX, y: e.clientY });
    }, { passive: false });

    window.addEventListener("pointermove", (e) => {
      if (this._panning) {
        this.pan.x = this._panning.origPanX + (e.clientX - this._panning.startX);
        this.pan.y = this._panning.origPanY + (e.clientY - this._panning.startY);
        this._applyTransform();
      } else if (this._dragNode) {
        const d = this._dragNode;
        const dx = (e.clientX - d.startX) / this.zoom;
        const dy = (e.clientY - d.startY) / this.zoom;
        const nx = Math.round((d.origX + dx) / 10) * 10;
        const ny = Math.round((d.origY + dy) / 10) * 10;
        const nodeObj = this.graph.nodes[d.nodeId];
        if (nodeObj) {
          nodeObj.xy = [nx, ny];
          const el = this.nodesEl.querySelector(`.tf-node[data-node-id="${CSS.escape(d.nodeId)}"]`);
          if (el) {
            el.style.left = `${nx}px`;
            el.style.top = `${ny}px`;
          }
          this.scheduleWireRender();
        }
      } else if (this._resizeDrag) {
        const rd = this._resizeDrag;
        const dx = (e.clientX - rd.startX) / this.zoom;
        const dy = (e.clientY - rd.startY) / this.zoom;
        const w = Math.max(240, Math.min(920, Math.round((rd.origW + dx) / 10) * 10));
        const h = Math.max(120, Math.min(920, Math.round((rd.origH + dy) / 10) * 10));
        const nodeObj = this.graph.nodes[rd.nodeId];
        if (nodeObj) {
          nodeObj.size = [w, h];
          const el = this.nodesEl.querySelector(`.tf-node[data-node-id="${CSS.escape(rd.nodeId)}"]`);
          if (el) {
            el.style.width = `${w}px`;
            el.style.minHeight = `${h}px`;
          }
          this.scheduleWireRender();
        }
      } else if (this._wireDrag) {
        const w = this.screenToWorld(e.clientX, e.clientY);
        this._wireDrag.curWorld = w;
        this.renderWires();
      }
    });

    window.addEventListener("pointerup", (e) => {
      if (this._panning) {
        this._panning = null;
        this.wrapEl.classList.remove("panning");
      }
      if (this._dragNode) {
        const d = this._dragNode;
        this._dragNode = null;
        const cur = this.graph?.nodes?.[d.nodeId]?.xy || [d.origX, d.origY];
        if (cur[0] !== d.origX || cur[1] !== d.origY) {
          this.pushUndoSnapshot(d.preDragJson);
          this.cb.onGraphChanged?.(this.graph, { snapshotUndo: false });
        }
      }
      if (this._resizeDrag) {
        const rd = this._resizeDrag;
        this._resizeDrag = null;
        const cur = this.graph?.nodes?.[rd.nodeId]?.size || [rd.origW, rd.origH];
        if (cur[0] !== rd.origW || cur[1] !== rd.origH) {
          this.pushUndoSnapshot(rd.preDragJson);
          this.cb.onGraphChanged?.(this.graph, { snapshotUndo: false });
        }
      }
      if (this._wireDrag) {
        this._finishWireDrag(e);
      }
    });
  }

  _wouldCreateCycle(srcId, dstId) {
    if (srcId === dstId) return true;
    const nodes = this.graph?.nodes || {};
    const visited = new Set();
    const stack = [srcId];
    while (stack.length) {
      const cur = stack.pop();
      if (cur === dstId) return true;
      if (visited.has(cur)) continue;
      visited.add(cur);
      const ins = nodes[cur]?.inputs || {};
      for (const raw of Object.values(ins)) {
        const arr = Array.isArray(raw) ? raw : (raw ? [raw] : []);
        for (const ref of arr) {
          const dot = ref.indexOf(".");
          if (dot > 0) stack.push(ref.slice(0, dot));
        }
      }
    }
    return false;
  }

  _isTypesCompatible(outType, inType, accepts = []) {
    if (outType === "ANY" || inType === "ANY") return true;
    if (outType === inType) return true;
    return Array.isArray(accepts) && accepts.includes(outType);
  }

  _isPortCompatible(outType, inSockEl) {
    const inType = inSockEl.dataset.portType || "ANY";
    const accepts = (inSockEl.dataset.accepts || "").split(",").filter(Boolean);
    return this._isTypesCompatible(outType, inType, accepts);
  }

  _startWireDrag(e, nodeId, portName, dir, portSpec) {
    e.stopPropagation();
    const startWorld = this._socketCenterWorld(nodeId, portName, dir) || this.screenToWorld(e.clientX, e.clientY);
    const nodeData = this.graph?.nodes?.[nodeId];
    const nodeSpec = nodeData ? this.getSpec(nodeData) : null;
    this._wireDrag = {
      dir,
      originNodeId: nodeId,
      originPort: portName,
      originType: portSpec.type || "ANY",
      originAccepts: portSpec.accepts || [],
      originMultiple: Boolean(portSpec.multiple),
      originTitle: nodeSpec?.title || nodeId,
      originPortLabel: portSpec.label || portName,
      startClientX: e.clientX,
      startClientY: e.clientY,
      startWorld,
      curWorld: startWorld,
    };

    if (dir === "out") {
      this.nodesEl.querySelectorAll('.tf-socket[data-port-dir="in"]').forEach((sock) => {
        if (sock.dataset.nodeId !== nodeId && this._isPortCompatible(portSpec.type, sock)) {
          sock.classList.add("compatible");
        } else {
          sock.classList.add("incompatible");
        }
      });
    } else {
      this.nodesEl.querySelectorAll('.tf-socket[data-port-dir="out"]').forEach((sock) => {
        const outT = sock.dataset.portType || "ANY";
        if (sock.dataset.nodeId !== nodeId && this._isTypesCompatible(outT, portSpec.type, portSpec.accepts || [])) {
          sock.classList.add("compatible");
        } else {
          sock.classList.add("incompatible");
        }
      });
    }
    this.renderWires();
  }

  _connectSockets(srcId, srcPort, dstId, dstPort, multiple = false) {
    const dstNode = this.graph.nodes[dstId];
    if (!dstNode) return;
    dstNode.inputs = dstNode.inputs || {};
    const nextRef = `${srcId}.${srcPort}`;
    if (multiple) {
      const cur = dstNode.inputs[dstPort];
      const arr = Array.isArray(cur) ? [...cur] : (cur ? [cur] : []);
      if (!arr.includes(nextRef)) arr.push(nextRef);
      dstNode.inputs[dstPort] = arr;
    } else {
      dstNode.inputs[dstPort] = nextRef;
    }
  }

  _finishWireDrag(e) {
    const drag = this._wireDrag;
    this._wireDrag = null;
    this.nodesEl.querySelectorAll(".tf-socket").forEach((s) => s.classList.remove("compatible", "incompatible"));

    const targetDir = drag.dir === "out" ? "in" : "out";
    const elem = document.elementFromPoint(e.clientX, e.clientY);
    const hit = elem?.closest?.(`.tf-socket[data-port-dir="${targetDir}"]`);
    if (hit) {
      const hitId = hit.dataset.nodeId;
      const hitPort = hit.dataset.portName;
      const srcId = drag.dir === "out" ? drag.originNodeId : hitId;
      const srcPort = drag.dir === "out" ? drag.originPort : hitPort;
      const dstId = drag.dir === "out" ? hitId : drag.originNodeId;
      const dstPort = drag.dir === "out" ? hitPort : drag.originPort;

      const outType = drag.dir === "out" ? drag.originType : (hit.dataset.portType || "ANY");
      const inType = drag.dir === "out" ? (hit.dataset.portType || "ANY") : drag.originType;
      const inAccepts = drag.dir === "out" ? (hit.dataset.accepts || "").split(",").filter(Boolean) : drag.originAccepts;
      const dstMult = drag.dir === "out" ? (hit.dataset.multiple === "1") : Boolean(drag.originMultiple);

      if (srcId === dstId) {
        this.cb.onToast?.("Нельзя подключить узел к самому себе", true);
      } else if (!this._isTypesCompatible(outType, inType, inAccepts)) {
        this.cb.onToast?.(`Несовместимые типы портов (${outType} → ${inType})`, true);
      } else if (this._wouldCreateCycle(srcId, dstId)) {
        this.cb.onToast?.("Связь создаёт цикл в графе", true);
      } else {
        this.pushUndoSnapshot();
        this._connectSockets(srcId, srcPort, dstId, dstPort, dstMult);
        this.cb.onGraphChanged?.(this.graph, { snapshotUndo: false });
      }
      this.renderWires();
      return;
    }

    const moved = Math.hypot(e.clientX - drag.startClientX, e.clientY - drag.startClientY);
    if (moved >= 10 && !elem?.closest?.(".tf-node")) {
      this.cb.onDropWireOnEmptyCanvas?.({
        originNodeId: drag.originNodeId,
        originPort: drag.originPort,
        originDirection: drag.dir,
        originType: drag.originType,
        originAccepts: drag.originAccepts,
        originTitle: drag.originTitle,
        originPortLabel: drag.originPortLabel,
        clientX: e.clientX,
        clientY: e.clientY,
        worldPos: this.screenToWorld(e.clientX, e.clientY),
      });
    }
    this.renderWires();
  }

  _socketCenterWorld(nodeId, portName, dir) {
    const sel = `.tf-socket[data-node-id="${CSS.escape(nodeId)}"][data-port-name="${CSS.escape(portName)}"][data-port-dir="${dir}"]`;
    const el = this.nodesEl.querySelector(sel);
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return this.screenToWorld(r.left + r.width / 2, r.top + r.height / 2);
  }

  scheduleWireRender() {
    if (this._rafWires) return;
    this._rafWires = requestAnimationFrame(() => {
      this._rafWires = 0;
      this.renderWires();
    });
  }

  renderWires() {
    const svg = this.svgEl;
    svg.replaceChildren();
    const nodes = this.graph?.nodes || {};
    for (const [dstId, node] of Object.entries(nodes)) {
      const inputs = node.inputs || {};
      for (const [inPort, rawRef] of Object.entries(inputs)) {
        const refs = Array.isArray(rawRef) ? rawRef : (rawRef ? [rawRef] : []);
        for (const ref of refs) {
          const dot = ref.indexOf(".");
          if (dot <= 0) continue;
          const srcId = ref.slice(0, dot);
          const outPort = ref.slice(dot + 1);
          const p1 = this._socketCenterWorld(srcId, outPort, "out");
          const p2 = this._socketCenterWorld(dstId, inPort, "in");
          if (!p1 || !p2) continue;

          const srcNode = nodes[srcId];
          const srcSpec = srcNode ? this.getSpec(srcNode) : null;
          const outSpec = srcSpec?.outputs?.find((o) => o.name === outPort);
          const color = outSpec?.color || this.portColors[outSpec?.type] || "#64748b";

          const g = document.createElementNS("http://www.w3.org/2000/svg", "g");
          g.setAttribute("class", "tf-wire-group");

          const dStr = bezierPath(p1.x, p1.y, p2.x, p2.y);
          const hit = document.createElementNS("http://www.w3.org/2000/svg", "path");
          hit.setAttribute("class", "tf-wire-hit");
          hit.setAttribute("d", dStr);
          hit.addEventListener("click", (e) => {
            e.stopPropagation();
            this.pushUndoSnapshot();
            const ins = this.graph.nodes[dstId].inputs || {};
            const cur = ins[inPort];
            if (Array.isArray(cur)) {
              const rem = cur.filter((x) => x !== ref);
              if (rem.length) ins[inPort] = rem;
              else delete ins[inPort];
            } else {
              delete ins[inPort];
            }
            this.cb.onGraphChanged?.(this.graph, { snapshotUndo: false });
            this.renderWires();
          });

          const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
          path.setAttribute("class", "tf-wire-path");
          path.setAttribute("d", dStr);
          path.setAttribute("stroke", color);

          g.append(hit, path);
          svg.appendChild(g);
        }
      }
    }

    if (this._wireDrag) {
      const p1 = this._wireDrag.dir === "out" ? this._wireDrag.startWorld : this._wireDrag.curWorld;
      const p2 = this._wireDrag.dir === "out" ? this._wireDrag.curWorld : this._wireDrag.startWorld;
      const draft = document.createElementNS("http://www.w3.org/2000/svg", "path");
      draft.setAttribute("class", "tf-wire-draft");
      draft.setAttribute("d", bezierPath(p1.x, p1.y, p2.x, p2.y));
      svg.appendChild(draft);
    }
  }

  renderNodes() {
    this.nodesEl.replaceChildren();
    const nodes = this.graph?.nodes || {};
    const runNodes = this.run?.nodes || {};
    for (const [nodeId, nodeData] of Object.entries(nodes)) {
      const spec = this.getSpec(nodeData);
      const card = createNodeElement({
        nodeId,
        nodeData,
        spec,
        runState: runNodes[nodeId],
        progressInfo: this.progressByNode[nodeId],
        planState: this.planByNode[nodeId],
        selected: nodeId === this.selectedNodeId,
        sessionId: this.sessionId,
        catalog: this.catalog,
        onSelect: (nid) => {
          this.selectedNodeId = nid;
          this.nodesEl.querySelectorAll(".tf-node").forEach((n) => n.classList.toggle("selected", n.dataset.nodeId === nid));
          this.cb.onSelectNode?.(nid);
        },
        onParamChange: (nid, key, val) => {
          this.pushUndoSnapshot();
          this.graph.nodes[nid].params = this.graph.nodes[nid].params || {};
          this.graph.nodes[nid].params[key] = val;
          this.cb.onParamEdited?.(nid, key, val);
          if (key === "files" || key === "file") this.renderNodes();
        },
        onRunBranch: (nid) => this.cb.onRunBranch?.(nid),
        onForceNode: (nid) => this.cb.onForceNode?.(nid),
        onDeleteNode: (nid) => this.deleteNode(nid),
        onUploadFile: (file, role) => this.cb.onUploadFile?.(file, role),
        onOpenMedia: (payload) => this.cb.onOpenMedia?.(payload),
        onInsertPromptTag: (tag) => this.cb.onInsertPromptTag?.(nodeId, tag),
        onSocketPointerDown: (e, nid, portName, dir, portSpec) => this._startWireDrag(e, nid, portName, dir, portSpec),
        onHeaderPointerDown: (e, nid) => {
          const n = this.graph.nodes[nid];
          this._dragNode = {
            nodeId: nid,
            startX: e.clientX,
            startY: e.clientY,
            origX: n.xy?.[0] ?? 0,
            origY: n.xy?.[1] ?? 0,
            preDragJson: JSON.stringify(this.graph),
          };
        },
        onResizePointerDown: (e, nid) => {
          e.stopPropagation();
          const n = this.graph.nodes[nid];
          const cardEl = this.nodesEl.querySelector(`.tf-node[data-node-id="${CSS.escape(nid)}"]`);
          const curW = Math.max(240, n.size?.[0] || cardEl?.offsetWidth || 300);
          const curH = Math.max(120, n.size?.[1] || cardEl?.offsetHeight || 220);
          this._resizeDrag = {
            nodeId: nid,
            startX: e.clientX,
            startY: e.clientY,
            origW: curW,
            origH: curH,
            preDragJson: JSON.stringify(this.graph),
          };
        },
      });
      this.nodesEl.appendChild(card);
    }
    this.scheduleWireRender();
  }

  _createNodeEntry(typeId, worldPos = null) {
    if (!this.graph) return null;
    const spec = this.nodeSpecs[typeId];
    if (!spec) return null;
    const base = typeId.split(".").pop();
    let idx = 1;
    let nid = `${base}_${idx}`;
    while (this.graph.nodes[nid]) {
      idx += 1;
      nid = `${base}_${idx}`;
    }
    const r = this.wrapEl.getBoundingClientRect();
    const pos = worldPos || this.screenToWorld(r.left + r.width / 2 - 140, r.top + r.height / 2 - 100);
    this.graph.nodes[nid] = {
      type: spec.type_id,
      version: spec.version || 1,
      xy: [Math.round(pos.x / 10) * 10, Math.round(pos.y / 10) * 10],
      params: JSON.parse(JSON.stringify(spec.defaults || {})),
      inputs: {},
    };
    return { nid, spec };
  }

  addNode(typeId, worldPos = null) {
    if (!this.graph || !this.nodeSpecs[typeId]) return null;
    this.pushUndoSnapshot();
    const created = this._createNodeEntry(typeId, worldPos);
    if (!created) return null;
    this.selectedNodeId = created.nid;
    this.cb.onGraphChanged?.(this.graph, { snapshotUndo: false });
    this.cb.onSelectNode?.(created.nid);
    this.renderNodes();
    return created.nid;
  }

  addNodeAndConnect({ typeId, targetPort, worldPos, linkOrigin }) {
    if (!this.graph || !this.nodeSpecs[typeId] || !linkOrigin) return null;
    this.pushUndoSnapshot();
    const created = this._createNodeEntry(typeId, worldPos);
    if (!created) return null;
    const { nid, spec } = created;
    if (linkOrigin.originDirection === "out") {
      const inpSpec = spec.inputs?.find((p) => p.name === targetPort);
      this._connectSockets(linkOrigin.originNodeId, linkOrigin.originPort, nid, targetPort, Boolean(inpSpec?.multiple));
    } else {
      const origNodeSpec = this.graph.nodes[linkOrigin.originNodeId] ? this.getSpec(this.graph.nodes[linkOrigin.originNodeId]) : null;
      const origInSpec = origNodeSpec?.inputs?.find((p) => p.name === linkOrigin.originPort);
      this._connectSockets(nid, targetPort, linkOrigin.originNodeId, linkOrigin.originPort, Boolean(origInSpec?.multiple));
    }
    this.selectedNodeId = nid;
    this.cb.onGraphChanged?.(this.graph, { snapshotUndo: false });
    this.cb.onSelectNode?.(nid);
    this.renderNodes();
    return nid;
  }

  deleteNode(nodeId) {
    if (!this.graph?.nodes?.[nodeId]) return;
    this.pushUndoSnapshot();
    delete this.graph.nodes[nodeId];
    for (const node of Object.values(this.graph.nodes)) {
      for (const [k, raw] of Object.entries(node.inputs || {})) {
        if (Array.isArray(raw)) {
          const kept = raw.filter((ref) => !(typeof ref === "string" && ref.startsWith(`${nodeId}.`)));
          if (kept.length) node.inputs[k] = kept;
          else delete node.inputs[k];
        } else if (typeof raw === "string" && raw.startsWith(`${nodeId}.`)) {
          delete node.inputs[k];
        }
      }
    }
    if (Array.isArray(this.graph.targets)) {
      this.graph.targets = this.graph.targets.filter((t) => t !== nodeId);
    }
    if (this.selectedNodeId === nodeId) {
      this.selectedNodeId = null;
      this.cb.onSelectNode?.(null);
    }
    this.cb.onGraphChanged?.(this.graph, { snapshotUndo: false });
    this.renderNodes();
  }

  duplicateSelected() {
    const nid = this.selectedNodeId;
    if (!nid || !this.graph?.nodes?.[nid]) return null;
    const src = this.graph.nodes[nid];
    this.pushUndoSnapshot();
    const base = src.type.split(".").pop();
    let idx = 2;
    let nextId = `${base}_${idx}`;
    while (this.graph.nodes[nextId]) {
      idx += 1;
      nextId = `${base}_${idx}`;
    }
    const copy = JSON.parse(JSON.stringify(src));
    copy.xy = [(src.xy?.[0] ?? 100) + 40, (src.xy?.[1] ?? 100) + 40];
    this.graph.nodes[nextId] = copy;
    this.selectedNodeId = nextId;
    this.cb.onGraphChanged?.(this.graph, { snapshotUndo: false });
    this.cb.onSelectNode?.(nextId);
    this.renderNodes();
    return nextId;
  }
}
