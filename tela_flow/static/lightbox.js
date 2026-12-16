let closeCurrent;

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = String(text);
  return node;
}

function button(text, fn, primary = false) {
  const b = el(
    "button",
    primary ? "tf-btn tf-btn-primary tf-btn-sm" : "tf-btn tf-btn-sm",
    text
  );
  b.type = "button";
  b.addEventListener("click", fn);
  return b;
}

const clamp = (v, min, max) => Math.max(min, Math.min(max, v));
const gcd = (a, b) => b ? gcd(b, a % b) : a;
const pressed = (b, value) => b.setAttribute("aria-pressed", String(value));

// Сетка задаёт размер выреза. Координаты начала остаются целыми пикселями.
function cropSize(w, h, maxW, maxH, ratio, snap, axis = "") {
  const step = snap || 1;
  const fit = (v, max) =>
    step * clamp(Math.round(v / step), 1, Math.floor(max / step));

  if (!ratio) return [fit(w, maxW), fit(h, maxH)];

  const [a, b] = ratio;
  const limit = Math.min(maxW / a, maxH / b);

  const scale = axis === "x"
    ? w / a
    : axis === "y"
      ? h / b
      : (w * a + h * b) / (a * a + b * b);

  const k = snap
    ? fit(scale, limit)
    : Math.min(limit, Math.max(1 / Math.min(a, b), scale));

  return [
    Math.max(1, Math.round(a * k)),
    Math.max(1, Math.round(b * k))
  ];
}

function resize(r, edge, dx, dy, W, H, ratio, snap) {
  const sx = edge.includes("w") ? -1 : edge.includes("e") ? 1 : 0;
  const sy = edge.includes("n") ? -1 : edge.includes("s") ? 1 : 0;

  const anchorX = r.x + r.width * (1 - sx) / 2;
  const anchorY = r.y + r.height * (1 - sy) / 2;

  const room = (p, n, sign) =>
    sign < 0 ? p : sign > 0 ? n - p : 2 * Math.min(p, n - p);

  const [width, height] = cropSize(
    r.width + sx * dx,
    r.height + sy * dy,
    room(anchorX, W, sx),
    room(anchorY, H, sy),
    ratio,
    snap,
    !sx ? "y" : !sy ? "x" : ""
  );

  const x = Math.round(anchorX - width * (1 - sx) / 2);
  const y = Math.round(anchorY - height * (1 - sy) / 2);

  return {
    x: clamp(x, 0, W - width),
    y: clamp(y, 0, H - height),
    width,
    height
  };
}

function source(item, sessionId) {
  let src = item.url || item.src || item.preview_url;

  if (!src && sessionId && item.rel_path) {
    const parts = (sessionId + "/" + item.rel_path)
      .replaceAll("\\", "/")
      .split("/");

    if (parts.every(p => p && p !== "." && p !== "..")) {
      src = "/sessions/" + parts.map(encodeURIComponent).join("/");
    }
  }

  if (!src) return "";

  try {
    const url = new URL(src, document.baseURI);

    if (
      ["https:", "http:", "blob:"].includes(url.protocol) ||
      /^data:(image|audio|video)\//i.test(url.href)
    ) {
      return url.href;
    }
  } catch {}

  return "";
}

export function openMediaLightbox({
  item = {},
  slotIndex = 0,
  totalCount = 1,
  mediaKind = "image",
  sessionId = "",
  onCropCommit,
  onResetOriginal,
  onToast
} = {}) {
  closeCurrent?.();

  const before = document.activeElement;
  const controller = new AbortController();
  const { signal } = controller;

  const isVideo = mediaKind === "video";
  const isAudio = mediaKind === "audio";
  const isImage = !isVideo && !isAudio;

  const tag = isAudio
    ? "<Audio 1>"
    : `<${isVideo ? "Video" : "Picture"} ${slotIndex + 1}>`;

  const name = item.name || "Без имени";

  const overlay = el("div", "tf-modal-backdrop tf-lightbox-backdrop");
  const panel = el("section", "tf-modal tf-lb-window");

  panel.setAttribute("role", "dialog");
  panel.setAttribute("aria-modal", "true");
  panel.setAttribute("aria-label", `${tag} — ${name}`);

  const bar = el("header", "tf-lb-bar");
  const title = el("strong", "tf-lb-name", name);
  title.title = name;

  const dimensions = el("span", "tf-lb-dims");
  const stage = el("div", "tf-lb-stage");
  stage.tabIndex = 0;

  const note = el("div", "tf-lb-note");
  note.setAttribute("role", "alert");

  const footer = el("footer", "tf-lb-bar");
  const media = el(isImage ? "img" : isVideo ? "video" : "audio");

  const exit = button("✕", close);
  exit.setAttribute("aria-label", "Закрыть");

  bar.append(el("span", "tf-badge running", tag), title);

  if (totalCount > 1) {
    bar.append(el("span", "tf-lb-count", `${slotIndex + 1} / ${totalCount}`));
  }

  bar.append(dimensions, exit);
  panel.append(bar, stage, note, footer);
  overlay.append(panel);
  document.body.append(overlay);

  closeCurrent = close;

  function close() {
    if (signal.aborted) return;

    controller.abort();

    if (!isImage) media.pause();
    media.removeAttribute("src");
    if (!isImage) media.load();

    overlay.remove();
    closeCurrent = null;

    if (before?.isConnected) before.focus({ preventScroll: true });
  }

  function fail(message) {
    if (signal.aborted) return;
    note.textContent = message;
    onToast?.(message, true);
  }

  function showSize(w, h) {
    if (!isAudio) {
      dimensions.textContent = w && h ? `${w} × ${h}` : "— × —";
    }
  }

  showSize(item.width || item.w, item.height || item.h);

  overlay.addEventListener("click", e => {
    if (e.target === overlay) close();
  });

  window.addEventListener("keydown", e => {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopImmediatePropagation();
      close();
    } else if (e.key === "Tab") {
      const all = panel.querySelectorAll(
        "button:enabled, input:enabled, [tabindex='0'], [controls]"
      );

      const first = all[0];
      const last = all[all.length - 1];

      if (!panel.contains(e.target) || e.target === (e.shiftKey ? first : last)) {
        e.preventDefault();
        (e.shiftKey ? last : first).focus();
      }
    }
  }, { capture: true, signal });

  overlay.addEventListener("keydown", e => e.stopPropagation());

  if (isImage) {
    media.alt = name;
    media.draggable = false;

    imageEditor({
      item,
      slotIndex,
      sessionId,
      onCropCommit,
      onResetOriginal,
      panel,
      stage,
      media,
      footer,
      signal,
      showSize,
      fail,
      close,
      note
    });
  } else {
    media.controls = true;
    media.preload = "metadata";

    if (isVideo) {
      media.autoplay = media.loop = media.playsInline = true;
      media.muted = true; // Звук можно включить в плеере после автозапуска.
    }

    stage.append(media);

    const metadata = () => {
      if (isVideo) {
        showSize(
          media.videoWidth || item.width,
          media.videoHeight || item.height
        );
      }

      const seconds = Number.isFinite(media.duration)
        ? media.duration
        : Number(item.duration);

      const bytes = Number(item.size_bytes ?? item.bytes ?? item.size);

      footer.textContent = [
        isAudio ? "Аудио" : "Видео",
        item.mime_type || item.mime,
        seconds > 0 && `${seconds.toFixed(2)} с`,
        bytes > 0 && `${(bytes / 1048576).toFixed(2)} МБ`
      ].filter(Boolean).join(" · ");
    };

    media.addEventListener("loadedmetadata", metadata, { signal });
    media.addEventListener("durationchange", metadata, { signal });
    metadata();
  }

  stage.focus({ preventScroll: true });

  media.addEventListener(
    "error",
    () => fail("Не удалось загрузить файл."),
    { signal }
  );

  const url = source(item, sessionId);

  if (url) media.src = url;
  else fail("Нет доступной ссылки на файл.");

  return close;
}

function imageEditor({
  item,
  slotIndex,
  sessionId,
  onCropCommit,
  onResetOriginal,
  panel,
  stage,
  media,
  footer,
  signal,
  showSize,
  fail,
  close,
  note
}) {
  let W = 0;
  let H = 0;
  let zoom = 1;
  let left = 0;
  let top = 0;

  let fitting = true;
  let cropping = true;
  let space = false;
  let busy = false;

  let drag = null;
  let rect = null;
  let ratio = null;
  let snap = 32;
  let preferGrid = true;

  const plane = el("div", "tf-lb-plane");
  const box = el("div", "tf-lb-box");

  for (const edge of ["nw", "n", "ne", "e", "se", "s", "sw", "w"]) {
    const handle = el("span", "tf-lb-handle");

    handle.dataset.edge = edge;
    handle.style.left = edge.includes("w")
      ? "0"
      : edge.includes("e") ? "100%" : "50%";

    handle.style.top = edge.includes("n")
      ? "0"
      : edge.includes("s") ? "100%" : "50%";

    handle.style.cursor = edge + "-resize";
    box.append(handle);
  }

  plane.hidden = true;
  plane.append(media, box);
  stage.append(plane);
  stage.classList.add("tf-lb-image");

  stage.setAttribute(
    "aria-label",
    "Колесо меняет масштаб. Пробел и перетаскивание перемещают изображение."
  );

  const tools = el("div", "tf-lb-bar tf-lb-tools");
  const zoomLabel = el("span", "tf-zoom-val");

  const crop = button("✂ Кадрирование", () => setMode(!cropping));
  const pan = button("Перемещение", () => setMode(false));
  const ratios = el("div", "tf-menu-row tf-pills");

  for (const label of [
    "Свободно",
    "Исходный",
    "21:9",
    "16:9",
    "9:16",
    "4:3",
    "3:4",
    "1:1"
  ]) {
    const pill = button(label, () => {
      const d = gcd(W, H);

      ratio = label === "Свободно"
        ? null
        : label === "Исходный"
          ? [W / d, H / d]
          : label === "21:9"
            ? [7, 3]
            : label.split(":").map(Number);

      for (const b of ratios.children) pressed(b, b === pill);

      setMode(true);
      resetBox();
    });

    pressed(pill, label === "Свободно");
    ratios.append(pill);
  }

  const grid = el("input");
  grid.type = "checkbox";
  grid.checked = true;

  grid.onchange = () => {
    preferGrid = grid.checked;
    resetBox(rect);
  };

  const gridLabel = el("label", "tf-lb-grid");
  gridLabel.append(grid, el("span", "", "Привязка к 32 px"));

  tools.append(
    button("Fit", fit),
    button("100%", () => zoomAt(1)),
    button("−", () => zoomAt(zoom / 1.25)),
    zoomLabel,
    button("+", () => zoomAt(zoom * 1.25)),
    crop,
    pan,
    ratios,
    gridLabel
  );

  panel.insertBefore(tools, stage);

  const readout = el("span", "tf-lb-readout", "Загрузка…");
  const copy = button("Сохранить копию", () => commit("copy"), true);
  const replace = button("Заменить в слоте", () => commit("replace"));
  const reset = button("Вернуть оригинал", () => commit("reset"));

  footer.append(readout);

  if (item.origin_file || item.origin_input_id) footer.append(reset);

  footer.append(copy, replace);

  function actions() {
    const valid = rect &&
      rect.x >= 0 &&
      rect.y >= 0 &&
      rect.width > 0 &&
      rect.height > 0 &&
      rect.x + rect.width <= W &&
      rect.y + rect.height <= H;

    const blocked = !sessionId || !valid || busy;

    copy.disabled = replace.disabled = blocked || !cropping || !onCropCommit;
    reset.disabled = blocked || !onResetOriginal;

    for (const b of tools.querySelectorAll("button")) {
      b.disabled = busy || !rect;
    }

    grid.disabled = busy ||
      !rect ||
      W < 32 * (ratio?.[0] || 1) ||
      H < 32 * (ratio?.[1] || 1);

    gridLabel.title = !busy && rect && grid.disabled
      ? "Этот вырез не помещается в сетку 32 px"
      : "";
  }

  async function commit(mode) {
    if (mode === "reset" ? reset.disabled : copy.disabled) return;

    busy = true;
    stage.focus({ preventScroll: true });
    endDrag();
    note.textContent = "";
    actions();

    try {
      const result = mode === "reset"
        ? await onResetOriginal(slotIndex, item)
        : await onCropCommit({
            item,
            slotIndex,
            rect: { ...rect },
            snap,
            mode
          });

      if (result === false || result?.ok === false) {
        throw new Error(result?.error || "Изменения не сохранены.");
      }

      close();
    } catch (error) {
      busy = false;
      actions();
      fail(error?.message || "Не удалось изменить изображение.");
    }
  }

  function setMode(active) {
    cropping = active;
    box.hidden = !active;
    pressed(crop, active);
    pressed(pan, !active);
    actions();
  }

  function resetBox(previous) {
    const [a, b] = ratio || [1, 1];

    // Если пропорция не помещается на сетке, сохраняем выбор пользователя для следующего формата.
    grid.checked = preferGrid && W >= 32 * a && H >= 32 * b;
    snap = grid.checked ? 32 : 0;

    const [width, height] = cropSize(
      previous?.width ?? W,
      previous?.height ?? H,
      W,
      H,
      ratio,
      snap
    );

    const cx = previous ? previous.x + previous.width / 2 : W / 2;
    const cy = previous ? previous.y + previous.height / 2 : H / 2;

    rect = {
      x: clamp(Math.round(cx - width / 2), 0, W - width),
      y: clamp(Math.round(cy - height / 2), 0, H - height),
      width,
      height
    };

    actions();
    drawBox();
  }

  function drawBox() {
    const { x, y, width, height } = rect;

    Object.assign(box.style, {
      left: 100 * x / W + "%",
      top: 100 * y / H + "%",
      width: 100 * width / W + "%",
      height: 100 * height / H + "%"
    });

    const aligned = width % 32 === 0 && height % 32 === 0;

    readout.textContent = `Вырез: ${width} × ${height} px · ${x}, ${y} · ${(width * height / 1e6).toFixed(2)} MP · Сетка 32 px ${aligned ? "✓" : "⚠"}`;

    readout.classList.toggle("tf-warn", !aligned);
  }

  function paint() {
    const w = W * zoom;
    const h = H * zoom;

    const mx = Math.min(36, w / 2, stage.clientWidth / 2);
    const my = Math.min(36, h / 2, stage.clientHeight / 2);

    left = clamp(left, mx - w, stage.clientWidth - mx);
    top = clamp(top, my - h, stage.clientHeight - my);

    Object.assign(plane.style, {
      width: w + "px",
      height: h + "px",
      transform: `translate(${left}px, ${top}px)`
    });

    zoomLabel.textContent = +(zoom * 100).toFixed(1) + "%";
  }

  function fitScale() {
    return Math.min(
      Math.max(1, stage.clientWidth - 40) / W,
      Math.max(1, stage.clientHeight - 40) / H
    );
  }

  function fit() {
    if (!rect) return;

    fitting = true;
    zoom = fitScale();
    left = (stage.clientWidth - W * zoom) / 2;
    top = (stage.clientHeight - H * zoom) / 2;

    paint();
  }

  function zoomAt(
    value,
    x = stage.clientWidth / 2,
    y = stage.clientHeight / 2
  ) {
    if (!rect || drag) return;

    fitting = false;

    const next = clamp(
      value,
      Math.min(1, fitScale()) / 8,
      Math.max(16, fitScale())
    );

    left = x - (x - left) * next / zoom;
    top = y - (y - top) * next / zoom;
    zoom = next;

    paint();
  }

  stage.addEventListener("wheel", e => {
    e.preventDefault();

    const bounds = stage.getBoundingClientRect();
    const delta = e.deltaY * (e.deltaMode === 0 ? 1 : 16);

    zoomAt(
      zoom * Math.exp(-clamp(delta, -300, 300) / 500),
      e.clientX - bounds.left,
      e.clientY - bounds.top
    );
  }, { passive: false });

  function endDrag() {
    drag = null;
    stage.classList.remove("is-dragging");
  }

  stage.addEventListener("pointerdown", e => {
    if (!rect || drag || busy || (e.button !== 0 && e.button !== 1)) return;

    e.preventDefault();
    stage.focus({ preventScroll: true });

    const moving = space ||
      e.button === 1 ||
      !cropping ||
      !box.contains(e.target);

    drag = {
      id: e.pointerId,
      x: e.clientX,
      y: e.clientY,
      left,
      top,
      rect,
      mode: moving ? "pan" : e.target.dataset.edge || "move"
    };

    stage.setPointerCapture(e.pointerId);
    stage.classList.toggle("is-dragging", moving);
  });

  stage.addEventListener("pointermove", e => {
    if (!drag || e.pointerId !== drag.id) return;

    const dx = e.clientX - drag.x;
    const dy = e.clientY - drag.y;
    const r = drag.rect;

    if (drag.mode === "pan") {
      fitting = false;
      left = drag.left + dx;
      top = drag.top + dy;

      paint();
      return;
    }

    if (drag.mode === "move") {
      rect = {
        ...r,
        x: clamp(Math.round(r.x + dx / zoom), 0, W - r.width),
        y: clamp(Math.round(r.y + dy / zoom), 0, H - r.height)
      };
    } else {
      rect = resize(
        r,
        drag.mode,
        dx / zoom,
        dy / zoom,
        W,
        H,
        ratio,
        snap
      );
    }

    drawBox();
  });

  for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
    stage.addEventListener(type, e => {
      if (drag?.id === e.pointerId) endDrag();
    });
  }

  function hold(value) {
    space = value;
    stage.classList.toggle("is-space", value);
  }

  window.addEventListener("keydown", e => {
    if (e.code !== "Space") return;
    hold(true);
    if (e.target === stage) e.preventDefault();
  }, { capture: true, signal });

  window.addEventListener("keyup", e => {
    if (e.code === "Space") hold(false);
  }, { capture: true, signal });

  window.addEventListener("blur", () => {
    hold(false);
    endDrag();
  }, { signal });

  function adapt() {
    if (!rect) return;
    if (fitting) fit();
    else paint();
  }

  if (typeof ResizeObserver === "function") {
    const observer = new ResizeObserver(adapt);
    observer.observe(stage);

    signal.addEventListener("abort", () => observer.disconnect(), {
      once: true
    });
  } else {
    window.addEventListener("resize", adapt, { signal });
  }

  setMode(true);

  media.addEventListener("load", () => {
    W = media.naturalWidth;
    H = media.naturalHeight;

    if (!W || !H) return fail("Не удалось определить размеры изображения.");

    showSize(W, H);
    plane.hidden = false;

    resetBox();
    fit();
  }, { signal });
}
