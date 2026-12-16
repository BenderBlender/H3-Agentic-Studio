/** Left sidebar renderer: date-grouped sessions and agent/CLI/Studio/Flow run history. */

const ALLOWED_SOURCES = new Set(["flow", "studio", "cli", "mcp", "agent", "mp4_import", "graph_import"]);
const ALLOWED_STATUSES = new Set(["queued", "pending", "running", "cached", "completed", "failed", "canceled", "blocked", "skipped"]);

function safeSourceClass(val) {
  const s = String(val || "").trim();
  return ALLOWED_SOURCES.has(s) ? s : "";
}

function safeStatusClass(val) {
  const s = String(val || "").trim();
  return ALLOWED_STATUSES.has(s) ? s : "";
}

export function renderSessionsTree(container, days, activeSessionId, onSelectSession) {
  container.replaceChildren();
  if (!days || !days.length) {
    const empty = document.createElement("div");
    empty.style.cssText = "color:var(--muted);padding:8px";
    empty.textContent = "Сессий пока нет. Создайте новую сессию или запустите генерацию.";
    container.appendChild(empty);
    return;
  }

  for (const dayGroup of days) {
    const grp = document.createElement("div");
    grp.className = "tf-day-group";
    const hdr = document.createElement("div");
    hdr.className = "tf-day-title";
    hdr.textContent = `📅 ${dayGroup.date || ""}`;
    grp.appendChild(hdr);

    for (const s of dayGroup.sessions || []) {
      const item = document.createElement("div");
      item.className = `tf-session-item${s.session_id === activeSessionId ? " active" : ""}`;
      item.onclick = () => onSelectSession(s.session_id);

      const num = String(s.seq || 0).padStart(3, "0");
      const top = document.createElement("div");
      top.className = "tf-item-top";

      const titleSpan = document.createElement("span");
      titleSpan.textContent = `#${num} ${s.title || s.slug || ""}`;
      const srcBadge = document.createElement("span");
      const srcCls = safeSourceClass(s.source);
      srcBadge.className = srcCls ? `tf-badge ${srcCls}` : "tf-badge";
      srcBadge.textContent = String(s.source || "");
      top.append(titleSpan, srcBadge);

      const sub = document.createElement("div");
      sub.className = "tf-item-sub";
      const runSpan = document.createElement("span");
      runSpan.textContent = `запусков: ${Number(s.run_count || 0)}`;
      const latWrap = document.createElement("span");
      if ((s.latents_count || 0) > 0) {
        const latBadge = document.createElement("span");
        latBadge.className = "tf-badge cached";
        latBadge.title = "Сохранённые черновые латенты";
        latBadge.textContent = `${Number(s.latents_count)} лат.`;
        latWrap.appendChild(latBadge);
      }
      sub.append(runSpan, latWrap);

      item.append(top, sub);
      grp.appendChild(item);
    }
    container.appendChild(grp);
  }
}

export function renderRunsList(container, runs, activeRunId, onSelectRun) {
  container.replaceChildren();
  if (!runs || !runs.length) {
    const empty = document.createElement("div");
    empty.style.cssText = "color:var(--muted);padding:8px";
    empty.textContent = "Запусков пока нет.";
    container.appendChild(empty);
    return;
  }

  for (const r of runs) {
    const item = document.createElement("div");
    item.className = `tf-run-item${r.id === activeRunId ? " active" : ""}`;
    item.onclick = () => onSelectRun(r.id, r.session_id);
    const shortTime = String(r.started_at || "").replace("T", " ").slice(5, 19);

    const top = document.createElement("div");
    top.className = "tf-item-top";
    const idSpan = document.createElement("span");
    idSpan.style.cssText = "font-family:var(--mono);font-size:11px";
    idSpan.textContent = String(r.id || "");
    const stBadge = document.createElement("span");
    const stCls = safeStatusClass(r.status);
    stBadge.className = stCls ? `tf-badge ${stCls}` : "tf-badge";
    stBadge.textContent = String(r.status || "");
    top.append(idSpan, stBadge);

    const sub = document.createElement("div");
    sub.className = "tf-item-sub";
    const leftSub = document.createElement("span");
    const srcBadge = document.createElement("span");
    const srcCls = safeSourceClass(r.source);
    srcBadge.className = srcCls ? `tf-badge ${srcCls}` : "tf-badge";
    srcBadge.textContent = String(r.source || "");
    leftSub.appendChild(srcBadge);
    const targetsText = (Array.isArray(r.targets) ? r.targets : []).map((t) => String(t)).join(", ");
    if (targetsText) leftSub.appendChild(document.createTextNode(` ${targetsText}`));

    const timeSpan = document.createElement("span");
    timeSpan.textContent = shortTime;
    sub.append(leftSub, timeSpan);

    item.append(top, sub);
    container.appendChild(item);
  }
}
