/** Synchronized A/B video comparison widget (split curtain + side-by-side). */

export function renderCompareWidget(container, compareData) {
  container.innerHTML = "";
  const aUrl = compareData?.a?.url || "";
  const bUrl = compareData?.b?.url || "";
  if (!aUrl || !bUrl) {
    if (compareData?.url) {
      const vid = document.createElement("video");
      vid.controls = true;
      vid.preload = "metadata";
      vid.src = compareData.url;
      container.appendChild(vid);
    }
    return;
  }

  let mode = compareData.layout === "hstack" ? "side" : "split";
  let splitPct = 50;

  const box = document.createElement("div");
  box.className = "tf-compare-box";

  const stage = document.createElement("div");
  stage.className = `tf-compare-stage ${mode}`;

  const vidA = document.createElement("video");
  vidA.src = aUrl;
  vidA.preload = "metadata";
  vidA.playsInline = true;
  vidA.className = "vid-a";

  const vidB = document.createElement("video");
  vidB.src = bUrl;
  vidB.preload = "metadata";
  vidB.playsInline = true;
  vidB.muted = true;
  vidB.className = "vid-b";

  const divider = document.createElement("div");
  divider.className = "tf-compare-line";

  const applySplit = () => {
    stage.className = `tf-compare-stage ${mode}`;
    if (mode === "split") {
      vidB.style.clipPath = `inset(0 0 0 ${splitPct}%)`;
      divider.style.left = `${splitPct}%`;
      divider.classList.remove("hidden");
    } else {
      vidB.style.clipPath = "";
      divider.classList.add("hidden");
    }
  };

  stage.append(vidA, vidB, divider);

  let dragging = false;
  const updateFromClientX = (clientX) => {
    const rect = stage.getBoundingClientRect();
    splitPct = Math.max(2, Math.min(98, ((clientX - rect.left) / Math.max(1, rect.width)) * 100));
    applySplit();
  };
  stage.addEventListener("pointerdown", (e) => {
    if (mode !== "split") return;
    e.stopPropagation();
    dragging = true;
    updateFromClientX(e.clientX);
  });
  window.addEventListener("pointermove", (e) => {
    if (dragging) updateFromClientX(e.clientX);
  });
  window.addEventListener("pointerup", () => { dragging = false; });

  const ctrl = document.createElement("div");
  ctrl.className = "tf-compare-ctrl";
  ctrl.addEventListener("pointerdown", (e) => e.stopPropagation());

  const playBtn = document.createElement("button");
  playBtn.type = "button";
  playBtn.className = "tf-btn tf-btn-sm";
  playBtn.textContent = "▶ / ❚❚";
  playBtn.onclick = () => {
    if (vidA.paused) {
      vidB.currentTime = vidA.currentTime;
      vidA.play().catch(() => {});
      vidB.play().catch(() => {});
    } else {
      vidA.pause();
      vidB.pause();
    }
  };

  const seek = document.createElement("input");
  seek.type = "range";
  seek.min = "0";
  seek.max = "1000";
  seek.value = "0";
  seek.oninput = () => {
    if (vidA.duration) {
      const t = (Number(seek.value) / 1000) * vidA.duration;
      vidA.currentTime = t;
      vidB.currentTime = t;
    }
  };
  vidA.addEventListener("timeupdate", () => {
    if (vidA.duration) {
      seek.value = String(Math.round((vidA.currentTime / vidA.duration) * 1000));
      if (Math.abs(vidA.currentTime - vidB.currentTime) > 0.12) {
        vidB.currentTime = vidA.currentTime;
      }
    }
  });

  const modeBtn = document.createElement("button");
  modeBtn.type = "button";
  modeBtn.className = "tf-btn tf-btn-sm";
  modeBtn.textContent = mode === "split" ? "Рядом" : "Шторка";
  modeBtn.onclick = () => {
    mode = mode === "split" ? "side" : "split";
    modeBtn.textContent = mode === "split" ? "Рядом" : "Шторка";
    applySplit();
  };

  ctrl.append(playBtn, seek, modeBtn);
  box.append(stage, ctrl);
  container.appendChild(box);
  applySplit();
}
