# `03_blender_3d_artist` — Арт-дирекшн и измеримая 3D-критика в Blender

Навык на базе **`studioigor/3d-artist-skill`** для создания, доработки и объективной визуальной проверки сцен, локаций и персонажей в Blender по референсам или арт-брифу.

## Когда применять
- Нужно воссоздать локацию, пропс или персонажа в Blender по фото/арту с точным попаданием в композицию и пропорции.
- Нужно провести визуальную приёмку готового рендера (свет, контакты с поверхностью, материалы, стабильность в анимации).
- Нужно сопоставить рендер с референсом по **сетке 10×10** и дать числовую диагностику отклонений.

## Что внутри
- [`SKILL.md`](SKILL.md) — пошаговый 5-этапный пайплайн.
- [`guides/MEASUREMENT_AND_CRITIQUE.md`](guides/MEASUREMENT_AND_CRITIQUE.md) — методика 10×10 сетки, таблица симптомов и тестов.
- [`roles/NEON_ROLE.md`](roles/NEON_ROLE.md) и [`roles/ASTRA_ROLE.md`](roles/ASTRA_ROLE.md) — распределение обязанностей.
- [`reference_code/`](reference_code/README.md) — скрипты `render_verify_blend.py` и `compare_grid_overlay.py`.
- [`templates/art_brief.txt`](templates/art_brief.txt) — шаблон постановки задачи агенту.
- [`upstream/`](upstream/SKILL.md) — оригинальный пакет `3d-artist-skill` (MIT).
- [`README_RU.pdf`](README_RU.pdf) — печатная памятка для человека.
