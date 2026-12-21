/** Declarative schema-driven DOM node renderer for Tela Flow. */

import { renderCompareWidget } from "/flow/compare.js";

const STATE_LABELS = {
  queued: "в очереди",
  pending: "ожидание",
  running: "в работе",
  cached: "из кэша",
  completed: "готово",
  failed: "ошибка",
  canceled: "отменено",
  blocked: "заблокировано",
  skipped: "пропущено",
};

const VALID_FEAT_STATES = new Set(["on", "off", "auto", "missing", "incompatible", "pending", "warn"]);

function align32(v) {
  const n = Math.round(Number(v || 0) / 32) * 32;
  return Math.max(256, Math.min(4096, n));
}

function parseWxH(raw) {
  const m = String(raw || "").trim().match(/^(\d{2,4})\s*[xX×]\s*(\d{2,4})$/);
  return m ? [parseInt(m[1], 10), parseInt(m[2], 10)] : null;
}

function sizeMetaText(valStr) {
  const parsed = parseWxH(valStr);
  if (!parsed) {
    const low = String(valStr || "").trim().toLowerCase();
    return low === "auto" ? "Авто из DraftBundle" : "Формат: Ш×В (например 1344x576)";
  }
  const [w, h] = parsed;
  const mp = ((w * h) / 1_000_000).toFixed(2);
  const ok = w >= 256 && h >= 256 && w <= 4096 && h <= 4096 && w % 32 === 0 && h % 32 === 0;
  const lw = Math.floor(w / 16);
  const lh = Math.floor(h / 16);
  return ok
    ? `${w}×${h} · ${mp} MP · Latent ${lw}×${lh} · 32px ✓`
    : `⚠ Не кратно 32 (${w}×${h}) → ${align32(w)}×${align32(h)}`;
}

function formatSliderBadge(widget, val) {
  const num = Number(val);
  if (widget.name === "lora_strength" && num < 0) return "Авто (-1)";
  return Number.isFinite(num) ? String(Number(num.toFixed(3))) : "—";
}

export function syncWidgetContainerValue(rootEl, nodeId, widgetName, value) {
  if (!rootEl) return;
  const scope = nodeId ? rootEl.querySelector(`.tf-node[data-node-id="${CSS.escape(nodeId)}"]`) : rootEl;
  if (!scope) return;
  const row = scope.querySelector(`.tf-widget-row[data-widget-name="${CSS.escape(widgetName)}"]`);
  if (!row) return;

  const ctrl = row.querySelector(`[data-widget-ctrl="${CSS.escape(widgetName)}"]`);
  if (ctrl && ctrl !== document.activeElement) {
    if (ctrl.type === "checkbox") {
      ctrl.checked = Boolean(value);
    } else if (ctrl.tagName === "SELECT") {
      const encoded = JSON.stringify(value);
      if (ctrl.value !== encoded) ctrl.value = encoded;
    } else {
      const str = String(value ?? "");
      if (ctrl.value !== str) ctrl.value = str;
    }
  }

  // Sync companion controls for slider and size_picker
  const rangeEl = row.querySelector("[data-slider-range]");
  const numEl = row.querySelector("[data-slider-num]");
  const badgeEl = row.querySelector("[data-slider-badge]");
  if (rangeEl && numEl && rangeEl !== document.activeElement && numEl !== document.activeElement) {
    const str = String(value ?? "");
    rangeEl.value = str;
    numEl.value = str;
    if (badgeEl) {
      badgeEl.textContent = row.dataset.isAutoNeg === "1" && Number(value) < 0 ? "Авто (-1)" : str;
    }
  }

  const wIn = row.querySelector("[data-size-w]");
  const hIn = row.querySelector("[data-size-h]");
  const metaEl = row.querySelector("[data-size-meta]");
  if (wIn && hIn && metaEl && wIn !== document.activeElement && hIn !== document.activeElement) {
    const p = parseWxH(value);
    if (p) {
      wIn.value = String(p[0]);
      hIn.value = String(p[1]);
    }
    metaEl.textContent = sizeMetaText(value);
  }
}

export function updateNodeFeaturesDOM(nodeEl, features = [], warnings = [], errors = []) {
  if (!nodeEl) return;
  const box = nodeEl.querySelector(".tf-node-features");
  if (!box) return;
  box.replaceChildren();

  for (const f of features || []) {
    if (!f || typeof f !== "object") continue;
    const chip = document.createElement("span");
    const st = VALID_FEAT_STATES.has(f.state) ? f.state : "auto";
    chip.className = `tf-feat-chip state-${st}`;
    chip.textContent = String(f.label || f.id || "");
    if (f.reason) chip.title = String(f.reason);
    box.appendChild(chip);
  }
  for (const w of warnings || []) {
    const chip = document.createElement("span");
    chip.className = "tf-feat-chip state-warn";
    chip.textContent = `⚠ ${String(w).slice(0, 48)}`;
    chip.title = String(w);
    box.appendChild(chip);
  }
  if (errors && errors.length) {
    const errEl = document.createElement("div");
    errEl.className = "tf-node-err-msg";
    errEl.textContent = `⛔ ${errors[0]}`;
    if (errors.length > 1) errEl.title = errors.join("\n");
    box.appendChild(errEl);
  }
  box.hidden = box.childElementCount === 0;
}

export function updateNodeProgressDOM(nodeEl, status, progressInfo) {
  if (!nodeEl) return;
  let pWrap = nodeEl.querySelector(".tf-progress-wrap");
  if (status === "running" && progressInfo) {
    if (!pWrap) {
      pWrap = document.createElement("div");
      pWrap.className = "tf-progress-wrap";
      const bar = document.createElement("div");
      bar.className = "tf-progress-bar";
      const txt = document.createElement("div");
      txt.className = "tf-progress-txt";
      pWrap.append(bar, txt);
      const preview = nodeEl.querySelector(".tf-node-preview");
      const resizeHandle = nodeEl.querySelector(".tf-resize-handle");
      nodeEl.insertBefore(pWrap, preview || resizeHandle || null);
    }
    const bar = pWrap.querySelector(".tf-progress-bar");
    const txt = pWrap.querySelector(".tf-progress-txt");
    const pct = progressInfo.steps > 0 ? Math.min(100, Math.round((progressInfo.step / progressInfo.steps) * 100)) : 35;
    if (bar) bar.style.width = `${pct}%`;
    if (txt) txt.textContent = progressInfo.message || `${progressInfo.step}/${progressInfo.steps}`;
  } else if (pWrap) {
    pWrap.remove();
  }
}

function buildCatalogModelOptions(widget, catalog) {
  const mk = widget.model_kind || "";
  const opts = [];
  if (mk === "checkpoint") {
    opts.push({ value: "auto", label: "Авто (по пресету / GPU)" });
  } else if (mk === "image_checkpoint") {
    opts.push({ value: "auto", label: "Авто (H3 Image INT4)" });
  } else if (mk === "text_encoder") {
    opts.push({ value: "auto", label: "Авто (Qwen3-VL)" });
  } else if (mk === "lora") {
    opts.push({ value: "auto", label: "Авто (по пресету)" });
    opts.push({ value: "none", label: "Выключено (без LoRA)" });
  } else if (mk === "controlnet") {
    opts.push({ value: "auto", label: "Авто (ControlNet Union 2.0 INT8)" });
  } else if (mk === "video_vae") {
    opts.push({ value: "native", label: "Native 1x (по умолчанию)" });
  } else if (mk === "x2_vae") {
    opts.push({ value: "auto", label: "Авто (X2 Detail FP16)" });
  } else if (mk === "image_vae") {
    opts.push({ value: "auto", label: "Авто (Image VAE FP16)" });
    opts.push({ value: "off", label: "Выключено" });
  } else if (mk === "audio_vae") {
    opts.push({ value: "auto", label: "Авто (Audio VAE FP32)" });
  } else if (mk === "latent_upscaler") {
    opts.push({ value: "auto", label: "Авто (SelfLift 3D)" });
  } else if (mk === "refmod" || mk === "dial" || mk === "dwd") {
    opts.push({ value: "none", label: "Выключено" });
  }

  const all = catalog?.models || [];
  const filtered = all.filter((m) => {
    if (m.hidden) return false;
    if (mk === "video_vae") return m.kind === "vae" && (m.role === "video" || m.role === "x2");
    if (mk === "x2_vae") return m.kind === "vae" && m.role === "x2";
    if (mk === "image_vae") return m.kind === "vae" && m.role === "image";
    if (mk === "audio_vae") return m.kind === "vae" && m.role === "audio";
    if (mk === "lora") return m.kind === "lora" && m.compatible !== false && m.role !== "codecopsd";
    if (mk === "checkpoint") return m.kind === "checkpoint" && m.role !== "image" && m.compatible !== false;
    if (mk === "image_checkpoint") return m.kind === "checkpoint" && m.compatible !== false;
    if (mk === "text_encoder" || mk === "latent_upscaler") return m.kind === mk && m.compatible !== false;
    return m.kind === mk;
  });
  if (mk === "image_checkpoint") {
    filtered.sort((a, b) => (a.role === "image" ? 0 : 1) - (b.role === "image" ? 0 : 1));
  }

  const nameCounts = new Map();
  for (const m of filtered) {
    const base = String(m.label || m.name || m.filename || "").trim();
    if (base) nameCounts.set(base.toLowerCase(), (nameCounts.get(base.toLowerCase()) || 0) + 1);
  }

  for (const m of filtered) {
    const baseName = String(m.label || m.name || m.filename || "").trim();
    if (!baseName) continue;
    const tags = [];
    if (m.precision && m.precision !== "other") tags.push(String(m.precision).toUpperCase());
    if (m.root && m.root !== "v_models") tags.push("M:");
    if (m.special_adapter) tags.push("адаптер");
    if (m.experimental) tags.push("экспер.");
    if (m.compatible === false) tags.push("⛔ несовм.");
    const prefix = tags.length ? `[${tags.join(" · ")}] ` : "";
    let display = baseName;
    if ((nameCounts.get(baseName.toLowerCase()) || 0) > 1 && m.rel_path) {
      const folder = String(m.rel_path).split("/").slice(-2, -1)[0];
      if (folder) display = `${baseName} (${folder})`;
    }
    opts.push({
      value: m.id,
      abs_path: m.abs_path,
      label: `${prefix}${display}`,
      disabled: m.compatible === false,
      title: m.reason || m.abs_path,
    });
  }
  return opts;
}

export function renderWidgetControl(
  widget,
  value,
  onChange,
  { sessionId, catalog, onUploadFile, onOpenMedia, onInsertPromptTag, compact = false, nodeId = "" } = {}
) {
  const row = document.createElement("div");
  row.className = "tf-widget-row";
  row.dataset.widgetName = widget.name;
  if (widget.name === "lora_strength") row.dataset.isAutoNeg = "1";
  row.addEventListener("pointerdown", (e) => e.stopPropagation());

  const lbl = document.createElement("label");
  lbl.className = "tf-widget-lbl";
  const lblTxt = document.createElement("span");
  lblTxt.textContent = widget.label || widget.name;
  lbl.appendChild(lblTxt);

  let helpBox = null;
  if (widget.help) {
    lbl.title = widget.help;
    const helpBtn = document.createElement("button");
    helpBtn.type = "button";
    helpBtn.className = "tf-mini-btn tf-ref-help-btn";
    helpBtn.textContent = "?";
    helpBtn.title = "Показать / скрыть пояснение";
    helpBtn.setAttribute("aria-expanded", "false");

    helpBox = document.createElement("div");
    helpBox.className = "tf-ref-help-box tf-widget-help-box";
    helpBox.textContent = widget.help;

    helpBtn.onclick = (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      const open = helpBox.classList.toggle("open");
      helpBtn.setAttribute("aria-expanded", String(open));
    };
    lbl.appendChild(helpBtn);
  }

  if (widget.kind === "bool") {
    const wrap = document.createElement("div");
    wrap.style.cssText = "display:flex;justify-content:space-between;align-items:center";
    const chk = document.createElement("input");
    chk.type = "checkbox";
    chk.dataset.widgetCtrl = widget.name;
    chk.checked = Boolean(value);
    chk.onchange = () => onChange(chk.checked);
    wrap.append(lbl, chk);
    row.appendChild(wrap);
    if (helpBox) row.appendChild(helpBox);
    return row;
  }

  row.appendChild(lbl);
  if (helpBox) row.appendChild(helpBox);

  if (widget.kind === "readonly_info") {
    const div = document.createElement("div");
    div.className = "tf-badge failed";
    div.style.whiteSpace = "normal";
    div.textContent = String(value ?? widget.default ?? "");
    row.appendChild(div);
    return row;
  }

  if (widget.kind === "multiline") {
    const ta = document.createElement("textarea");
    ta.className = "tf-textarea";
    ta.dataset.widgetCtrl = widget.name;
    ta.value = String(value ?? "");
    ta.placeholder = widget.placeholder || "";
    ta.rows = compact ? 3 : 5;
    ta.oninput = () => onChange(ta.value);
    row.appendChild(ta);
    return row;
  }

  if (widget.kind === "select") {
    const sel = document.createElement("select");
    sel.className = "tf-select";
    sel.dataset.widgetCtrl = widget.name;
    for (const opt of widget.options || []) {
      const o = document.createElement("option");
      o.value = JSON.stringify(opt.value);
      o.textContent = opt.label;
      if (opt.value === value) o.selected = true;
      sel.appendChild(o);
    }
    sel.onchange = () => {
      try {
        onChange(JSON.parse(sel.value));
      } catch {
        onChange(sel.value);
      }
    };
    row.appendChild(sel);
    return row;
  }

  if (widget.kind === "model_select") {
    const sel = document.createElement("select");
    sel.className = "tf-select";
    sel.dataset.widgetCtrl = widget.name;
    const opts = buildCatalogModelOptions(widget, catalog);
    const curVal = String(value ?? widget.default ?? "auto");
    let matched = false;
    for (const opt of opts) {
      const o = document.createElement("option");
      o.value = JSON.stringify(opt.value);
      o.textContent = opt.label;
      if (opt.title) o.title = opt.title;
      const isSelected =
        opt.value === curVal ||
        (opt.abs_path && opt.abs_path.toLowerCase() === curVal.toLowerCase()) ||
        (opt.abs_path && opt.abs_path.split(/[\\/]/).pop().toLowerCase() === curVal.toLowerCase());
      if (opt.disabled && !isSelected) o.disabled = true;
      if (isSelected) {
        o.selected = true;
        matched = true;
      }
      sel.appendChild(o);
    }
    if (!matched && curVal) {
      const customOpt = document.createElement("option");
      customOpt.value = JSON.stringify(curVal);
      customOpt.textContent = `Выбрано: ${curVal.split(/[\\/]/).pop()}`;
      customOpt.title = curVal;
      customOpt.selected = true;
      sel.appendChild(customOpt);
    }
    sel.onchange = () => {
      try {
        onChange(JSON.parse(sel.value));
      } catch {
        onChange(sel.value);
      }
    };
    row.appendChild(sel);
    return row;
  }

  if (widget.kind === "slider") {
    const sRow = document.createElement("div");
    sRow.className = "tf-slider-row";
    const curNum = value !== undefined && value !== null && value !== "" ? Number(value) : Number(widget.default ?? 0);

    const rng = document.createElement("input");
    rng.type = "range";
    rng.dataset.sliderRange = widget.name;
    if (widget.min !== null && widget.min !== undefined) rng.min = String(widget.min);
    if (widget.max !== null && widget.max !== undefined) rng.max = String(widget.max);
    if (widget.step !== null && widget.step !== undefined) rng.step = String(widget.step);
    rng.value = String(curNum);

    const num = document.createElement("input");
    num.type = "number";
    num.className = "tf-input tf-slider-num";
    num.dataset.sliderNum = widget.name;
    if (widget.min !== null && widget.min !== undefined) num.min = String(widget.min);
    if (widget.max !== null && widget.max !== undefined) num.max = String(widget.max);
    if (widget.step !== null && widget.step !== undefined) num.step = String(widget.step);
    num.value = String(curNum);

    const badge = document.createElement("span");
    badge.className = "tf-badge";
    badge.dataset.sliderBadge = widget.name;
    badge.textContent = formatSliderBadge(widget, curNum);

    rng.oninput = () => {
      const v = parseFloat(rng.value);
      num.value = String(v);
      badge.textContent = formatSliderBadge(widget, v);
      onChange(v);
    };
    num.onchange = () => {
      const v = parseFloat(num.value);
      if (!Number.isNaN(v)) {
        rng.value = String(v);
        badge.textContent = formatSliderBadge(widget, v);
        onChange(v);
      }
    };
    sRow.append(rng, num, badge);
    row.appendChild(sRow);
    return row;
  }

  if (widget.kind === "size_picker") {
    const wrap = document.createElement("div");
    wrap.className = "tf-size-picker";
    const curStr = String(value ?? widget.default ?? "1344x576");
    const parsed = parseWxH(curStr) || [1344, 576];

    const inputsRow = document.createElement("div");
    inputsRow.className = "tf-size-inputs";
    const wIn = document.createElement("input");
    wIn.type = "number";
    wIn.className = "tf-input";
    wIn.min = "256";
    wIn.max = "4096";
    wIn.step = "32";
    wIn.dataset.sizeW = widget.name;
    wIn.value = String(parsed[0]);
    wIn.title = "Ширина (кратно 32)";

    const sep = document.createElement("span");
    sep.textContent = "×";
    sep.style.color = "var(--muted)";

    const hIn = document.createElement("input");
    hIn.type = "number";
    hIn.className = "tf-input";
    hIn.min = "256";
    hIn.max = "4096";
    hIn.step = "32";
    hIn.dataset.sizeH = widget.name;
    hIn.value = String(parsed[1]);
    hIn.title = "Высота (кратно 32)";

    const meta = document.createElement("div");
    meta.className = "tf-size-meta";
    meta.dataset.sizeMeta = widget.name;
    meta.textContent = sizeMetaText(curStr);

    const commitDims = (nw, nh) => {
      const nextStr = `${nw}x${nh}`;
      wIn.value = String(nw);
      hIn.value = String(nh);
      meta.textContent = sizeMetaText(nextStr);
      onChange(nextStr);
    };

    const swapBtn = document.createElement("button");
    swapBtn.type = "button";
    swapBtn.className = "tf-btn tf-btn-sm";
    swapBtn.textContent = "⇄";
    swapBtn.title = "Поменять ширину и высоту местами";
    swapBtn.onclick = () => commitDims(parseInt(hIn.value || parsed[1], 10), parseInt(wIn.value || parsed[0], 10));

    const snapBtn = document.createElement("button");
    snapBtn.type = "button";
    snapBtn.className = "tf-btn tf-btn-sm";
    snapBtn.textContent = "32px";
    snapBtn.title = "Выровнять на ближайшую сетку 32 px";
    snapBtn.onclick = () => commitDims(align32(wIn.value || parsed[0]), align32(hIn.value || parsed[1]));

    const commitAligned = () => commitDims(align32(wIn.value || parsed[0]), align32(hIn.value || parsed[1]));
    wIn.onchange = commitAligned;
    hIn.onchange = commitAligned;
    wIn.onblur = () => {
      const nw = align32(wIn.value || parsed[0]);
      const nh = align32(hIn.value || parsed[1]);
      if (String(nw) !== String(wIn.value) || String(nh) !== String(hIn.value)) {
        commitDims(nw, nh);
      }
    };
    hIn.onblur = wIn.onblur;

    inputsRow.append(wIn, sep, hIn, swapBtn, snapBtn);
    if (String(widget.default) === "auto") {
      const autoBtn = document.createElement("button");
      autoBtn.type = "button";
      autoBtn.className = "tf-btn tf-btn-sm";
      autoBtn.textContent = "Авто";
      autoBtn.title = "Вернуть автоматический размер из DraftBundle";
      autoBtn.onclick = () => {
        meta.textContent = sizeMetaText("auto");
        onChange("auto");
      };
      inputsRow.appendChild(autoBtn);
    }
    wrap.append(inputsRow, meta);
    row.appendChild(wrap);
    return row;
  }

  if (widget.kind === "seed") {
    const wrap = document.createElement("div");
    wrap.className = "tf-seed-wrap";
    const inp = document.createElement("input");
    inp.className = "tf-input";
    inp.type = "text";
    inp.dataset.widgetCtrl = widget.name;
    inp.value = String(value ?? "24107");
    inp.oninput = () => onChange(inp.value.trim());
    const rnd = document.createElement("button");
    rnd.type = "button";
    rnd.className = "tf-btn tf-btn-sm";
    rnd.textContent = "🎲";
    rnd.title = "Случайный seed";
    rnd.onclick = () => {
      const next = String(Math.floor(Math.random() * 2147483646) + 1);
      inp.value = next;
      onChange(next);
    };
    wrap.append(inp, rnd);
    row.appendChild(wrap);
    return row;
  }

  if (widget.kind === "int" || widget.kind === "float") {
    const inp = document.createElement("input");
    inp.className = "tf-input";
    inp.type = "number";
    inp.dataset.widgetCtrl = widget.name;
    if (widget.min !== null && widget.min !== undefined) inp.min = String(widget.min);
    if (widget.max !== null && widget.max !== undefined) inp.max = String(widget.max);
    if (widget.step !== null && widget.step !== undefined) inp.step = String(widget.step);
    const numVal = value !== undefined && value !== null && value !== "" ? value : (widget.default ?? 0);
    inp.value = String(numVal);
    inp.onchange = () => {
      const num = widget.kind === "int" ? parseInt(inp.value, 10) : parseFloat(inp.value);
      if (!Number.isNaN(num)) onChange(num);
    };
    row.appendChild(inp);
    return row;
  }

  if (widget.kind === "file") {
    const wrap = document.createElement("div");
    wrap.style.cssText = "display:flex;gap:4px;align-items:center";
    const inp = document.createElement("input");
    inp.className = "tf-input";
    inp.type = "text";
    inp.dataset.widgetCtrl = widget.name;
    inp.value = String(value ?? "");
    inp.placeholder = widget.placeholder || "Путь или загрузка файла";
    inp.onchange = () => onChange(inp.value.trim());
    wrap.appendChild(inp);

    const curPath = String(value ?? "").trim();
    if (onOpenMedia && curPath && widget.accept !== ".regenerate") {
      const isVid = widget.media_kind === "video" || /\.(mp4|mov|mkv|webm|avi)$/i.test(curPath);
      const isAud = widget.media_kind === "audio" || /\.(wav|mp3|flac|ogg|m4a)$/i.test(curPath);
      const relMatch = curPath.replaceAll("\\", "/").match(/\/(inputs\/[^/]+)$/);
      const itemObj = {
        name: curPath.split(/[\\/]/).pop() || "media",
        abs_path: curPath,
        rel_path: relMatch ? relMatch[1] : "",
      };
      if (itemObj.rel_path) {
        const previewBtn = document.createElement("button");
        previewBtn.type = "button";
        previewBtn.className = "tf-btn tf-btn-sm";
        previewBtn.textContent = isVid || isAud ? "▶" : "🔍";
        previewBtn.title = isVid ? "Открыть видео" : isAud ? "Слушать <Audio 1>" : "Увеличить и кадрировать";
        previewBtn.onclick = () => onOpenMedia({
          item: itemObj,
          slotIndex: 0,
          totalCount: 1,
          mediaKind: isVid ? "video" : isAud ? "audio" : "image",
          widget,
          nodeId,
        });
        wrap.appendChild(previewBtn);
      }
      if (isAud && onInsertPromptTag) {
        const tagBtn = document.createElement("button");
        tagBtn.type = "button";
        tagBtn.className = "tf-btn tf-btn-sm";
        tagBtn.textContent = "⧉";
        tagBtn.title = "Вставить тег <Audio 1> в подключённый промт";
        tagBtn.onclick = () => onInsertPromptTag("<Audio 1>");
        wrap.appendChild(tagBtn);
      }
    }

    const role = widget.upload_role !== undefined ? widget.upload_role : "ref";
    if (onUploadFile && role !== "" && widget.accept !== ".regenerate") {
      const up = document.createElement("input");
      up.type = "file";
      if (widget.accept) up.accept = widget.accept;
      up.hidden = true;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "tf-btn tf-btn-sm";
      btn.textContent = "📁";
      btn.title = "Загрузить файл в inputs/";
      btn.onclick = () => up.click();
      up.onchange = async () => {
        const f = up.files?.[0];
        if (!f) return;
        const saved = await onUploadFile(f, role);
        if (saved) {
          inp.value = saved.abs_path;
          onChange(saved.abs_path);
        }
      };
      wrap.append(up, btn);
    }
    row.appendChild(wrap);
    return row;
  }

  if (widget.kind === "file_list") {
    const items = Array.isArray(value) ? [...value] : [];
    const mKind = widget.media_kind === "video" ? "video" : "image";
    const maxItems = Number(widget.max_items || (mKind === "video" ? 16 : 9));
    const role = widget.upload_role || (mKind === "video" ? "video" : "ref");

    const btnRow = document.createElement("div");
    btnRow.style.cssText = "display:flex;justify-content:space-between;align-items:center;gap:6px";

    const up = document.createElement("input");
    up.type = "file";
    up.multiple = true;
    if (widget.accept) up.accept = widget.accept;
    up.hidden = true;
    up.onchange = async () => {
      if (!onUploadFile || !up.files?.length) return;
      const next = [...items];
      for (const f of up.files) {
        if (maxItems > 0 && next.length >= maxItems) break;
        const saved = await onUploadFile(f, role);
        if (saved) next.push(saved);
      }
      onChange(next);
    };

    const addBtn = document.createElement("button");
    addBtn.type = "button";
    addBtn.className = "tf-btn tf-btn-sm";
    addBtn.textContent = `+ Добавить (${items.length}/${maxItems})`;
    addBtn.disabled = maxItems > 0 && items.length >= maxItems;
    addBtn.onclick = () => up.click();

    const hintSpan = document.createElement("span");
    hintSpan.style.cssText = "font-size:10px;color:var(--muted)";
    hintSpan.textContent = mKind === "video" ? "<Video N>" : "<Picture N>";
    btnRow.append(addBtn, hintSpan, up);
    row.appendChild(btnRow);

    const grid = document.createElement("div");
    grid.className = "tf-ref-grid";
    items.forEach((rawIt, idx) => {
      const it = typeof rawIt === "string"
        ? { name: rawIt.split(/[\\/]/).pop() || rawIt, abs_path: rawIt }
        : { ...rawIt };
      const tagText = mKind === "video" ? `<Video ${idx + 1}>` : `<Picture ${idx + 1}>`;
      const dims = it.width && it.height ? `${it.width}×${it.height}` : "";

      const card = document.createElement("div");
      card.className = `tf-ref-card${it.prompt_only ? " is-prompt-only" : ""}`;
      card.title = `${tagText} · ${it.name || it.rel_path || ""}${dims ? ` (${dims})` : ""}`;

      const topBadge = document.createElement("div");
      topBadge.className = "tf-ref-top";
      const numBtn = document.createElement("button");
      numBtn.type = "button";
      numBtn.className = "tf-ref-num";
      numBtn.textContent = tagText;
      numBtn.title = `Вставить / скопировать ${tagText}`;
      numBtn.onclick = () => onInsertPromptTag?.(tagText);

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "tf-ref-del";
      delBtn.textContent = "✕";
      delBtn.title = "Удалить референс";
      delBtn.onclick = () => onChange(items.filter((_, j) => j !== idx));
      topBadge.append(numBtn, delBtn);
      card.appendChild(topBadge);

      const mediaBox = document.createElement("div");
      mediaBox.className = "tf-ref-media";
      const url = it.url || (sessionId && it.rel_path ? `/sessions/${sessionId}/${it.rel_path}` : "");
      if (url && mKind === "image") {
        const img = document.createElement("img");
        img.src = url;
        img.loading = "lazy";
        mediaBox.appendChild(img);
      } else {
        const txt = document.createElement("div");
        txt.className = "tf-ref-fallback";
        txt.textContent = (it.name || `#${idx + 1}`).slice(0, 18);
        mediaBox.appendChild(txt);
      }
      if (onOpenMedia) {
        mediaBox.style.cursor = "zoom-in";
        mediaBox.onclick = () => onOpenMedia({
          item: it,
          slotIndex: idx,
          totalCount: items.length,
          mediaKind: mKind,
          widget,
          nodeId,
        });
      }
      card.appendChild(mediaBox);

      const foot = document.createElement("div");
      foot.className = "tf-ref-actions";

      if (idx > 0) {
        const leftB = document.createElement("button");
        leftB.type = "button";
        leftB.className = "tf-mini-btn";
        leftB.textContent = "←";
        leftB.title = "Сдвинуть раньше";
        leftB.onclick = () => {
          const next = [...items];
          [next[idx - 1], next[idx]] = [next[idx], next[idx - 1]];
          onChange(next);
        };
        foot.appendChild(leftB);
      }
      if (idx < items.length - 1) {
        const rightB = document.createElement("button");
        rightB.type = "button";
        rightB.className = "tf-mini-btn";
        rightB.textContent = "→";
        rightB.title = "Сдвинуть позже";
        rightB.onclick = () => {
          const next = [...items];
          [next[idx], next[idx + 1]] = [next[idx + 1], next[idx]];
          onChange(next);
        };
        foot.appendChild(rightB);
      }
      if (onOpenMedia) {
        const zoomB = document.createElement("button");
        zoomB.type = "button";
        zoomB.className = "tf-mini-btn";
        zoomB.textContent = mKind === "image" ? "✂" : "▶";
        zoomB.title = mKind === "image" ? "Увеличить и кадрировать" : "Просмотр видео";
        zoomB.onclick = () => onOpenMedia({
          item: it,
          slotIndex: idx,
          totalCount: items.length,
          mediaKind: mKind,
          widget,
          nodeId,
        });
        foot.appendChild(zoomB);
      }
      if (widget.allow_prompt_only) {
        const poB = document.createElement("button");
        poB.type = "button";
        poB.className = `tf-mini-btn tf-ref-prompt-btn${it.prompt_only ? " active" : ""}`;
        poB.textContent = "T";
        poB.title = ":prompt (передать только текстовым якорем без VAE)";
        poB.onclick = () => {
          const next = [...items];
          const obj = typeof next[idx] === "string" ? { abs_path: next[idx], name: next[idx].split(/[\\/]/).pop() } : { ...next[idx] };
          obj.prompt_only = !obj.prompt_only;
          next[idx] = obj;
          onChange(next);
        };
        foot.appendChild(poB);
      }

      if (widget.allow_ref_size) {
        const sizeRow = document.createElement("div");
        sizeRow.className = "tf-ref-size-row";
        const sel = document.createElement("select");
        sel.className = "tf-ref-size-sel";
        sel.title = "Режим разрешения этого референса (--ref)";
        const opts = [
          ["auto", "Авто (нода)"],
          ["comfy_max", ":max (ориг.)"],
          ["comfy_match", ":match (кадр)"],
          ["h3_1_5mp", "1.5 MP"],
          ["hd_2mp", "2.0 MP"],
          ["tela_eco", "Eco (0.5 MP)"],
        ];
        const curSize = String(it.ref_size || "auto");
        for (const [val, lbl] of opts) {
          const o = document.createElement("option");
          o.value = val;
          o.textContent = lbl;
          if (val === curSize) o.selected = true;
          sel.appendChild(o);
        }
        sel.onchange = () => {
          const next = [...items];
          const obj = typeof next[idx] === "string" ? { abs_path: next[idx], name: next[idx].split(/[\\/]/).pop() } : { ...next[idx] };
          obj.ref_size = sel.value;
          next[idx] = obj;
          onChange(next);
        };
        sizeRow.appendChild(sel);

        const helpB = document.createElement("button");
        helpB.type = "button";
        helpB.className = "tf-mini-btn tf-ref-help-btn";
        helpB.textContent = "?";
        helpB.title =
          "Режимы размера референса:\n" +
          "• Авто (нода) — берёт общий режим из ноды генерации.\n" +
          "• :max — оригинал без сжатия (короткая сторона ≤ 2048 px). Лучше для лиц и мелких деталей.\n" +
          "• :match — подгоняет площадь под размер кадра (без апскейла).\n" +
          "• 1.5 MP / 2.0 MP — фиксированная площадь в мегапикселях.\n" +
          "• Eco — экономный режим (0.5 MP при ≥3 рефах, иначе 0.92 MP).\n" +
          "• T (:prompt) — передать только в энкодер Qwen3-VL без VAE.";
        helpB.onclick = (ev) => {
          ev.stopPropagation();
          const box = row.querySelector(".tf-ref-help-box");
          if (box) box.classList.toggle("open");
        };
        sizeRow.appendChild(helpB);
        card.appendChild(sizeRow);
      }

      if (dims) {
        const dimEl = document.createElement("span");
        dimEl.className = "tf-ref-dims";
        dimEl.textContent = dims;
        foot.appendChild(dimEl);
      }

      card.appendChild(foot);
      grid.appendChild(card);
    });
    row.appendChild(grid);
    if (widget.allow_ref_size) {
      const helpBox = document.createElement("div");
      helpBox.className = "tf-ref-help-box";
      helpBox.innerHTML =
        "<strong>Режимы референса:</strong><br>" +
        "• <code>Авто</code> — общий режим ноды генерации.<br>" +
        "• <code>:max</code> — без сжатия (короткая сторона ≤ 2048 px), идеально для лиц.<br>" +
        "• <code>:match</code> — площадь под размер кадра.<br>" +
        "• <code>1.5 MP / 2.0 MP</code> — фиксированная площадь.<br>" +
        "• <code>Eco</code> — 0.5 MP (при ≥3 рефах) или 0.92 MP.<br>" +
        "• <code>T (:prompt)</code> — только текстовый якорь Qwen3-VL без VAE.";
      row.appendChild(helpBox);
    }
    return row;
  }

  const inp = document.createElement("input");
  inp.className = "tf-input";
  inp.type = "text";
  inp.dataset.widgetCtrl = widget.name;
  inp.value = String(value ?? "");
  inp.placeholder = widget.placeholder || "";
  inp.oninput = () => onChange(inp.value);
  row.appendChild(inp);
  return row;
}

export function createNodeElement({
  nodeId,
  nodeData,
  spec,
  runState,
  progressInfo,
  planState,
  selected,
  sessionId,
  catalog,
  onSelect,
  onParamChange,
  onRunBranch,
  onForceNode,
  onDeleteNode,
  onUploadFile,
  onOpenMedia,
  onInsertPromptTag,
  onSocketPointerDown,
  onHeaderPointerDown,
  onResizePointerDown,
}) {
  const el = document.createElement("div");
  const status = runState?.status || "pending";
  el.className = `tf-node state-${status}${selected ? " selected" : ""}${spec && !spec.available ? " unavailable" : ""}`;
  el.dataset.nodeId = nodeId;
  el.style.left = `${nodeData.xy?.[0] ?? 80}px`;
  el.style.top = `${nodeData.xy?.[1] ?? 80}px`;
  if (Array.isArray(nodeData.size) && nodeData.size.length === 2) {
    el.style.width = `${Math.max(240, Number(nodeData.size[0]) || 300)}px`;
    el.style.minHeight = `${Math.max(120, Number(nodeData.size[1]) || 180)}px`;
  }
  el.addEventListener("pointerdown", () => onSelect(nodeId));

  // Header
  const hdr = document.createElement("div");
  hdr.className = "tf-node-hdr";
  hdr.style.background = spec?.color || "#334155";
  hdr.addEventListener("pointerdown", (e) => {
    if (e.target.closest("button")) return;
    onHeaderPointerDown(e, nodeId);
  });

  const title = document.createElement("div");
  title.className = "tf-node-title";
  title.textContent = spec?.title || nodeData.type;
  title.title = `${nodeId} (${nodeData.type})`;

  const actions = document.createElement("div");
  actions.className = "tf-node-actions";

  if (runState?.status && runState.status !== "pending") {
    const b = document.createElement("span");
    b.className = `tf-badge ${runState.status}`;
    b.textContent = STATE_LABELS[runState.status] || runState.status;
    actions.appendChild(b);
  }

  const runBtn = document.createElement("button");
  runBtn.type = "button";
  runBtn.className = "tf-icon-btn";
  runBtn.textContent = "▶";
  runBtn.title = "Запустить только до этого блока (ветку)";
  runBtn.onclick = (e) => { e.stopPropagation(); onRunBranch(nodeId); };

  const forceBtn = document.createElement("button");
  forceBtn.type = "button";
  forceBtn.className = "tf-icon-btn";
  forceBtn.textContent = "↻";
  forceBtn.title = "Принудительно пересчитать с этого блока";
  forceBtn.onclick = (e) => { e.stopPropagation(); onForceNode(nodeId); };

  const delBtn = document.createElement("button");
  delBtn.type = "button";
  delBtn.className = "tf-icon-btn";
  delBtn.textContent = "✕";
  delBtn.title = "Удалить блок";
  delBtn.onclick = (e) => { e.stopPropagation(); onDeleteNode(nodeId); };

  actions.append(runBtn, forceBtn, delBtn);
  hdr.append(title, actions);
  el.appendChild(hdr);

  // Ports
  const portsRow = document.createElement("div");
  portsRow.className = "tf-ports-row";
  const inCol = document.createElement("div");
  inCol.className = "tf-ports-col inputs";
  const outCol = document.createElement("div");
  outCol.className = "tf-ports-col outputs";

  for (const p of spec?.inputs || []) {
    const portEl = document.createElement("div");
    portEl.className = "tf-port in";
    const sock = document.createElement("div");
    sock.className = "tf-socket";
    sock.style.background = p.color;
    sock.dataset.nodeId = nodeId;
    sock.dataset.portName = p.name;
    sock.dataset.portDir = "in";
    sock.dataset.portType = p.type;
    sock.dataset.multiple = p.multiple ? "1" : "0";
    sock.dataset.accepts = (p.accepts || []).join(",");
    sock.title = `${p.label} (${p.type})`;
    sock.addEventListener("pointerdown", (e) => onSocketPointerDown(e, nodeId, p.name, "in", p));
    const lbl = document.createElement("span");
    lbl.textContent = p.label + (p.required ? " *" : "");
    portEl.append(sock, lbl);
    inCol.appendChild(portEl);
  }

  for (const p of spec?.outputs || []) {
    const portEl = document.createElement("div");
    portEl.className = "tf-port out";
    const sock = document.createElement("div");
    sock.className = "tf-socket";
    sock.style.background = p.color;
    sock.dataset.nodeId = nodeId;
    sock.dataset.portName = p.name;
    sock.dataset.portDir = "out";
    sock.dataset.portType = p.type;
    sock.title = `${p.label} (${p.type})`;
    sock.addEventListener("pointerdown", (e) => onSocketPointerDown(e, nodeId, p.name, "out", p));
    const lbl = document.createElement("span");
    lbl.textContent = p.label;
    portEl.append(sock, lbl);
    outCol.appendChild(portEl);
  }

  portsRow.append(inCol, outCol);
  el.appendChild(portsRow);

  // Live feature/diagnostic chips container
  const featBox = document.createElement("div");
  featBox.className = "tf-node-features";
  el.appendChild(featBox);
  updateNodeFeaturesDOM(el, planState?.features, planState?.warnings, planState?.errors);

  // Basic widgets on card
  const basicWidgets = (spec?.widgets || []).filter((w) => (w.section || "basic") === "basic");
  if (basicWidgets.length) {
    const wBox = document.createElement("div");
    wBox.className = "tf-node-widgets";
    for (const w of basicWidgets) {
      const val = nodeData.params?.[w.name] !== undefined ? nodeData.params[w.name] : w.default;
      wBox.appendChild(
        renderWidgetControl(
          w,
          val,
          (newVal) => onParamChange(nodeId, w.name, newVal),
          { sessionId, catalog, onUploadFile, onOpenMedia, onInsertPromptTag, compact: true, nodeId }
        )
      );
    }
    el.appendChild(wBox);
  }

  // Live progress bar
  updateNodeProgressDOM(el, status, progressInfo);

  // Lazy inline media preview
  const outputs = runState?.outputs || {};
  const vidOut = outputs.video || outputs.media;
  const bundleOut = outputs.bundle;
  const cmpData = nodeData.type === "media.compare" ? outputs.video : null;

  if (cmpData && cmpData.a?.url && cmpData.b?.url) {
    const pbox = document.createElement("div");
    pbox.className = "tf-node-preview";
    renderCompareWidget(pbox, cmpData);
    el.appendChild(pbox);
  } else {
    const previewUrl = vidOut?.url || bundleOut?.draft_url || "";
    const maskPreviewUrl = outputs.mask_preview_mp4?.url || "";
    if (previewUrl && previewUrl.toLowerCase().endsWith(".mp4")) {
      const pbox = document.createElement("div");
      pbox.className = "tf-node-preview";
      pbox.addEventListener("pointerdown", (e) => e.stopPropagation());
      const vid = document.createElement("video");
      vid.controls = true;
      vid.preload = "metadata";
      vid.src = previewUrl;
      if (maskPreviewUrl) {
        const tabs = document.createElement("div");
        tabs.className = "tf-preview-tabs";
        const btnVid = document.createElement("button");
        btnVid.type = "button";
        btnVid.className = "tf-mini-btn active";
        btnVid.textContent = "Видео";
        const btnMask = document.createElement("button");
        btnMask.type = "button";
        btnMask.className = "tf-mini-btn";
        btnMask.textContent = "Маска";
        btnMask.title = "Показать рабочую маску, использованную в этой генерации";
        const extMask = document.createElement("a");
        extMask.className = "tf-mini-btn";
        extMask.href = maskPreviewUrl;
        extMask.target = "_blank";
        extMask.rel = "noopener";
        extMask.textContent = "↗ MP4";
        extMask.title = "Открыть видео рабочей маски в новой вкладке";
        const switchSrc = (useMask) => {
          btnVid.classList.toggle("active", !useMask);
          btnMask.classList.toggle("active", useMask);
          const nextSrc = useMask ? maskPreviewUrl : previewUrl;
          if (vid.getAttribute("src") !== nextSrc) {
            vid.src = nextSrc;
            vid.load();
          }
        };
        btnVid.onclick = () => switchSrc(false);
        btnMask.onclick = () => switchSrc(true);
        tabs.append(btnVid, btnMask, extMask);
        pbox.appendChild(tabs);
      }
      pbox.appendChild(vid);
      el.appendChild(pbox);
    } else if (previewUrl && /\.(png|jpe?g|webp)$/i.test(previewUrl)) {
      const pbox = document.createElement("div");
      pbox.className = "tf-node-preview";
      const img = document.createElement("img");
      img.loading = "lazy";
      img.src = previewUrl;
      pbox.appendChild(img);
      el.appendChild(pbox);
    }
  }

  // Resize handle
  const resizer = document.createElement("div");
  resizer.className = "tf-resize-handle";
  resizer.title = "Потяните, чтобы изменить размер блока";
  resizer.addEventListener("pointerdown", (e) => onResizePointerDown?.(e, nodeId));
  el.appendChild(resizer);

  return el;
}
