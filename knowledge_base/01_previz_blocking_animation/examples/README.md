# `examples/` — Лёгкие визуальные примеры (`01_previz_blocking_animation`)

В этой папке лежат **только компактные JPG/PNG раскадровки (< 2 МБ каждая) и HTML-витрина эксперимента** (для быстрого просмотра и генерации `../README_RU.pdf`). Все полные `.mp4` находятся на диске `V:\`:

- **[`experiment_showcase.html`](experiment_showcase.html)** — интерактивная HTML-витрина всех 3 этапов эксперимента (`896×384`, `1344×576` `v4fl/v4ref/base25`, `Open H3 Regenerate 2K`) с синхронными плеерами (ссылаются на `V:\Tela_Output\Knowledge_Base_Demos\01_previz_blocking_animation\`) и промптами.
- Автономная копия демо-пакета с `.mp4` и относительными ссылками на `V:`: [`V:\Tela_Output\Knowledge_Base_Demos\01_previz_blocking_animation\Compare_Experiment_Showcase.html`](file:///V:/Tela_Output/Knowledge_Base_Demos/01_previz_blocking_animation/Compare_Experiment_Showcase.html).

| Файл здесь (`M:`) | Описание | Полный ролик в демо-пакете на `V:` |
|---|---|---|
| `01_old_5s_flat_canopy.jpg` | Старый 5с серый превиз `05_gray_guide.mp4` (`f6..f115`): плоская квадратная крыша-навес (так делать не нужно) | `V:\Tela_Output\Sessions\2026-12-15\001_riviera_blocking_lab\inputs\video_01_gray_blocking.mp4` |
| `02_old_5s_depth.jpg` | Карта глубины к старому 5с превизу (`near=bright, far=dark, sky=#000000`) | `V:\Tela_Output\Sessions\2026-12-15\001_riviera_blocking_lab\artifacts\depth_1344.mp4` |
| `03_15s_detailed_gray.jpg` | 15с превиз `detailed` (`896×384`, `362f`, без квадратной крыши, облёт 192°) | `V:\Tela_Output\Knowledge_Base_Demos\01_previz_blocking_animation\previz\previz_chase_gray_362.mp4` |
| `04_15s_detailed_depth.jpg` | Линейная Depth-карта к `detailed` (`near 2.8m → far 31m`, небо `#000000`) | `V:\Tela_Output\Sessions\2026-12-15\002_riviera_chase_15s\artifacts\previz_chase_depth_362.mp4` |
| `05_15s_cubes_gray.jpg` | Вариант `cubes` (`cubes_gray`) — нейтрально-серые габаритные кубы | `V:\Tela_Output\Knowledge_Base_Demos\01_previz_blocking_animation\previz\previz_chase_cubes_gray_362.mp4` |
| `06_15s_cubes_depth.jpg` | Линейная Depth-карта для кубов (`cubes` и `marked`) | `V:\Tela_Output\Sessions\2026-12-15\002_riviera_chase_15s\artifacts\previz_chase_cubes_depth_362.mp4` |
| `07_15s_marked_cubes.jpg` | Вариант `marked` (**по умолчанию**) — 6 цветных кубов + ID (`P1..GAP`) | `V:\Tela_Output\Knowledge_Base_Demos\01_previz_blocking_animation\previz\previz_chase_marked_362.mp4` |
| `08_markers_legend.png` | Карточка-легенда 6 семантических маркеров (`hex`, ID и роль) | `V:\Tela_Output\Sessions\2026-12-15\002_riviera_chase_15s\artifacts\inspect\markers_legend.png` |
| `09_15s_3styles_preset_b.jpg` | Сравнение `Detailed / Cubes / Marked` на пресете ControlNet `B` (`896×384`) | `V:\Tela_Output\Sessions\2026-12-15\002_riviera_chase_15s\Compare_Best3_Styles_B.mp4` |
| `10_15s_cubes_color.jpg` | 4-й стиль превиза `cubes_color` — чистые однотонные кубы без надписей и полос | `V:\Tela_Output\Knowledge_Base_Demos\01_previz_blocking_animation\previz\previz_chase_cubes_color_362.mp4` |
| `11_1344_v4fl_marked.jpg` | Лист 3×3 **`v4fl_marked`** (`1344×576`, **по умолчанию**) — Turbo v4 FL2VA, 6 шагов | `V:\Tela_Output\Knowledge_Base_Demos\01_previz_blocking_animation\takes_1344\v4fl_marked_1344.mp4` |
| `12_1344_v4fl_cubes_color.jpg` | Лист 3×3 `v4fl_cubes_color` (`1344×576`) — чистейший результат на Turbo v4 | `V:\Tela_Output\Knowledge_Base_Demos\01_previz_blocking_animation\takes_1344\v4fl_cubes_color_1344.mp4` |
| `13_1344_v4fl_detailed.jpg` | Лист 3×3 `v4fl_detailed` (`1344×576`) — `1/4` Ref-VAE без переноса гранёных скал | `V:\Tela_Output\Knowledge_Base_Demos\01_previz_blocking_animation\takes_1344\v4fl_detailed_1344.mp4` |
| `14_1344_v4fl_cubes_gray.jpg` | Лист 3×3 `v4fl_cubes_gray` (`1344×576`) — куб в салоне авто растворился | `V:\Tela_Output\Knowledge_Base_Demos\01_previz_blocking_animation\takes_1344\v4fl_cubes_gray_1344.mp4` |
| `15_1344_v4ref_cubes_color.jpg` | Лист 3×3 `v4ref_cubes_color` (`1344×576`) — Turbo v4 Ref2VA (сохранился синий штырь) | `V:\Tela_Output\Knowledge_Base_Demos\01_previz_blocking_animation\takes_1344\v4ref_cubes_color_1344.mp4` |
| `16_1344_base25_cubes_color.jpg` | Лист 3×3 `base25_cubes_color` (`1344×576`) — абсолютный эталон чистоты (25 шагов без LoRA) | `V:\Tela_Output\Knowledge_Base_Demos\01_previz_blocking_animation\takes_1344\base25_cubes_color_1344.mp4` |
| `17_1344_base25_marked.jpg` | Лист 3×3 `base25_marked` (`1344×576`) — полосы на кромке кратера | `V:\Tela_Output\Knowledge_Base_Demos\01_previz_blocking_animation\takes_1344\base25_marked_1344.mp4` |
| `18_1344_base25_detailed.jpg` | Лист 3×3 `base25_detailed` (`1344×576`) — лёгкая 3D/CGI-стилизация без LoRA | `V:\Tela_Output\Knowledge_Base_Demos\01_previz_blocking_animation\takes_1344\base25_detailed_1344.mp4` |
| `19_1344_base25_cubes_gray.jpg` | Лист 3×3 `base25_cubes_gray` (`1344×576`) — серый ящик/антенна без цветовой привязки | `V:\Tela_Output\Knowledge_Base_Demos\01_previz_blocking_animation\takes_1344\base25_cubes_gray_1344.mp4` |
| `20_regen2k_ic_hf8_2d.jpg` | Лист 3×3 Open H3 Regenerate 2K `ic_hf8_2d` (`2688×1152`, 8 шагов, `σ=1.0`) | `V:\Tela_Output\Knowledge_Base_Demos\01_previz_blocking_animation\regen2k\v4fl_marked_ic_hf8_2d_2688.mp4` |
| `21_regen2k_std_s048_2d.jpg` | Лист 3×3 Open H3 Regenerate 2K `std_s048_2d` (`2688×1152`, 5 шагов, `σ=0.48`) | `V:\Tela_Output\Knowledge_Base_Demos\01_previz_blocking_animation\regen2k\v4fl_marked_std_s048_2d_2688.mp4` |
| `22_regen2k_std_s048_vid.jpg` | Лист 3×3 Open H3 Regenerate 2K `std_s048_vid` (`σ=0.48` + видео-гайд `336×144`) | `V:\Tela_Output\Knowledge_Base_Demos\01_previz_blocking_animation\regen2k\v4fl_marked_std_s048_vid_2688.mp4` |
| `23_regen2k_draft_0518.jpg` | Лист 3×3 нативного черновика `v4fl_marked` от `h3_thermal.dll` `v0.5.18` | `V:\Tela_Output\Knowledge_Base_Demos\01_previz_blocking_animation\regen2k\draft_v4fl_marked_0518_1344.mp4` |
| `24_regen2k_crops_1to1.jpg` | Сравнительная сетка 1:1 кропов 2K (`Draft 2×` vs `IC hf8` vs `Std s0.48`) | — (контакт-лист из `artifacts/inspect/`) |
| `25_ref02_sofia_face_crop.png` | Кроп верхней части `ref_02_sofia_portrait.png` (урок портретного рефа и `SEI / E KIT`) | `V:\Tela_Output\Sessions\2026-12-15\002_riviera_chase_15s\inputs\ref_02_sofia_portrait.png` |
