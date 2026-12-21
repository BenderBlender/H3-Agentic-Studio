---
name: previz-blocking-animation
description: End-to-end 3D previz animation pipeline in Tela 0.5.20 / Tela Flow / Tela Studio using Three.js (marked semantic cubes [default], clean cubes_color, neutral cubes_gray, or rounded detailed geometry), direct 1/4-scale Ref-VAE video conditioning (default v4fl_marked: 336x144 for 1344x576, FL2VA INT8 + Turbo v4, 6 steps) with selectable v4ref/base25 and legacy :prompt + ControlNet Depth presets A–D, plus Stage 2 Open H3 Regenerate 2K.
version: "2.0"
updated: "2026-12-16"
agents: [neon, astra, studio]
status: active
---

# Скилл `01_previz_blocking_animation` — 3D-превиз, `v4fl_marked` (`1/4` Ref-VAE) и 2K Regenerate (v2.0)

Этот скилл объединяет **двух агентов** (директора-оркестратора **Неона** и 3D-генератора **Астру 6.3**) в воспроизводимый конвейер для **Tela 0.5.20 / Tela Flow / Tela Studio**, поддерживающий как новый стандарт по умолчанию (**`v4fl_marked` через прямой `1/4` Ref-VAE без ControlNet**), так и все альтернативные варианты для выбора пользователем.

> Визуальная HTML-витрина с синхронными видео-плеерами: **[`examples/experiment_showcase.html`](examples/experiment_showcase.html)** (автономный демо-пакет с MP4 на `V:`: [`V:\Tela_Output\Knowledge_Base_Demos\01_previz_blocking_animation\Compare_Experiment_Showcase.html`](file:///V:/Tela_Output/Knowledge_Base_Demos/01_previz_blocking_animation/Compare_Experiment_Showcase.html)).

---

## Выбор архитектуры: стандарт `v4fl_marked` по умолчанию vs альтернативы

Эксперимент `002_riviera_chase_15s` (`896×384` → `1344×576` → `2688×1152`) показал:
1. **Почему ушли от обязательного `:prompt` + ControlNet как единственного пути:** на длинных 15с траекториях с облётом `192°` режим `:prompt` даже с Depth ControlNet **B–C** нередко разворачивал экранное направление движения (`→` или `↔` вместо превизного `←`), а полноразмерный 1:1 Ref-VAE переносил гранёные полигоны и пластик на финальный кадр.
2. **Что решает это по умолчанию (`v4fl_marked`):** уменьшение видео-превиза ровно в **`1/4` стороны** (например, **`336×144` = `:0.046142578125mp`** для `1344×576`, без звука) и прямая подача в Ref-VAE (**без `:prompt` и без ControlNet**) на **`FL2VA INT8` + `minimax_h3_turbo_v4_step600_ema`** (6 шагов `euler`, `cfg=1`, `shift=12/3`, `spark=off`, фото `<Picture 1..4>` по `:0.25mp`).
   - Мелкие детали/текст/рамки кубов в латенте `1/4` почти не кодируются, траектория `←` и оба прыжка держатся **на 100%**, кодирование гайда занимает `~713–724 мс` вместо `12 255 мс`, а в **`1344×576`** все буквы `P1/P2/P3/CAR/RAMP` и оранжевая рампа полностью растворяются (`v4fl_marked`, `total=503.62s`, `wall=584.43s`).
3. **Все варианты остаются на выбор пользователя:** можно свободно переключать **стиль превиза** (`marked`, `cubes_color`, `cubes`/`cubes_gray`, `detailed`), **профиль модели/LoRA** (`v4fl`, `v4ref`, `base25`, `turbo_8step`), **тип промпта** и **классическую ветку `:prompt` + ControlNet Depth A–D** (`Preset B` по умолчанию внутри линейки ControlNet). Общий стандарт Open H3 `#10` для обычной генерации без 3D-превиза и политика `CodecOPSD OFF` / `Spark OFF` на черновиках не меняются.

---

## Четыре поддерживаемых режима превиза (strictly apples-to-apples)

| Режим превиза | Как выглядит превиз в Three.js | Когда выбирать |
|---|---|---|
| **`marked`** *(По умолчанию)* | 6 цветных кубов + белые трафаретные ID (`P1` зелёный, `P2` красный, `P3` синий + рука взмаха, `CAR` пурпурный, `RAMP` оранжевый `>>>`, `GAP` чёрно-жёлтая кромка) на сером фоне | **Выбор по умолчанию (`v4fl_marked`):** в `1344×576` буквы и оранжевый цвет исчезают, роли и жесты при облёте `192°` не путаются; возможна лишь лёгкая полоса у кромки трамплина/красный маячок на кабине |
| **`cubes_color`** *(Чистые цветные кубы)* | Только 4 однотонных блока актёров (`P1/P2/P3/CAR` + палочка взмаха) на сером фоне **без букв, стрелок `>>>`, оранжевого цвета и полос `GAP`** | Когда нужна максимальная чистота дорожного полотна/кратера без единой предупреждающей полосы (в паре с **`v4fl`** — чистейший Turbo v4, с **`base25`** — абсолютный эталон чистоты) |
| **`cubes`** / **`cubes_gray`** | Чистые нейтрально-серые кубы разной светлоты без цвета и текста на том же сером рельефе | Максимум свободы цветам; на `1344×576` `v4fl` серый куб растворяется, но на `896×384` и `base25` в салоне/на крыше возможен серый ящик/антенна |
| **`detailed`** (`?form=1`) | Скруглённые серые манекены персонажей, авто, пилы, стрелы — **без плоских квадратных крыш-навесов** | Когда важны точные наклоны, позы корпуса или связка с ControlNet `B–C`; в `1/4` Ref-VAE скалы/мех фотореалистичны, но на `base25` проступает лёгкий 3D/CGI оттенок |

---

## Мастер-пайплайн (`v4fl_marked` + Stage 2 `Open H3 Regenerate 2K`)

1. **Разведка и сессия (`V:`):** проверьте GPU (`nvidia-smi`), создайте `V:\Tela_Output\Sessions\YYYY-MM-DD\NNN_slug\` через `create_session`, скопируйте фото-референсы (`copy_file_verified`, ноль hardlink). Следите за **гигиеной портретных и turnaround-рефов** (см. ниже!).
   → Подробно: [`roles/NEON_DIRECTOR.md`](roles/NEON_DIRECTOR.md).
2. **3D-превиз (Астра 6.3, CPU/SwiftShader):** по [`templates/astra_brief_template.txt`](templates/astra_brief_template.txt) Астра строит Three.js сцену (`marked` по умолчанию + при необходимости `cubes_color` / `cubes` / `detailed`; Depth-проход рендерится опционально только для ControlNet **A–D**), стримит PNG в FFmpeg (`pipe:0`, `yuv420p`) и отдаёт точные секунды/кадры событий.
   → Подробно: [`roles/ASTRA_PREVIZ_3D.md`](roles/ASTRA_PREVIZ_3D.md).
3. **Подготовка `1/4` гайда и визуальный шлюз превиза:** Неон лично проверяет раскадровки `3×3` и `.mp4` через `read_file`. Для прямого Ref-VAE гайд сжимается до `W/4 × H/4` (выровнено по 16 px: `336×144` `:0.046142578125mp` для `1344×576`) без звука (`-an`) — либо автоматически узлом `tela.video` с `ref_video_scale="quarter_guide"`.
4. **6-секционный промпт:** выберите нужный шаблон под стиль превиза (`templates/prompt_marked_template.txt`, `prompt_cubes_color_template.txt`, `prompt_cubes_template.txt`, `prompt_detailed_template.txt`), обязательно включите строку **полноэкранного кадра `f0` без коллажа** и явное экранное направление (`right-to-left` / `left-to-right`).
   → Подробно: [`guides/PROMPTING_REF2VA_PREVIZ.md`](guides/PROMPTING_REF2VA_PREVIZ.md).
5. **Генерация в Tela Flow / CLI (по умолчанию шаблон `tela_previz_v4fl_marked`):** валидация `compile_graph` (`PLAN_OK: True`), затем *только при свободной GPU и после команды владельца* запуск с `TELA_FLOW_CLI_THERMAL=1`, `gpu_limit=75` и проверкой `[tela:perf]`. Все 7 шаблонов превиза (`v4fl_marked`, `v4ref`, `base25`, ControlNet **B / A / C / D**) находятся в категории `ControlNet и контроль`.
   → Подробно: [`guides/PRESETS_AND_DEPTH_MATH.md`](guides/PRESETS_AND_DEPTH_MATH.md).
6. **Опциональный Этап 2 — `Open H3 Regenerate 2K` (`2688×1152`, `360f`, Spark ON):**
   - Экспортируйте нативный черновой латент `draft.safetensors` (ключ `'video'`) через `bin\h3_thermal.dll` (`v0.5.18`, при запросе `frames=362` срежьте `draft.mp4` до `[:360]`), снимите `TELA_VRAM_BUDGET`, стейджите вывод в `V:\Tela_Cache\tmp\`.
   - Используйте **очищенный промпт** ([`templates/prompt_regen2k_clean_template.txt`](templates/prompt_regen2k_clean_template.txt) — без `<Video 1>` и цветных кубов) и 2D-рефы `:1.5mp`.
   - **Classic 5 шагов (`--refine-steps 5 --start-sigma 0.48`)** — оптимальный баланс: в `2.35×` быстрее `IC hf8` (`wall=1846.96s` против `4348.04s`), вдвое меньше ошибка стыков (`seam_l1=0.0294` против `0.0670`) и жёстче заклёпки/камни; подача видео-гайда `336×144` на `σ=0.48` даёт почти идентичный кадр (`MAE=3.13`). **`IC hf8` (`σ=1.0`, 8 шагов)** выбирайте, когда нужно вычистить лёгкие цветовые ореолы (например, у пальцев) и получить мягкий свет.

---

## Критические правила по референсам (уроки `ref_01` и `ref_02`)

- **Не ставьте многовидовой turnaround-лист (`ref_01`) на `<Picture 1>` при ControlNet/спорных стартах:** это провоцирует врезку-коллаж на `f0`. Подавайте одиночный чёткий ракурс героя + правило `Frame 1 is a full-bleed...`.
- **Портретный реф персонажа (`ref_02`, урок с лицом Софии):**
  - Не используйте узкую вертикальную стилизованную картинку/плакат с посторонним текстом (как `ref_02_sofia_portrait.png` `736×2048` `1:2.78` с текстом `SEI / E KIT` и жемчужными клипсами вместо заявленных в промте золотых колец и перчаток): при `:0.25mp` она сжимается до `~320×864`, и голова занимает лишь малую долю верхней четверти.
  - В общих планах `1344×576` голова пилота в кабине занимает ~`30–35 px` (~2 ячейки латента Video VAE при шаге `16×`), а в 2K ~`60–75 px` — ни Stage 1, ни 2K Regenerate не восстановят фотопортрет из `<Video 1>`. Нужен чистый квадратный/крупный фотопортрет уровня `03_sofia.png` (`448×517`) без текста, совпадающий по аксессуарам с промтом, и средний/крупный план там, где важно сходство лица.

---

## Обновление 2026-12-20 — `Motion_Repair 0.5`, `Tessera B4p`, `tile_safe` и `SAM3`

> **Актуальный стандарт Stage 2 и пост-обработки вынесен в скилл [`08_tessera_and_sam3_refinement`](../08_tessera_and_sam3_refinement/SKILL.md):**
> - **Stage 1 опциональный пресет `turbo_v4_mr05`** (`Turbo v4 100% + Motion_Repair.safetensors:0.5:branch`): поднял `lap_var` в полном цикле с `182.7` до `269.5` (`+47%`) и не вызывает шевроны. **Обязательно предупреждайте пользователя и спрашивайте ON/OFF**, так как `Motion_Repair` слегка меняет траекторию камеры относительно загруженного видео-референса!
> - **Stage 2 по умолчанию — `Tessera B4p`** (`tools/h3_tessera_refine.py --recipe tessera_lms`, `knots=0.90,0.65,0.35,0.0`, **`Spark OFF`**, `face_lap 460.6→520.1`). Для широких планов с пустым небом/водой включайте **`--prompt-mode tile_safe`** (урок `001_robbie_dream` с лишними котами). Рядом — `B4o` (`0.75`) и `HQ 5-step` (`tessera_lms_hq5`, `B4m`, `Spark OFF`).
> - **Пост-рефайн и локальный монтаж:** `tools/h3_sam3_crop_stitch.py` / **Tela Flow** `h3.sam3_refine` (`--min-segment-frames 3`, `crop >= src_box` для крупных объектов).
> - **Перед любым запуском** выводите читаемую **pre-flight сводку улучшайзеров**.

## Навигация по файлам скилла

- [`AGENTS.md`](AGENTS.md) — правила среды, диски `M:`/`V:` и проверка GPU перед стартом.
- [`README.md`](README.md) · [`README_RU.pdf`](README_RU.pdf) — человеческое описание, палитра и команды для чата.
- [`examples/experiment_showcase.html`](examples/experiment_showcase.html) · [`examples/README.md`](examples/README.md) — интерактивная HTML-витрина с синхронными видео, промптами и раскадровками.
- [`roles/NEON_DIRECTOR.md`](roles/NEON_DIRECTOR.md) — пошаговая инструкция для Неона.
- [`roles/ASTRA_PREVIZ_3D.md`](roles/ASTRA_PREVIZ_3D.md) — пошаговая инструкция для Астры 6.3.
- [`guides/PRESETS_AND_DEPTH_MATH.md`](guides/PRESETS_AND_DEPTH_MATH.md) — математика `1/4` Ref-VAE (`v4fl`/`v4ref`/`base25`), пресеты ControlNet **A–D** (`shift=12/3`) и `Open H3 Regenerate 2K`.
- [`guides/PROMPTING_REF2VA_PREVIZ.md`](guides/PROMPTING_REF2VA_PREVIZ.md) — полная система промптов для `marked`, `cubes_color`, `cubes`, `detailed` и 2K Regenerate.
- [`guides/EXPERIMENTS_LOG.md`](guides/EXPERIMENTS_LOG.md) — полный журнал всех прогонов (`896×384`, 9× `1344×576`, 3× `2K Regenerate`) с фактическими цифрами.
- [`templates/`](templates/) — `v4fl_marked_workflow.json`, `marker_palette.json`, `astra_brief_template.txt` и все 5 шаблонов промптов.
- [`reference_code/`](reference_code/) — эталонный код Three.js (`marked`, `cubes_color`, `cubes`, `detailed`) + `render.mjs` и `verify.mjs`.
