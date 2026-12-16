# `05_blender_to_web` — Blender по частям и перенос в Web (Three.js)

Навык на базе **`cth9191/blender-to-web`**:
- **`blender-by-parts`**: как командой агентов построить сложную 3D-модель в Blender из единого файла чисел (`parts.json`) без ручного моделирования.
- **`blender-to-web`**: как сжать киномодель (миллионы полигонов и процедурные ноды) в 60fps GLB для Three.js, не потеряв визуального качества, и собрать интерактивную страницу с разбором (teardown) и переключением видов.

## Что внутри
- [`SKILL.md`](SKILL.md) — обзор обоих этапов.
- [`guides/PIPELINE_AND_OPTIMIZATION.md`](guides/PIPELINE_AND_OPTIMIZATION.md) — ключевые команды, шаги оптимизации и паттерны веб-страницы.
- [`roles/NEON_ROLE.md`](roles/NEON_ROLE.md) и [`roles/ASTRA_ROLE.md`](roles/ASTRA_ROLE.md) — роли Lead/Builder/Judge.
- [`templates/`](templates/README.md) — готовые шаблоны промптов для `blender-by-parts` и `blender-to-web`.
- [`upstream/skills/`](upstream/README.md) — полные оригинальные скиллы, промпты субагентов и Python/JS-скрипты (`measure_sections.py`, `build_web_glb.py`, `finish.py`, `camera_at_frame.py`).
- [`examples/`](examples/README.md) — превью-рендеры (оригинал, веб-сравнение, teardown).
- [`README_RU.pdf`](README_RU.pdf) — печатное руководство.
