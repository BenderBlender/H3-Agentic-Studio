---
name: replace-with-kebab-case-slug
description: <1–3 sentences explaining what this project skill does, what inputs/outputs it uses, and when an agent should activate it.>
version: "1.0"
updated: "YYYY-MM-DD"
agents: [neon, astra, studio]
status: draft
---

# `<NN_skill_slug>` — Краткое название скилла

Кратко опишите цель конвейера, входы, целевой движок (**Tela 0.5.20 / Tela Flow / Tela Studio**) и ожидаемый результат.

---

## Быстрый порядок работы

1. **Этап 1 — Подготовка и референсы:** создайте сессию на `V:\Tela_Output\Sessions\YYYY-MM-DD\NNN_slug\`, перенесите референсы побайтно (`copy_file_verified`, без жёстких ссылок).
2. **Этап 2 — Промежуточный материал / превиз / стиль:** опишите роли (`roles/NEON_ROLE.md`, `roles/ASTRA_ROLE.md`) и шаблоны (`templates/`).
3. **Этап 3 — Настройки и граф Tela Flow:** зафиксируйте проверенные параметры и ограничения.
4. **Этап 4 — Инспекция и журнал:** визуально проверьте кадры и MP4, запишите измеренные факты и `[tela:perf]` в [`guides/EXPERIMENTS_LOG.md`](guides/EXPERIMENTS_LOG.md).
