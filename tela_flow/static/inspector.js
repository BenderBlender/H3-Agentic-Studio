/** Right inspector (node params + diagnostics + provenance) & Packs/Latents modals. */

import { renderWidgetControl } from "/flow/nodes.js";

const ALLOWED_SOURCES = new Set(["flow", "studio", "cli", "mcp", "agent", "mp4_import", "graph_import"]);
const ALLOWED_STATUSES = new Set(["queued", "pending", "running", "cached", "completed", "failed", "canceled", "blocked", "skipped"]);
const VALID_FEAT_STATES = new Set(["on", "off", "auto", "missing", "incompatible", "pending", "warn"]);

function safeSourceClass(val) {
  const s = String(val || "").trim();
  return ALLOWED_SOURCES.has(s) ? s : "";
}

function safeStatusClass(val) {
  const s = String(val || "").trim();
  return ALLOWED_STATUSES.has(s) ? s : "";
}

function formatMb(bytes) {
  return `${((bytes || 0) / (1024 * 1024)).toFixed(1)} МБ`;
}

export function updateParamsDiagnosticsDOM(container, planState) {
  if (!container) return;
  const diag = container.querySelector(".tf-diag-box");
  if (!diag) return;
  diag.replaceChildren();

  const features = planState?.features || [];
  const warnings = planState?.warnings || [];
  const errors = planState?.errors || [];

  if (!features.length && !warnings.length && !errors.length) {
    diag.hidden = true;
    return;
  }
  diag.hidden = false;

  const hdr = document.createElement("div");
  hdr.className = "tf-diag-hdr";
  hdr.textContent = "Системы и статус ноды";
  diag.appendChild(hdr);

  if (features.length) {
    const chips = document.createElement("div");
    chips.className = "tf-diag-chips";
    for (const f of features) {
      const chip = document.createElement("span");
      const st = VALID_FEAT_STATES.has(f.state) ? f.state : "auto";
      chip.className = `tf-feat-chip state-${st}`;
      chip.textContent = String(f.label || f.id || "");
      if (f.reason) chip.title = String(f.reason);
      chips.appendChild(chip);
    }
    diag.appendChild(chips);
    for (const f of features) {
      if (!f.reason) continue;
      const note = document.createElement("div");
      note.className = "tf-diag-note";
      note.textContent = `• ${f.label}: ${f.reason}`;
      diag.appendChild(note);
    }
  }

  for (const w of warnings) {
    const wEl = document.createElement("div");
    wEl.className = "tf-diag-warn";
    wEl.textContent = `⚠ ${w}`;
    diag.appendChild(wEl);
  }
  for (const err of errors) {
    const eEl = document.createElement("div");
    eEl.className = "tf-diag-err";
    eEl.textContent = `⛔ ${err}`;
    diag.appendChild(eEl);
  }
}

export function renderParamsInspector({
  container,
  nodeId,
  nodeData,
  spec,
  sessionId,
  catalog,
  planState,
  connectedPromptTags = [],
  advancedOpen = false,
  onToggleAdvanced,
  onParamChange,
  onUploadFile,
  onOpenMedia,
  onInsertPromptTag,
  onRunBranch,
  onForceNode,
  onDuplicateNode,
  onDeleteNode,
  sam3MaskPreview = null,
  onPreviewSam3Mask = null,
  runState = null,
}) {
  container.replaceChildren();
  if (!nodeId || !nodeData) {
    const empty = document.createElement("div");
    empty.style.color = "var(--muted)";
    empty.textContent = "Выберите любую ноду на холсте, чтобы отредактировать её параметры или запустить ветку.";
    container.appendChild(empty);
    return;
  }

  const hdr = document.createElement("div");
  const titleEl = document.createElement("div");
  titleEl.style.cssText = "font-weight:700;font-size:14px";
  titleEl.textContent = String(spec?.title || nodeData.type || "");
  const metaEl = document.createElement("div");
  metaEl.style.cssText = "font-family:var(--mono);font-size:11px;color:var(--muted)";
  metaEl.textContent = `id=${nodeId} · ${nodeData.type} v${nodeData.version || 1}`;
  hdr.append(titleEl, metaEl);
  if (spec?.description) {
    const descEl = document.createElement("div");
    descEl.style.cssText = "margin-top:4px;font-size:12px;color:#cbd5e1";
    descEl.textContent = String(spec.description);
    hdr.appendChild(descEl);
  }
  container.appendChild(hdr);

  const btnRow = document.createElement("div");
  btnRow.style.cssText = "display:flex;flex-wrap:wrap;gap:6px";
  const makeBtn = (cls, text, cb) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = cls;
    b.textContent = text;
    b.onclick = cb;
    return b;
  };
  btnRow.append(
    makeBtn("tf-btn tf-btn-primary tf-btn-sm", "▶ Запустить ветку", () => onRunBranch(nodeId)),
    makeBtn("tf-btn tf-btn-sm", "↻ Пересчитать", () => onForceNode(nodeId)),
    makeBtn("tf-btn tf-btn-sm", "Копировать", () => onDuplicateNode(nodeId)),
    makeBtn("tf-btn tf-btn-danger tf-btn-sm", "Удалить", () => onDeleteNode(nodeId))
  );
  if (nodeData.type === "h3.sam3_refine" && onPreviewSam3Mask) {
    const pvBtn = makeBtn(
      "tf-btn tf-btn-sm tf-btn-accent",
      sam3MaskPreview?.loading ? "⏳ Строю превью..." : "👁 Превью маски",
      () => onPreviewSam3Mask(nodeId)
    );
    pvBtn.disabled = Boolean(sam3MaskPreview?.loading);
    pvBtn.title = "Наложить фактическую рабочую маску (с заполнением пропусков, расширением и рамкой кропа) на исходное видео до запуска рендера";
    btnRow.appendChild(pvBtn);
  }
  container.appendChild(btnRow);

  if (nodeData.type === "input.prompt" && connectedPromptTags.length && onInsertPromptTag) {
    const tagRow = document.createElement("div");
    tagRow.className = "tf-tag-bar";
    const tLbl = document.createElement("span");
    tLbl.textContent = "Теги рефов:";
    tagRow.appendChild(tLbl);
    for (const tag of connectedPromptTags) {
      const tb = makeBtn("tf-mini-btn", tag, () => onInsertPromptTag(nodeId, tag));
      tb.title = `Добавить ${tag} в текст промта`;
      tagRow.appendChild(tb);
    }
    container.appendChild(tagRow);
  }

  const widgets = spec?.widgets || [];
  const basic = widgets.filter((w) => (w.section || "basic") === "basic");
  const adv = widgets.filter((w) => w.section === "advanced");

  for (const w of basic) {
    const val = nodeData.params?.[w.name] !== undefined ? nodeData.params[w.name] : w.default;
    container.appendChild(
      renderWidgetControl(
        w,
        val,
        (v) => onParamChange(nodeId, w.name, v),
        {
          sessionId,
          catalog,
          onUploadFile,
          onOpenMedia,
          onInsertPromptTag: (tag) => onInsertPromptTag?.(nodeId, tag),
          compact: false,
          nodeId,
        }
      )
    );
  }

  const diag = document.createElement("div");
  diag.className = "tf-diag-box";
  container.appendChild(diag);
  updateParamsDiagnosticsDOM(container, planState);

  const runMaskMp4Url = runState?.outputs?.mask_preview_mp4?.url || "";
  const runMaskJpgUrl = runState?.outputs?.mask_preview_jpg?.url || "";
  const hasRunMask = Boolean(runMaskMp4Url || runMaskJpgUrl);
  const effSam3Preview = sam3MaskPreview || (hasRunMask
    ? {
        loading: false,
        error: "",
        fromRun: true,
        data: {
          preview_mp4_url: runMaskMp4Url,
          preview_jpg_url: runMaskJpgUrl,
          warnings: [],
        },
      }
    : null);

  if (["h3.sam3_refine", "h3.mask_token_preview", "h3.subject_uncrop"].includes(nodeData.type) && effSam3Preview) {
    const box = document.createElement("div");
    box.className = "tf-mask-preview-box";
    const hdrEl = document.createElement("div");
    hdrEl.className = "tf-diag-hdr";
    hdrEl.textContent = effSam3Preview.fromRun
      ? "Рабочая маска этой генерации (из запуска)"
      : "Превью рабочей маски (на исходнике)";
    box.appendChild(hdrEl);

    if (effSam3Preview.loading) {
      const wait = document.createElement("div");
      wait.className = "tf-diag-note";
      wait.textContent = "Готовлю оверлей рабочей маски (CPU, без запуска tela.exe)...";
      box.appendChild(wait);
    } else if (effSam3Preview.error) {
      const errEl = document.createElement("div");
      errEl.className = "tf-diag-err";
      errEl.textContent = `⛔ ${effSam3Preview.error}`;
      box.appendChild(errEl);
    } else if (effSam3Preview.data) {
      const pv = effSam3Preview.data;
      const legend = document.createElement("div");
      legend.className = "tf-diag-note";
      legend.textContent = "Зелёный = маска в tela.exe · Жёлтый = мягкая вклейка · Пурпурный = 32×32 токены DiT · Голубой = кроп · Красный = обрезка! · [REV] = обратный ход";
      box.appendChild(legend);

      if (pv.preview_mp4_url) {
        const vid = document.createElement("video");
        vid.className = "tf-mask-preview-media";
        vid.src = pv.preview_mp4_url;
        vid.controls = true;
        vid.loop = true;
        vid.muted = true;
        vid.playsInline = true;
        box.appendChild(vid);
      }
      if (pv.preview_jpg_url) {
        const img = document.createElement("img");
        img.className = "tf-mask-preview-media";
        img.src = pv.preview_jpg_url;
        img.alt = "Контакт-лист рабочей маски";
        box.appendChild(img);
      }
      const links = document.createElement("div");
      links.className = "tf-mask-preview-links";
      if (pv.preview_mp4_url) {
        const a1 = document.createElement("a");
        a1.className = "tf-mini-btn";
        a1.href = pv.preview_mp4_url;
        a1.target = "_blank";
        a1.rel = "noopener";
        a1.textContent = "Открыть MP4";
        links.appendChild(a1);
      }
      if (pv.preview_jpg_url) {
        const a2 = document.createElement("a");
        a2.className = "tf-mini-btn";
        a2.href = pv.preview_jpg_url;
        a2.target = "_blank";
        a2.rel = "noopener";
        a2.textContent = "Открыть JPG";
        links.appendChild(a2);
      }
      if (pv.preview_size) {
        const sz = document.createElement("span");
        sz.className = "tf-diag-note";
        sz.textContent = `${pv.preview_size} · сегм.: ${(pv.segments || []).length}`;
        links.appendChild(sz);
      }
      box.appendChild(links);

      for (const w of pv.warnings || []) {
        const wEl = document.createElement("div");
        wEl.className = String(w).includes("MASK_CLIPPED_BY_BOX") ? "tf-diag-err" : "tf-diag-warn";
        wEl.textContent = `${String(w).includes("MASK_CLIPPED_BY_BOX") ? "⛔" : "⚠"} ${w}`;
        box.appendChild(wEl);
      }
    }
    container.appendChild(box);
  }

  if (adv.length) {
    const det = document.createElement("details");
    det.open = Boolean(advancedOpen);
    det.addEventListener("toggle", () => onToggleAdvanced?.(nodeId, det.open));
    const sum = document.createElement("summary");
    sum.style.cssText = "cursor:pointer;font-weight:600;color:var(--accent);margin:6px 0";
    sum.textContent = `Расширенные настройки (${adv.length})`;
    det.appendChild(sum);
    const body = document.createElement("div");
    body.style.cssText = "display:flex;flex-direction:column;gap:8px;padding-top:6px";
    for (const w of adv) {
      const val = nodeData.params?.[w.name] !== undefined ? nodeData.params[w.name] : w.default;
      body.appendChild(
        renderWidgetControl(
          w,
          val,
          (v) => onParamChange(nodeId, w.name, v),
          {
            sessionId,
            catalog,
            onUploadFile,
            onOpenMedia,
            onInsertPromptTag: (tag) => onInsertPromptTag?.(nodeId, tag),
            compact: false,
            nodeId,
          }
        )
      );
    }
    det.appendChild(body);
    container.appendChild(det);
  }
}

function summarizeEffective(eff) {
  if (!eff || typeof eff !== "object") return "—";
  const parts = [];
  if (eff.profile) parts.push(`профиль=${eff.profile}`);
  if (eff.draft_size) parts.push(`draft=${eff.draft_size}`);
  if (eff.output_size || eff.target_size || eff.size) parts.push(`размер=${eff.target_size || eff.output_size || eff.size}`);
  if (eff.frames) parts.push(`кадров=${eff.frames}`);
  if (eff.steps) parts.push(`шагов=${eff.steps}`);
  if (eff.seed !== undefined) parts.push(`seed=${eff.seed}`);
  if (eff.checkpoint && eff.checkpoint !== "auto") parts.push(`ckpt=${String(eff.checkpoint).split(/[\\/]/).pop()}`);
  if (eff.lora && !["auto", "none"].includes(String(eff.lora))) {
    parts.push(`lora=${String(eff.lora).split(/[\\/]/).pop()}×${eff.lora_strength ?? 1}`);
  }
  if (eff.sampler) parts.push(`sampler=${eff.sampler}`);
  if (eff.refine_steps) parts.push(`classic=${eff.refine_steps}st σ=${eff.start_sigma}`);
  return parts.join(" · ") || `${Object.keys(eff).length} параметров`;
}

function summarizeOutputs(outs) {
  if (!outs || typeof outs !== "object") return "—";
  const parts = [];
  for (const [k, v] of Object.entries(outs)) {
    if (v && typeof v === "object") {
      if (v.name) parts.push(`${k}: ${v.name}`);
      else if (v.bundle_path) parts.push(`${k}: .regenerate`);
      else parts.push(k);
    } else if (Array.isArray(v)) {
      parts.push(`${k}: ${v.length} шт.`);
    }
  }
  return parts.join(", ") || "—";
}

export function renderProvenanceInspector({ container, run, nodeId, logs }) {
  container.replaceChildren();
  if (!run) {
    const empty = document.createElement("div");
    empty.style.color = "var(--muted)";
    empty.textContent = "Запустите воркфлоу или выберите прошлый запуск (в том числе от Агента/CLI/Studio) слева, чтобы увидеть фактические параметры, модели, термоконтроль и логи.";
    container.appendChild(empty);
    return;
  }

  const runSummary = document.createElement("div");
  runSummary.className = "tf-prov-card";
  const topRow = document.createElement("div");
  topRow.style.cssText = "display:flex;justify-content:space-between;align-items:center";
  const strongId = document.createElement("strong");
  strongId.textContent = `Запуск ${run.id || ""}`;
  const stBadge = document.createElement("span");
  const stCls = safeStatusClass(run.status);
  stBadge.className = stCls ? `tf-badge ${stCls}` : "tf-badge";
  stBadge.textContent = String(run.status || "");
  topRow.append(strongId, stBadge);
  runSummary.appendChild(topRow);

  const subRow = document.createElement("div");
  subRow.style.cssText = "font-size:11px;color:var(--muted);margin-top:4px";
  subRow.appendChild(document.createTextNode("Источник: "));
  const srcBadge = document.createElement("span");
  const srcCls = safeSourceClass(run.source);
  srcBadge.className = srcCls ? `tf-badge ${srcCls}` : "tf-badge";
  srcBadge.textContent = String(run.source || "");
  subRow.appendChild(srcBadge);
  subRow.appendChild(document.createTextNode(` · Старт: ${run.started_at || "—"}`));
  runSummary.appendChild(subRow);

  if (run.error) {
    const errDiv = document.createElement("div");
    errDiv.className = "tf-badge failed";
    errDiv.style.cssText = "margin-top:6px;white-space:normal";
    errDiv.textContent = String(run.error);
    runSummary.appendChild(errDiv);
  }
  container.appendChild(runSummary);

  const nstate = nodeId ? run.nodes?.[nodeId] : null;
  if (nodeId && nstate) {
    const title = document.createElement("div");
    title.style.fontWeight = "700";
    title.textContent = `Факт выполнения ноды: ${nodeId}`;
    container.appendChild(title);

    const tms = nstate.timings_ms || {};
    const totalMs = tms.total ?? Object.values(tms).reduce((a, b) => a + (Number(b) || 0), 0);
    const therm = nstate.thermal || {};
    const thermStr = therm.start_c != null || therm.end_c != null
      ? `${therm.start_c ?? "?"}°C → ${therm.end_c ?? "?"}°C (лимит ${therm.effective_limit ?? "?"}%)`
      : (therm.enabled ? "активен" : "выкл.");

    const rows = [
      ["Статус", nstate.status || "—"],
      ["Cache Key", (nstate.cache_key || "").slice(0, 16) || "—"],
      ["Кэш", nstate.reused_from || "выполнено заново"],
      ["Воркер", nstate.launch?.worker || "—"],
      ["Время", totalMs > 0 ? `${(totalMs / 1000).toFixed(1)} с` : "—"],
      ["Термоконтроль", thermStr],
      ["Параметры", summarizeEffective(nstate.effective)],
      ["Модели", (nstate.models || []).map((m) => String(m).split(/[\\/]/).pop()).join(", ") || "—"],
      ["Выходы", summarizeOutputs(nstate.outputs)],
    ];
    if (nstate.error) rows.push(["Ошибка", nstate.error]);

    const tbl = document.createElement("table");
    tbl.className = "tf-kv-table";
    for (const [k, v] of rows) {
      const tr = document.createElement("tr");
      const td1 = document.createElement("td");
      td1.textContent = k;
      const td2 = document.createElement("td");
      td2.textContent = String(v);
      tr.append(td1, td2);
      tbl.appendChild(tr);
    }
    container.appendChild(tbl);

    const tel = nstate.telemetry;
    const telWarns = tel && typeof tel === "object"
      ? (Array.isArray(tel.warnings) ? tel.warnings : (Array.isArray(tel.warns) ? tel.warns : []))
      : [];
    if (tel && typeof tel === "object" && (Object.keys(tel.fusions || {}).length || Object.keys(tel.runtime || {}).length || telWarns.length)) {
      const perfBox = document.createElement("div");
      perfBox.className = "tf-perf-section";
      const perfHdr = document.createElement("div");
      perfHdr.className = "tf-diag-hdr";
      perfHdr.textContent = "Телеметрия движка [tela:perf]";
      perfBox.appendChild(perfHdr);

      const fusionEntries = Object.entries(tel.fusions || {});
      if (fusionEntries.length) {
        const chips = document.createElement("div");
        chips.className = "tf-perf-chips";
        for (const [k, v] of fusionEntries) {
          const vs = String(v);
          const chip = document.createElement("span");
          const isWarn = /capture_failed|fallback|branch_lora|ref_lora|group_rank/i.test(vs);
          const isOn = vs === "ON" || vs === "true";
          chip.className = `tf-kv-chip ${isOn ? "ok" : (isWarn ? "warn" : "muted")}`;
          chip.textContent = `${k}=${vs}`;
          chips.appendChild(chip);
        }
        perfBox.appendChild(chips);
      }

      const runtimeEntries = Object.entries(tel.runtime || {});
      if (runtimeEntries.length) {
        const rChips = document.createElement("div");
        rChips.className = "tf-perf-chips";
        for (const [k, v] of runtimeEntries) {
          const chip = document.createElement("span");
          const warnNum = (k === "text_evictions" || k === "heap_parks") && Number(v) > 0;
          chip.className = `tf-kv-chip ${warnNum ? "warn" : "muted"}`;
          chip.textContent = `${k}=${v}`;
          rChips.appendChild(chip);
        }
        perfBox.appendChild(rChips);
      }

      for (const w of telWarns) {
        const wd = document.createElement("div");
        wd.className = "tf-diag-warn";
        wd.textContent = String(w);
        perfBox.appendChild(wd);
      }
      container.appendChild(perfBox);
    }

    if (nstate.outputs?.mask_preview_mp4?.url || nstate.outputs?.mask_preview_jpg?.url) {
      const mBox = document.createElement("div");
      mBox.className = "tf-mask-preview-box";
      const mHdr = document.createElement("div");
      mHdr.className = "tf-diag-hdr";
      mHdr.textContent = "Рабочая маска запуска";
      mBox.appendChild(mHdr);
      if (nstate.outputs.mask_preview_mp4?.url) {
        const mv = document.createElement("video");
        mv.className = "tf-mask-preview-media";
        mv.src = nstate.outputs.mask_preview_mp4.url;
        mv.controls = true;
        mv.loop = true;
        mv.muted = true;
        mv.playsInline = true;
        mBox.appendChild(mv);
      }
      const mLinks = document.createElement("div");
      mLinks.className = "tf-mask-preview-links";
      if (nstate.outputs.mask_preview_mp4?.url) {
        const a1 = document.createElement("a");
        a1.className = "tf-mini-btn";
        a1.href = nstate.outputs.mask_preview_mp4.url;
        a1.target = "_blank";
        a1.rel = "noopener";
        a1.textContent = "Открыть MP4 маски";
        mLinks.appendChild(a1);
      }
      if (nstate.outputs.mask_preview_jpg?.url) {
        const a2 = document.createElement("a");
        a2.className = "tf-mini-btn";
        a2.href = nstate.outputs.mask_preview_jpg.url;
        a2.target = "_blank";
        a2.rel = "noopener";
        a2.textContent = "Открыть JPG маски";
        mLinks.appendChild(a2);
      }
      mBox.appendChild(mLinks);
      container.appendChild(mBox);
    }

    const rawDet = document.createElement("details");
    rawDet.style.fontSize = "11px";
    const sum = document.createElement("summary");
    sum.style.cssText = "cursor:pointer;color:var(--muted)";
    sum.textContent = "Подробные JSON метаданные (effective / outputs)";
    const pre = document.createElement("pre");
    pre.className = "tf-raw-json";
    pre.textContent = JSON.stringify(
      { effective: nstate.effective || {}, outputs: nstate.outputs || {}, argv: nstate.launch?.argv || [] },
      null,
      2
    );
    rawDet.append(sum, pre);
    container.appendChild(rawDet);
  }

  const logHdr = document.createElement("div");
  logHdr.style.fontWeight = "600";
  logHdr.textContent = nodeId ? `Лог (${nodeId})` : "Лог запуска";
  container.appendChild(logHdr);

  const logBox = document.createElement("div");
  logBox.className = "tf-log-box";
  const filtered = (logs || []).filter((ev) => !nodeId || !ev.node_id || ev.node_id === nodeId);
  logBox.textContent = filtered
    .slice(-180)
    .map((ev) => `[${ev.ts?.slice(11, 19) || ""}] ${ev.node_id ? `[${ev.node_id}] ` : ""}${ev.message || ev.event}`)
    .join("\n") || "События отсутствуют.";
  container.appendChild(logBox);
  logBox.scrollTop = logBox.scrollHeight;
}

export function renderPacksModal(bodyEl, packsData, { catalog = {}, initialTab = "engine", onToggle, onRefreshCatalog } = {}) {
  bodyEl.replaceChildren();
  const validTabs = new Set(["engine", "models", "capabilities", "packs"]);
  let activeTab = validTabs.has(initialTab) ? initialTab : (validTabs.has(bodyEl.dataset.activeTab) ? bodyEl.dataset.activeTab : "engine");
  bodyEl.dataset.activeTab = activeTab;

  const tabsRow = document.createElement("div");
  tabsRow.className = "tf-modal-tabs";
  const tabDefs = [
    ["engine", "Движок и GPU"],
    ["models", "Модели и Веса"],
    ["capabilities", "Флаги и Новинки"],
    ["packs", "Паки Нод"],
  ];
  const contentWrap = document.createElement("div");
  contentWrap.style.cssText = "display:flex;flex-direction:column;gap:10px";

  const makeSysCard = (title, lines = [], badges = []) => {
    const c = document.createElement("div");
    c.className = "tf-sys-card";
    const hdr = document.createElement("div");
    hdr.style.cssText = "display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap";
    const t = document.createElement("strong");
    t.style.fontSize = "12px";
    t.textContent = title;
    hdr.appendChild(t);
    for (const [bText, bCls] of badges) {
      const b = document.createElement("span");
      b.className = `tf-badge ${bCls || ""}`;
      b.textContent = bText;
      hdr.appendChild(b);
    }
    c.appendChild(hdr);
    for (const ln of lines) {
      if (!ln) continue;
      const d = document.createElement("div");
      d.className = "tf-sys-meta";
      d.textContent = ln;
      c.appendChild(d);
    }
    return c;
  };

  const eng = catalog?.engine || {};
  const allModels = Array.isArray(catalog?.models) ? catalog.models : [];

  const renderTabContent = () => {
    contentWrap.replaceChildren();
    bodyEl.dataset.activeTab = activeTab;
    for (const btn of tabsRow.children) {
      btn.classList.toggle("active", btn.dataset.tabId === activeTab);
    }

    if (activeTab === "engine") {
      const topBar = document.createElement("div");
      topBar.className = "tf-card";
      const infoDiv = document.createElement("div");
      const hStrong = document.createElement("strong");
      hStrong.textContent = `Tela Engine v${eng.version || "?"} (ABI ${eng.abi_version ?? "?"})`;
      const gpu = eng.gpu || {};
      const media = eng.media || {};
      const build = eng.build || {};
      const gpuLine = document.createElement("div");
      gpuLine.className = "tf-sys-meta";
      const vramStr = gpu.vram_free_mb != null || gpu.vram_total_mb != null
        ? ` · VRAM ${gpu.vram_free_mb ?? "?"} / ${gpu.vram_total_mb ?? "?"} МБ`
        : "";
      const drv = gpu.driver_version ?? build.driver_version;
      const cudaStr = build.cuda_toolkit || drv != null
        ? ` · CUDA ${build.cuda_toolkit || "?"} · Driver ${drv ?? "?"}`
        : "";
      gpuLine.textContent = `${gpu.name || "GPU"} ${vramStr}${cudaStr} · Codec Gazer: ${media.codec_gazer || eng.capabilities?.codec_gazer ? "активен" : "нет"}`;
      infoDiv.append(hStrong, gpuLine);

      const refBtn = document.createElement("button");
      refBtn.type = "button";
      refBtn.className = "tf-btn tf-btn-sm";
      refBtn.textContent = "↻ Обновить интроспекцию";
      refBtn.onclick = () => onRefreshCatalog?.(activeTab);
      topBar.append(infoDiv, refBtn);
      contentWrap.appendChild(topBar);

      const workers = eng.workers || {};
      const workerGrid = document.createElement("div");
      workerGrid.className = "tf-sys-grid";
      const workerEntries = Object.entries(workers);
      if (workerEntries.length) {
        const wLines = workerEntries.map(([k, ok]) => `${ok ? "✓" : "✕"} ${k}`);
        workerGrid.appendChild(makeSysCard("Исполняемые модули и DLL", wLines));
      }
      const roots = catalog?.roots || {};
      const rootLines = Object.entries(roots).map(([k, r]) => {
        if (typeof r === "string") return `${k}: ${r} (OK)`;
        return `${k}: ${r?.path || r || ""} (${r?.exists === false ? "нет" : "OK"})`;
      });
      if (rootLines.length) {
        workerGrid.appendChild(makeSysCard("Каталоги моделей (без жёстких ссылок)", rootLines));
      }
      if (workerGrid.childElementCount) contentWrap.appendChild(workerGrid);

      const presets = Array.isArray(eng.presets) ? eng.presets : [];
      if (presets.length) {
        const pCard = document.createElement("div");
        pCard.className = "tf-sys-card";
        const pHdr = document.createElement("strong");
        pHdr.style.fontSize = "12px";
        pHdr.textContent = `Встроенные пресеты Tela (${presets.length})`;
        const chips = document.createElement("div");
        chips.className = "tf-perf-chips";
        for (const pr of presets) {
          const ch = document.createElement("span");
          ch.className = "tf-kv-chip";
          ch.textContent = String(pr.name || pr.id || pr);
          chips.appendChild(ch);
        }
        pCard.append(pHdr, chips);
        contentWrap.appendChild(pCard);
      }
      return;
    }

    if (activeTab === "models") {
      const mTop = document.createElement("div");
      mTop.className = "tf-card";
      const mStrong = document.createElement("strong");
      mStrong.textContent = `Обнаружено моделей и адаптеров: ${allModels.filter((m) => !m.hidden).length}`;
      const mBtn = document.createElement("button");
      mBtn.type = "button";
      mBtn.className = "tf-btn tf-btn-sm";
      mBtn.textContent = "↻ Пересканировать V: и M:";
      mBtn.onclick = () => onRefreshCatalog?.(activeTab);
      mTop.append(mStrong, mBtn);
      contentWrap.appendChild(mTop);

      const groups = [
        ["Чекпоинты видео и фото", (m) => m.kind === "checkpoint" && !m.hidden],
        ["Текстовые энкодеры (Qwen3-VL)", (m) => m.kind === "text_encoder" && !m.hidden],
        ["VAE (Видео, Фото, Аудио, X2)", (m) => m.kind === "vae" && !m.hidden],
        ["LoRA, CodecOPSD, DWD, Dial, RefMod", (m) => ["lora", "dwd", "dial", "refmod"].includes(m.kind) && !m.hidden],
        ["ControlNet и Апскейлеры (SelfLift, RelayVSR, SeedVR2)", (m) => ["controlnet", "latent_upscaler", "upscaler"].includes(m.kind) && !m.hidden],
      ];
      for (const [gTitle, pred] of groups) {
        const items = allModels.filter(pred);
        const secTitle = document.createElement("div");
        secTitle.style.cssText = "font-size:12px;font-weight:700;color:#cbd5e1;margin-top:4px";
        secTitle.textContent = `${gTitle} (${items.length})`;
        contentWrap.appendChild(secTitle);
        if (!items.length) {
          const empty = document.createElement("div");
          empty.className = "tf-sys-meta";
          empty.textContent = "На диске модели этой категории пока не найдены.";
          contentWrap.appendChild(empty);
          continue;
        }
        const grid = document.createElement("div");
        grid.className = "tf-sys-grid";
        for (const m of items) {
          const badges = [];
          if (m.precision && m.precision !== "other") badges.push([String(m.precision).toUpperCase(), ""]);
          if (m.root && m.root !== "v_models") badges.push(["M:", ""]);
          badges.push([m.compatible === false && !m.special_adapter ? "несовм." : (m.special_adapter ? "адаптер" : "OK"), m.compatible === false && !m.special_adapter ? "failed" : "ok"]);
          const lines = [
            `role=${m.role || m.kind} · id=${m.id}`,
            m.reason || "",
            m.companions?.length ? `companions: ${m.companions.join(", ")}` : "",
          ];
          grid.appendChild(makeSysCard(String(m.label || m.filename || m.id), lines, badges));
        }
        contentWrap.appendChild(grid);
      }
      return;
    }

    if (activeTab === "capabilities") {
      const caps = eng.capabilities || {};
      const capGrid = document.createElement("div");
      capGrid.className = "tf-sys-grid";
      const capItems = [
        ["Сэмплеры", caps.samplers],
        ["Кэш шагов (--step-cache)", caps.step_caches],
        ["Токены референсов (--ref-tokens)", caps.ref_tokens],
        ["Кэш референсов (--ref-cache)", caps.ref_caches],
        ["Квантизация DiT", caps.dit_quants],
        ["Квантизация Attention", caps.attn_quants],
        ["Квантизация Text Encoder", caps.text_quants],
        ["VAE Encoder / Decoder", [...(caps.vae_enc_quants || []), ...(caps.vae_dec_quants || [])]],
      ];
      for (const [label, vals] of capItems) {
        if (Array.isArray(vals) && vals.length) {
          capGrid.appendChild(makeSysCard(label, [vals.join(" · ")]));
        }
      }
      contentWrap.appendChild(capGrid);

      const mapped = Array.isArray(eng.mapped_flags) ? eng.mapped_flags : [];
      const unmapped = Array.isArray(eng.unmapped_flags) ? eng.unmapped_flags : [];
      const uCard = document.createElement("div");
      uCard.className = "tf-sys-card";
      const uTitle = document.createElement("strong");
      uTitle.style.fontSize = "12px";
      uTitle.textContent = unmapped.length
        ? `Новые / непокрытые флаги Tela CLI (${unmapped.length}) — используйте через ноду «Экспертные флаги (Tela CLI)»`
        : `Все обнаруженные render-флаги Tela CLI (${mapped.length}) покрыты нодами Tela Flow`;
      uCard.appendChild(uTitle);
      if (unmapped.length) {
        const uChips = document.createElement("div");
        uChips.className = "tf-perf-chips";
        for (const fl of unmapped) {
          const ch = document.createElement("span");
          ch.className = "tf-kv-chip warn";
          ch.textContent = fl;
          uChips.appendChild(ch);
        }
        uCard.appendChild(uChips);
      }
      const mLine = document.createElement("div");
      mLine.className = "tf-sys-meta";
      mLine.textContent = `Покрытые UI-флаги (${mapped.length}): ${mapped.join(" ") || "—"}`;
      uCard.appendChild(mLine);
      contentWrap.appendChild(uCard);
      return;
    }

    // activeTab === "packs"
    const guide = document.createElement("div");
    guide.className = "tf-card";
    const gWrap = document.createElement("div");
    const gStrong = document.createElement("strong");
    gStrong.textContent = "Как подключить новую систему / убрать старую:";
    const gSub = document.createElement("div");
    gSub.style.cssText = "font-size:12px;color:var(--muted);margin-top:4px";
    gSub.appendChild(document.createTextNode("Каждый пак — отдельная папка с "));
    const c1 = document.createElement("code");
    c1.textContent = "pack.py";
    gSub.appendChild(c1);
    gSub.appendChild(document.createTextNode(" (встроенные: "));
    const c2 = document.createElement("code");
    c2.textContent = "tela_flow/packs/<имя>/pack.py";
    gSub.appendChild(c2);
    gSub.appendChild(document.createTextNode(", пользовательские: "));
    const c3 = document.createElement("code");
    c3.textContent = String(packsData.external_dir || "V:\\Tela_Models\\flow_packs");
    gSub.appendChild(c3);
    gSub.appendChild(document.createTextNode("). Добавьте папку → нажмите «Перезагрузить с диска», и новые ноды сразу появятся на холсте."));
    gWrap.append(gStrong, gSub);
    guide.appendChild(gWrap);
    contentWrap.appendChild(guide);

    for (const p of packsData.packs || []) {
      const card = document.createElement("div");
      card.className = "tf-card";
      const h = p.health || {};

      const left = document.createElement("div");
      const hdrRow = document.createElement("div");
      hdrRow.style.cssText = "display:flex;align-items:center;gap:8px;flex-wrap:wrap";
      const pName = document.createElement("strong");
      pName.textContent = String(p.name || p.pack_id || "");
      const verBadge = document.createElement("span");
      verBadge.className = "tf-badge";
      verBadge.textContent = `${p.pack_id || ""} v${p.version || ""}`;
      const srcBadge = document.createElement("span");
      srcBadge.className = "tf-badge";
      srcBadge.textContent = String(p.source || "");
      const statusBadge = document.createElement("span");
      statusBadge.className = h.ok ? "tf-badge ok" : "tf-badge failed";
      statusBadge.textContent = h.ok ? "OK" : `Проблема (${(h.missing || []).length || 1})`;
      hdrRow.append(pName, verBadge, srcBadge, statusBadge);
      left.appendChild(hdrRow);

      const descDiv = document.createElement("div");
      descDiv.style.cssText = "font-size:12px;color:var(--muted);margin-top:4px";
      descDiv.textContent = String(p.description || "");
      left.appendChild(descDiv);

      const nodesDiv = document.createElement("div");
      nodesDiv.style.cssText = "font-size:11px;font-family:var(--mono);color:#94a3b8;margin-top:4px";
      nodesDiv.textContent = `Ноды: ${(p.node_types || []).join(", ") || "—"}`;
      left.appendChild(nodesDiv);

      if (Array.isArray(h.missing) && h.missing.length) {
        const missDiv = document.createElement("div");
        missDiv.style.cssText = "font-size:11px;color:#fca5a5;margin-top:4px";
        missDiv.textContent = `Не найдено: ${h.missing.join("; ")}`;
        left.appendChild(missDiv);
      }

      const toggle = document.createElement("button");
      toggle.type = "button";
      toggle.className = `tf-btn tf-btn-sm ${p.enabled ? "tf-btn-primary" : ""}`;
      toggle.textContent = p.enabled ? "Включён" : "Выключен";
      toggle.onclick = () => onToggle?.(p.pack_id, !p.enabled);

      card.append(left, toggle);
      contentWrap.appendChild(card);
    }
  };

  for (const [id, label] of tabDefs) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "tf-modal-tab";
    b.dataset.tabId = id;
    b.textContent = label;
    b.onclick = () => {
      activeTab = id;
      renderTabContent();
    };
    tabsRow.appendChild(b);
  }

  bodyEl.append(tabsRow, contentWrap);
  renderTabContent();
}

export function renderLatentsModal(bodyEl, latents, { onPin, onDiscard, onFinish }) {
  bodyEl.replaceChildren();
  const avail = (latents || []).filter((l) => l.latent_available);
  const unpinnedBytes = avail.filter((l) => !l.pinned).reduce((acc, l) => acc + l.latent_bytes + (l.cache_bytes || 0), 0);

  const summary = document.createElement("div");
  summary.className = "tf-card";
  const sumLeft = document.createElement("div");
  const sumTitle = document.createElement("strong");
  sumTitle.textContent = "Черновые латенты текущей сессии (.regenerate)";
  const sumSub = document.createElement("div");
  sumSub.style.cssText = "font-size:12px;color:var(--muted);margin-top:4px";
  sumSub.appendChild(document.createTextNode("Удаление латента освобождает место (убирается "));
  const lc1 = document.createElement("code");
  lc1.textContent = "draft.safetensors";
  sumSub.appendChild(lc1);
  sumSub.appendChild(document.createTextNode(" + кэш .regenerate-cache). Готовые MP4, "));
  const lc2 = document.createElement("code");
  lc2.textContent = "workflow.json";
  sumSub.appendChild(lc2);
  sumSub.appendChild(document.createTextNode(" и история запусков сохраняются."));
  sumLeft.append(sumTitle, sumSub);

  const finishBtn = document.createElement("button");
  finishBtn.type = "button";
  finishBtn.className = "tf-btn tf-btn-danger tf-btn-sm";
  finishBtn.id = "btnFinishDiscardAll";
  finishBtn.disabled = unpinnedBytes === 0;
  finishBtn.textContent = `Завершить и удалить незакреплённые (${formatMb(unpinnedBytes)})`;
  finishBtn.onclick = () => onFinish(true);
  summary.append(sumLeft, finishBtn);
  bodyEl.appendChild(summary);

  if (!latents?.length) {
    const empty = document.createElement("div");
    empty.style.color = "var(--muted)";
    empty.textContent = "В этой сессии пока нет сохранённых черновых бандлов (.regenerate).";
    bodyEl.appendChild(empty);
    return;
  }

  for (const lat of latents) {
    const card = document.createElement("div");
    card.className = "tf-card";
    const left = document.createElement("div");
    const topDiv = document.createElement("div");
    const nameStrong = document.createElement("strong");
    nameStrong.textContent = String(lat.name || "");
    topDiv.appendChild(nameStrong);
    if (lat.pinned) {
      topDiv.appendChild(document.createTextNode(" "));
      const pinB = document.createElement("span");
      pinB.className = "tf-badge cached";
      pinB.textContent = "Закреплён (Pin)";
      topDiv.appendChild(pinB);
    }
    topDiv.appendChild(document.createTextNode(" "));
    const availB = document.createElement("span");
    availB.className = lat.latent_available ? "tf-badge ok" : "tf-badge";
    const cacheBytes = Number(lat.cache_bytes || 0);
    const totalBytes = Number(lat.latent_bytes || 0) + cacheBytes;
    availB.textContent = lat.latent_available
      ? `Латент ${formatMb(lat.latent_bytes)} + кэш ${formatMb(cacheBytes)} = ${formatMb(totalBytes)}`
      : `Латент удалён · кэш ${formatMb(cacheBytes)}`;
    topDiv.appendChild(availB);

    const relDiv = document.createElement("div");
    relDiv.style.cssText = "font-size:11px;font-family:var(--mono);color:var(--muted);margin-top:3px";
    relDiv.textContent = String(lat.bundle_rel || "");
    left.append(topDiv, relDiv);

    const right = document.createElement("div");
    right.style.cssText = "display:flex;gap:6px";

    const pinBtn = document.createElement("button");
    pinBtn.type = "button";
    pinBtn.className = `tf-btn tf-btn-sm ${lat.pinned ? "tf-btn-primary" : ""}`;
    pinBtn.textContent = lat.pinned ? "Открепить" : "📌 Оставить (Pin)";
    pinBtn.onclick = () => onPin(lat.artifact_id, !lat.pinned);

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "tf-btn tf-btn-danger tf-btn-sm";
    delBtn.textContent = "Удалить латент";
    delBtn.disabled = !lat.latent_available;
    delBtn.onclick = () => onDiscard(lat.artifact_id);

    right.append(pinBtn, delBtn);
    card.append(left, right);
    bodyEl.appendChild(card);
  }
}
