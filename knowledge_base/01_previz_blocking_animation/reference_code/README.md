# `reference_code/` — Воспроизводимый эталонный код (Three.js + Chrome SwiftShader)

Здесь лежат очищенные исходники 15-секундной сцены погони из сессии `2026-12-15/002_riviera_chase_15s` для всех 4 режимов превиза (`marked` по умолчанию, `cubes_color`, `cubes`, `detailed` + опциональная линейная карта глубины и автопроверка `verify.mjs`).

## Где брать внешние зависимости (чтобы не дублировать на `M:`)
- **`three.js` (r161):** `V:\Tela_Output\Monociclo_Compare\Blocking_H3_5s\Simple_Test\scene\three.js` (перед запуском скопируйте байтово внутрь вашей рабочей папки `artifacts\previz_src\three.js` на `V:`).
- **`puppeteer-core`:** `V:\Tela_Output\Monociclo_Compare\Blocking_H3_5s\work\node_modules\puppeteer-core`.
- **Chrome:** `C:/Program Files/Google/Chrome/Application/chrome.exe` (всегда передавайте `userDataDir` и `TEMP`/`TMP`/`TMPDIR` на `V:\Tela_Cache\tmp\...`!).

## Основные файлы
- `stage.js`, `coast.js`, `cast.js`, `proxies.js`, `markers.js`, `scene.js` — геометрия дороги, рельефа, провала, помоста и 4 режима актёров/маркеров (`?cast=marked|cubes_color|cubes|detailed`).
- `gray.html`, `depth.html` — просмотрщики с покадровым шагом `?f=175`.
- `render.mjs`, `verify.mjs` — прямой рендер кадров через `pipe:0` в `ffmpeg` (`node render.mjs --variants cubes,marked,cubes_color` для блоков или без флагов для `detailed`) + автопроверка `ffprobe`, люмы и меток времени.
- При работе с FFmpeg 8 (`bin/ffmpeg.exe`) для листов `3×3` и обрезки кадров используйте `-fps_mode passthrough` вместо удалённого `-vsync 0`, ставьте `drawtext` **строго до** `select='...'` и указывайте `fontfile='C\:/Windows/Fonts/consola.ttf'`.

## Скрипты пайплайна `1344×576` и `Open H3 Regenerate 2K` (на `V:`)
Воспроизводимые Python-раннеры этапов `1344×576` и 2K лежат в исходной сессии на `V:`:
- `V:\Tela_Output\Sessions\2026-12-15\002_riviera_chase_15s\artifacts\_run_1344_suite.py` — прямой `1/4` Ref-VAE прогон (`v4fl`, `v4ref`, `base25` × 4 стиля).
- `V:\Tela_Output\Sessions\2026-12-15\002_riviera_chase_15s\artifacts\_export_v4fl_marked_latent.py` — экспорт нативного латента `draft.safetensors` через `bin\h3_thermal.dll` (`v0.5.18`) и срез `draft.mp4` до `[:360]`.
- `V:\Tela_Output\Sessions\2026-12-15\002_riviera_chase_15s\artifacts\_run_regen2k_marked.py` — 2K Regenerate (`ic_hf8_2d`, `std_s048_2d`, `std_s048_vid`) со стейджингом в `V:\Tela_Cache\tmp\` и ленивым импортом `torch`.
