# `06_anymachine_rigs_and_shots` — Рабочие механизмы, риги (0–1) и полные шоты

Навык на базе **`apekshik/anymachine`** и **`apekshik/blade-runner-2099-spinner`**:
- **3 проверенных пути создания рабочих механизмов в Blender Python** (от AI-меша до 104-костного шагохода).
- **0–1 параметрические риги** для glTF (`seek(t=value)`) с автоматическим тестом столкновений.
- **Сквозной пайплайн киношота**: Blender Python + Houdini VDB + Cycles + 7-слойный звук FFmpeg.

## Что внутри
- [`SKILL.md`](SKILL.md) — выбор пути и архитектура.
- [`guides/THREE_WAYS_AND_SPINNER.md`](guides/THREE_WAYS_AND_SPINNER.md) — ключевые приёмы, проверки (`check_clash`, `check_inside`, `fit_bench`) и структура шота.
- [`roles/NEON_ROLE.md`](roles/NEON_ROLE.md) и [`roles/ASTRA_ROLE.md`](roles/ASTRA_ROLE.md) — роли агентов.
- [`templates/`](templates/README.md) — шаблоны брифов для механизма и полного шота.
- [`upstream/`](upstream/anymachine/anymachine-main/README.md) — полная документация (`PIPELINE.md`, `NOTES.md`, `PARTS.md`, `ANIMATION.md`).
- [`examples/`](examples/README.md) — превью-рендеры (`stilt`, `helicopter`, `spinner`).
- [`README_RU.pdf`](README_RU.pdf) — печатное руководство.
