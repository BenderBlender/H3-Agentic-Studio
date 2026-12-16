function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = String(text);
  return node;
}

function button(text, fn, cls = "tf-btn tf-btn-sm") {
  const b = el("button", cls, text);
  b.type = "button";
  b.addEventListener("click", fn);
  return b;
}

const fold = value => String(value).toLowerCase().replaceAll("ё", "е");
const category = tpl => String(tpl.category || "").trim() || "Без категории";

function workflowCard(tpl, nodes, create, preview) {
  const card = el("article", "tf-card tf-workflow");
  const tags = el("div", "tf-menu-row");

  if (tpl.recommended) {
    tags.append(el("span", "tf-badge studio", "★ Рекомендуемый"));
  }
  tags.append(el("span", "tf-badge tf-category", category(tpl)));

  const systems = el("div", "tf-menu-row");
  for (const name of tpl.systems || []) {
    systems.append(el("span", "tf-badge cached", name));
  }
  if (!systems.childElementCount) systems.textContent = "—";

  const details = el("details");
  const chain = el("div", "tf-menu-row tf-chain");

  for (const node of nodes) {
    if (chain.childElementCount) chain.append(el("span", "", "→"));

    const type = node.type || node.type_id;
    const label = node.title && type && node.title !== type
      ? `${node.title} (${type})`
      : node.title || type || "Нода";

    chain.append(el("span", "tf-badge", label));
  }

  if (!nodes.length) chain.textContent = "Нет нод";

  details.append(el("summary", "", "Схема нод"), chain);

  if (preview) {
    details.append(button("Открыть схему", () => preview(tpl)));
  }

  const meta = el("footer", "tf-menu-row tf-workflow-meta");
  const ready = tpl.ready !== false;

  meta.append(
    el("span", "", `Нагрузка: ${tpl.load ?? "—"}`),
    el("span", "", `Скорость: ${tpl.speed ?? "—"}`),
    el(
      "span",
      ready ? "tf-ready" : "tf-warn",
      ready ? "✓ Веса готовы" : "⚠ Не хватает: " + (tpl.missing || []).join(", ")
    )
  );

  const start = button(
    "Создать сессию",
    () => create(tpl),
    "tf-btn tf-btn-primary tf-btn-sm"
  );
  start.disabled = !create;

  card.append(
    tags,
    el("h3", "", tpl.title),
    el("b", "", "ДЛЯ ЧЕГО"),
    el("div", "", tpl.purpose || tpl.description || "—"),
    el("b", "", "СИСТЕМЫ ВНУТРИ"),
    systems,
    details,
    meta,
    start
  );

  return card;
}

export function renderWorkflowLibraryModal(
  bodyEl,
  templates,
  { onCreateSession, onPreviewSchema } = {}
) {
  const root = el("section", "tf-library");
  const bar = el("div", "tf-library-bar");
  const search = el("input", "tf-input");

  search.type = "search";
  search.placeholder = "Поиск воркфлоу...";
  search.setAttribute("aria-label", "Поиск воркфлоу");

  const pills = el("div", "tf-menu-row tf-pills");
  const grid = el("div", "tf-library-grid");
  const empty = el("div", "tf-menu-hint", "Нет подходящих воркфлоу");
  empty.setAttribute("role", "status");

  const recommended = "Рекомендуемые";
  const categories = new Set();

  const cards = Object.values(templates || {}).map(tpl => {
    const cat = category(tpl);
    categories.add(cat);

    const nodes = Object.values(tpl.graph?.nodes || {});
    const index = fold([
      tpl.title,
      cat,
      tpl.purpose,
      tpl.description,
      ...(tpl.systems || []),
      ...nodes.flatMap(n => [n.title, n.type, n.type_id])
    ].join(" "));

    const card = workflowCard(tpl, nodes, onCreateSession, onPreviewSchema);
    grid.append(card);

    return {
      card,
      cat,
      index,
      starred: tpl.recommended || cat === recommended
    };
  });

  let current = "Все";
  const filters = new Set(["Все"]);

  if (cards.some(c => c.starred)) filters.add(recommended);
  for (const cat of categories) filters.add(cat);

  for (const name of filters) {
    pills.append(button(name, () => {
      current = name;
      filter();
    }));
  }

  function filter() {
    const words = fold(search.value).trim().split(/\s+/);

    for (const pill of pills.children) {
      pill.setAttribute("aria-pressed", String(pill.textContent === current));
    }

    let count = 0;

    for (const c of cards) {
      const matches = current === "Все" ||
        c.cat === current ||
        (current === recommended && c.starred);

      c.card.hidden = !matches || !words.every(word => c.index.includes(word));
      if (!c.card.hidden) count++;
    }

    empty.hidden = count > 0;
    bodyEl.scrollTop = 0;
  }

  search.addEventListener("input", filter);

  bar.append(
    el("h2", "", "Готовые воркфлоу (на все случаи)"),
    search,
    pills
  );

  root.append(bar, grid, empty);
  bodyEl.replaceChildren(root);
  filter();
}

const colors = new Map([
  ["PROMPT", "#f59e0b"],
  ["IMAGE", "#0ea5e9"],
  ["IMAGES", "#38bdf8"],
  ["VIDEO", "#22c55e"],
  ["VIDEOS", "#10b981"],
  ["AUDIO", "#ec4899"],
  ["DRAFT_BUNDLE", "#a855f7"],
  ["CONTROLNET", "#06b6d4"]
]);

function ports(row, label, specs) {
  row.append(el("span", "", label));

  const values = Object.values(specs || {});
  if (!values.length) row.append(el("span", "", "—"));

  for (const port of values) {
    const type = typeof port === "string" ? port : port.type || "ANY";
    const chip = el("span", "tf-badge tf-port-chip", type);

    chip.title = port.label || port.name || type;
    chip.style.borderLeftColor = /^#[\da-f]{6}$/i.test(port.color)
      ? port.color
      : colors.get(type) || "var(--muted)";

    row.append(chip);
  }
}

export function renderCompatiblePicker(
  listEl,
  entries,
  {
    onSelect,
    headerText = "",
    emptyText = "Нет подходящих нод"
  } = {}
) {
  const groups = new Map();

  for (const entry of entries || []) {
    const cat = category(entry.spec);
    if (!groups.has(cat)) groups.set(cat, []);
    groups.get(cat).push(entry);
  }

  const fragment = document.createDocumentFragment();

  if (headerText) {
    fragment.append(el("div", "tf-menu-hint tf-picker-header", headerText));
  }

  if (!groups.size) {
    fragment.append(el("div", "tf-menu-hint", emptyText));
  }

  for (const [cat, group] of groups) {
    fragment.append(el("div", "tf-palette-cat", cat));

    for (const entry of group) {
      const { spec, targetLabel, compatLabel } = entry;

      const item = button(
        "",
        () => onSelect?.(entry),
        "tf-palette-item tf-picker-item"
      );

      const top = el("span", "tf-item-top");

      top.append(
        el("strong", "", targetLabel || spec.title || spec.type_id),
        el("span", "tf-badge", spec.type_id)
      );

      const flow = el("span", "tf-menu-row tf-picker-flow");

      ports(flow, "IN", spec.inputs);
      flow.append(el("span", "", "→"));
      ports(flow, "OUT", spec.outputs);

      if (compatLabel) {
        flow.append(el("strong", "", compatLabel));
      }

      const desc = el("span", "tf-picker-desc", spec.description || "");
      desc.title = desc.textContent;

      item.append(top, flow, desc);
      fragment.append(item);
    }
  }

  listEl.replaceChildren(fragment);
  listEl.scrollTop = 0;
}
