# Роль Астры 6.3 (`ASTRA_ROLE`) — Builder секций и Web/Three.js-инженер

1. **Сборка секций (`blender-by-parts`):** пишет детерминированные Python-скрипты в Blender строго по `parts.json`, рендерит превью секций, проходит проверку стыков (`assembly_check.py`).
2. **Экспорт в Web (`blender-to-web`):** запускает замер (`measure_sections.py`), оптимизацию и запекание (`build_web_glb.py` для `heavy` и `light`), собирает `manifest.json` (`finish.py`).
3. **Three.js-страница:** строит сцену вокруг `manifest.json`, настраивает отложенную загрузку (на телефонах — только видео/стиллы без 3D), режимы просмотра (`metal`, `section`, `blueprint`, `part`) и осевой teardown.
