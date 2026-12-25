# Инструкция для агентов по работе с Tela Flow

**Версия экосистемы:** Tela `0.5.26` (ABI `5`, базовый справочник написан на `0.5.20`) · Workflow v10 (`Open H3 #10`) · RTX 4090 · **Обновлено:** `2026-12-23`  
**Расположение:** [`tela_flow/`](../tela_flow/) · **Интерактивный запуск:** [`start_tela_flow.bat`](../start_tela_flow.bat)

> **Tela Flow** — нодовая среда сборки, валидации (`plan`), кэшированного запуска (`run`), пошаговой телеметрии и воспроизводимости для нативного движка `bin/tela.exe`, конвейера Open H3 Regenerate 2K, апскейлеров, замены персонажа/одежды и медиа-утилит. Вся конфигурация графа сохраняется в [`V:\Tela_Output\Sessions`](file:///V:/Tela_Output/Sessions) и вшивается без потерь внутрь итоговых MP4. Накопленные проектные пайплайны и роли агентов хранятся в **[`../knowledge_base/INDEX.md`](../knowledge_base/INDEX.md)** (3D-превиз: [`01_previz_blocking_animation`](../knowledge_base/01_previz_blocking_animation/SKILL.md), замена персонажа/одежды: [`09_character_and_garment_swap`](../knowledge_base/09_character_and_garment_swap/SKILL.md), де-смир быстрых движений без ComfyUI: [`12_temporal_desmear`](../knowledge_base/12_temporal_desmear/SKILL.md)).

---

## 1. Быстрый старт и обязательные правила среды

### Варианты запуска

- **Для пользователя / живого браузера:**
  ```bat
  M:\Neyrosety\Tela_MiniMax-H3\start_tela_flow.bat
  ```
  Открывает UI по адресу `http://127.0.0.1:7860/flow` с окружением на `V:`.
- **Для фонового/QA-сервера агента (без открытия окна браузера и без прогрева GPU на старте):**
  ```powershell
  $env:TEMP = 'V:\Tela_Cache\tmp'
  $env:TMP = 'V:\Tela_Cache\tmp'
  $env:TMPDIR = 'V:\Tela_Cache\tmp'
  $env:TELA_PORT = '7869'
  $env:TELA_NO_BROWSER = '1'
  $env:TELA_WARM_AUTOSTART = '0'
  C:\Python310\python.exe -X utf8 -m studio.app
  ```
  *(В API всегда берите свободный порт, чтобы не конфликтовать с основной Studio на `7860`/`7865`.)*

### Жёсткие правила дисков и безопасности
1. **Никаких временных файлов и выводов на `C:`:** всегда держите `TEMP`, `TMP`, `TMPDIR` на `V:\Tela_Cache\tmp`, сессии — в `V:\Tela_Output\Sessions`, кэш Flow — в `V:\Tela_Cache\Flow`.
2. **Без жёстких ссылок и reparse-точек:** для копирования артефактов используйте только `copy_file_verified` / прямое копирование, не создавайте hardlink/symlink.
3. **Не трогайте эталонные/пользовательские сессии:** для автотестов и экспериментов создавайте отдельные временные сессии и удаляйте их по завершении (если владелец не просил оставить). Исторические запуски в UI/API открываются только на чтение — не перезаписывайте их.
4. **Обязательный пайплайн агента (5 шагов):**
   1. **Интроспекция:** `GET /api/flow/engine` и `GET /api/flow/catalog` (узнайте доступные чекпоинты, LoRA, VAE, SelfLift, ControlNet и новые флаги CLI).
   2. **Шаблон / сборка:** создайте сессию из одного из 35 готовых шаблонов или соберите граф схемы `tela.flow.graph/1`.
   *Для 3D-превиза / блокинга (стандарт по умолчанию — **`v4fl_marked`** `1/4` Ref-VAE `336×144` + `FL2VA` + `Turbo v4`, с выбором `cubes_color`/`cubes`/`detailed`, `v4ref`, `base25` и классической альтернативы `:prompt` + Depth ControlNet **A–D**) обязательно прочтите **[docs/BLOCKING_WORKFLOW_GUIDE.md](BLOCKING_WORKFLOW_GUIDE.md)**.*
   3. **Сухая компиляция (`plan`):** вызовите `POST /api/flow/plan` — проверьте `plan["ok"]`, `errors`, `warnings`, `cache_key` и статус фич до траты времени GPU.
   4. **Выполнение (`run`):** запускайте `POST /api/flow/run` (весь граф или точечную ветку `targets: ["draft"]`) или автономно через `python -m tela_flow run`.
   5. **Контроль `[tela:perf]` и уборка:** проверьте фактические фьюжены, `models`, термоконтроль и удалите ненужные черновые латенты (`discard_unpinned_latents`).

---

## 2. Матрица лучших и самых эффективных решений

Выбирайте готовый шаблон по задаче — в каждом уже соблюдены правильные настройки памяти, точности и совместимости:

| Задача | ID шаблона (`template_id`) | Как устроен и почему это оптимально |
|---|---|---|
| **Главный эталон 2K (по умолч., `Tessera HQ6`, `σ=0.90→0`, Spark OFF)** (Tessera 2D Tiles) | `h3.tessera_refine` (`tessera_lms_hq6`) | **Draft `#10`** (`turbo_8step_dynamic_cfg`, `Draft LMS 1×` `auto` ON) → **Tessera 2D Tiles `tessera_lms_hq6`** (`Ref2VA INT8`, сетка `3×2`, `TaoMate 1.0 + LMS 0.85`, 5 ш. Euler `0.90→0.74→0.58→0.40→0.20→0.0`, `seam=96`, Spark **OFF**, **`tile_ref_filter="auto"`** через `Qwen3-VL-8B`, `H3-VAE-MT FP16`, кроп видео-рефа по тайлам, `:max` фото-рефы; опц. `input_grain=6` для микрорельефа). Рядом пресеты `tessera_lms` (`B4p`), `tessera_lms_hq5` (`B4m`) и быстрый `taomate_refvsr` (`#452`). |
| **Сравнить IC `hf8` vs Classic 5-step** на одном черновике | `ab_branch_compare` | Один `h3.draft` разветвляется на `h3.regenerate_ic` (`hf8`) и `h3.regenerate_classic` (5 шагов, σ `0.48`) → `media.compare` (шторка A/B без перекодирования). |
| **Точный контроль финала / длинные клипы / Spatial Tiles** | `classic_tail_tiles` | Профиль **Draft `#09`** (`turbo_8step`, CFG `1` — обязателен для многооконных черновиков и Prompt Relay) → `h3.regenerate_classic` со Spatial Tiles и якорными кадрами Tail First/Last. |
| **Восстановление резкости 1× (в т.ч. перед 2K / `RelayVSR ×2`)** | `lms_author_restore_1x` | `upscale.lms_restore` (`recommended`, по умолч. `ours_taomate_ref`: `canvas+ref`, `audio_mode="auto"`→`input` из драфта, `prompt_preset`=`author_photo` / `cartoon_2d` / `stylized_3d` / `neutral_preserve` / `preserve_dialogue` / `custom` + `custom_prompt`, `TaoMate 1.0 + LMS 0.85`, `σ=0.90→0`, `H3-VAE-MT FP16`, `+40.6% lap_var`; `author_lms`/`author_lms_13`: `canvas+AddGuide`, `audio=generate` с опц. `input`, `+38.4%/+54.6% lap_var`). ⚠ `+4..12 мин`; для мультов/диалогов переключайте `prompt_preset` с `author_photo`! VHS/глитчи накладывать после LMS. |
| **Эталон 2K + мягкий апскейл 2×** | `ic_plus_relayvsr` | `h3.draft` → `h3.regenerate_ic` (`hf8`) → `upscale.relayvsr` (x2 INT8 Flash VAE) → `media.export`. |
| **Быстрый однопроходный рендер (черновики, тесты)** | `tela_native_single` | Прямой запуск `tela.video` (Tela `0.5.20`) в нужном разрешении и пропорциях без второго прохода; поддерживает до 2 LoRA. |
| **Быстрый однопроходный Ref2VA с ускорением** | `tela_codecopsd_turbo` | `tela.engine_config` (`Attn=f16`/`fp8`, `StepCache=tea`) + `tela.adapters` (`DnA Ref Cache`, `CodecOPSD` оставлен опционально и **выключен по умолчанию (`ref_tokens="full"`)**, т.к. снижает качество деталей по итогам A/B-тестов владельца) → `tela.video`. |
| **Максимум референсов (фото + видео + аудио)** | `tela_multiref_full` | Объединяет `<Picture 1..9>` (`input.references`), `<Video 1..16>` (`input.videos`) и `<Audio 1>` (`input.audio`) в едином проходе `tela.video`. *(Перед запуском укажите аудиофайл или отключите ветку `audio`.)* |
| **Быстрое 2× превью черновика** | `draft_x2_preview` | `h3.draft` → `h3.x2_detail` (экспериментальный X2 Detail VAE без тяжёлого Regenerate). По умолчанию для новых черновиков держите X2/B32 выключенными. |
| **Встроенный 3D-апскейл латента за 1 проход** | `tela_selflift_upscale` | `tela.adapters` (`selflift_enabled=True`, `minimax_h3_latent_upscaler_3d_bf16`) → `tela.video`. Повышает разрешение внутри `tela.exe` без отдельного узла апскейла. |
| **Генерация фото / дизайн новых референсов** | `tela_image_still` | `tela.image` (`minimax-h3-image-int4`, 6 шагов PDD, `ostris_h3_image_vae_fp16`, 1/2/4 MP). Идеально для быстрой генерации персонажей и фонов перед видео. |
| **3D-превиз `v4fl_marked` [По умолчанию]: `1/4` Ref-VAE + FL2VA + Turbo v4** | `tela_previz_v4fl_marked` | **Стандарт по умолчанию (`recommended`):** 3D-превиз (`marked` / `cubes_color` / `cubes` / `detailed`) уменьшается в `1/4` (`336×144` `:0.046142578125mp`) через `ref_video_scale="quarter_guide"` без ControlNet и без `:prompt`; фото `:0.25mp` (`previz_0_25mp`), `FL2VA INT8` + `Turbo v4` (6 шагов). |
| **3D-превиз `v4ref`: `1/4` Ref-VAE + Ref2VA + Turbo v4** | `tela_previz_v4ref_direct` | Альтернатива на `Ref2VA INT8` + `Turbo v4 Ref2VA` (6 шагов) с `1/4` гайдом и `:0.25mp`. |
| **3D-превиз Base 25: `1/4` Ref-VAE без LoRA** | `tela_previz_base25_direct` | `Ref2VA INT8`, 25 шагов без LoRA (`lora="none"`) с `1/4` гайдом — чистейший эталон в паре с `cubes_color` (~3× медленнее Turbo v4). |
| **Блокинг B (ControlNet): `:prompt` + Depth (`0.75`, `0–0.45`)** | `tela_blocking_controlnet_prompt` | Классическая альтернатива ControlNet **B** (внутри зоны **B–C**): превиз в `input.videos` с кнопкой **`T` (`:prompt`)** + жёсткий Depth ControlNet на **4/8 шагов**. |
| **Блокинг A: только `:prompt` (без ControlNet)** | `tela_blocking_preset_a` | Только семантика `<Video 1>:prompt` без ControlNet — максимум творческой свободы формы и пластики. |
| **Блокинг C: `:prompt` + Мягкий Depth (`0.80`, `0–0.45`)** | `tela_blocking_preset_c` | Размытый (`gblur`) Depth ControlNet на **4/8 шагов** — верхняя граница зоны **B–C** для сложных пролётов камеры и рельефа. |
| **Блокинг D [Критич. мин.]: `:prompt` + Depth (`0.60`, `0–0.22`)** | `tela_blocking_preset_d` | Ультра-ранний Depth (**2/8 шагов**): критическая нижняя граница — ниже теряются микродвижения. |
| **Контроль позы / глубины / структуры** | `tela_controlnet_union` | `controlnet.union` (`ControlNet Union 2.0 INT8`) поверх `tela.video`. Автоматически блокирует несовместимые режимы кэша. |
| **Кадрирование `32 px` → ControlNet / Tail** | `image_crop_to_controlnet` | `image.crop` (кратный `32 px` кроп с интерактивом/API) → `controlnet.union` и `tela.video`. |
| **Локальный Inpaint + восстановление лиц** | `tela_inpaint_facefix` | Видео/фото `Canvas` + `Mask` → `tela.inpaint` (`denoise`, `diff_diffusion`, `facefix=True`) → `tela.video`. |
| **Постоянный адаптер персонажа/объекта (`.safetensors`)** | `tela_refmod_pipeline` | `tela.refmod_build` собирает переиспользуемый RefMod в `V:\Tela_Models\refmods\` и подаёт на мульти-вход `tela.adapters.refmod*` → `tela.video`. |
| **Финальный апскейл готового MP4 + сравнение** | `seedvr2_upscale_existing` | Готовый MP4 параллельно прогоняется через `upscale.seedvr2` и `upscale.relayvsr` → `media.compare` + `media.export`. |
| **Замена автомобиля/крупного объекта (15s)** | `object_swap_openjutsu_hybrid_15s` | `h3.sam3_refine` (`replace_mode="flat_grey"`, `work_size="1344x576"`, `upscale_composite="relayvsr_x2"`, `10r+10o`, `dd_soft=0.55`): единый проход без шва `f115→f116`, `RelayVSR ×2` + мягкий композит возвращают `98.3%` нативного фона; мелкие сегменты `<160 px` — зум + `--reverse-shot-auto`. |
| **Замена персонажа (по умолч., 15s / multi-cut)** | `char_swap_openjutsu_default` | `char.swap` (`openjutsu_grey_mannequin`, **`recommended`**): `Grey Mannequin + base_25`, `--full-frame --detail-contrast -0.2 --cfg 1.0`, `12/12` склеек сохранены. |
| **Замена персонажа (запасной, `≤124f`)** | `char_swap_viggle_fallback` | `char.swap` (`viggle_remake_fro`, **`recommended`**): `Viggle Remake FRO 0.98`, `minimax-h3-fl2va-int4.safetensors` (`w4a8`, `spark=off`, 6 шагов). |
| **Замена персонажа (2+ людей, `≤124f`)** | `char_swap_preprocessor_map_multi` | `char.swap` (`alisson_preprocessor_map`): normal-map гид + красный тинт на выбранном актёре (`Depth-Anything-V2-Large` → Sobel → `hybrid_tint`), не трогает второго персонажа. |
| **Замена одежды (основной v3.2 / быстрый `58.8s`)** | `wearact_garment_tryon` | `wearact.tryon` (**`recommended`**, по умолч. `tryon_mode="hybrid"` → `tools/garment_tryon_hybrid.py` **Universal Garment Try-On v3.2**: `L_bg` реф, гладкий манекен без `CLAHE`/`DoG`, нативный `--canvas`, криволин. воротник, 2-проходный `20f` Stage 5.5, `0/305 low_sat`; рядом `openjutsu_full` и быстрый `wearact_only` `~58.8s`). |
| **Mannequin Master: видео → манекены `#00B140`** | `mannequin_master_generate` | `mannequin.master` (`tools/mannequin_master.py render`, авто-паддинг `5+17k`, `Ref2VA INT8 base_25`, без LoRA, BT.709 `fix_red` — **сначала превью**, т.к. чистый красный `A1` уходит в неон-мадженту!). Для точного монтажа на 15s режьте по планам `≤5s`. |
| **Mannequin Master / Motion-Lock → мульт-сцена** | `mannequin_master_to_previz_lms` | `mannequin.to_previz` (дефолт `v4fl_marked` `1/4` Ref-VAE + `Turbo v4 FL2VA` + `LMS 1×`, авто-`5+17k`). **Решение владельца (`2026-12-25`, [матрица](../knowledge_base/11_mannequin_master/guides/FIGHT_MOTION_LOCK_MATRIX.md)):** свободный режим без изменений; для точного монтажа выбирать под задачу или комбинировать **`1Б+LMS`** (`672×384` `Ref2VA base_25`, `mot_r=0.735`), **`1А`** (`28.0 м`, `lap=499.9`) или **`3-C1`** (`A1 → FL2VA+v4`, `lap=646.7`, перерисовка реквизита/коробок). `3-C4` (`Ref2VA`) — риск `S1 BLUE→Girl` и `S6` розовых коробок; `ControlNet Depth` — только резерв. |

### 5 проверенных приёмов экономии GPU-времени для агентов
1. **Сначала ищите дубль на `targets: ["draft"]`:** при `open_h3_ic_up4_nosharp` (или `open_h3_ic_hf8`) прогоните только черновик (`targets: ["draft"]`), оцените композицию, затем зафиксируйте удачный сид и запустите `targets: ["export"]` — черновик мгновенно возьмётся из кэша, пересчитается только второй проход IC.
2. **Фиксируйте порядок референсов:** в промпте используйте точные теги **`<Picture 1>`..`<Picture 9>`**, **`<Video 1>`..`<Video 16>`**, **`<Audio 1>`**. Изменение порядка меняет `ref_hashes` и сбрасывает кэш черновика. Подробнее по стилю промптов — в [`TELA_PROMPTING_CHEATSHEET.md`](prompt_guides/TELA_PROMPTING_CHEATSHEET.md) и [`studio/PROMPT_GUIDES.md`](../studio/PROMPT_GUIDES.md).
3. **Указывайте режимы референсов осознанно:** по умолчанию стоит `comfy_match` (под площадь холста); `hd_2mp` / `h3_1_5mp` экономят VRAM; `previz_0_25mp` (`:0.25mp`) используется в 3D-превизах; `comfy_max` (`:max`) включайте только для мелких деталей; флаг `prompt_only=True` (`:prompt`) передаёт картинку только текстовому энкодеру Qwen3-VL без кодирования латентов (*запрещён в `h3.draft`*). Для видео-превизов в `tela.video` выберите `ref_video_scale="quarter_guide"` (автоматически масштабирует прямой видео-реф до `W/4 × H/4` кратно 16 px).
4. **Склейка сцен без шва (Tail / FL2VA):** вставьте `media.frame_extract` (`position="last"`) после готового ролика — узел извлечёт побайтно последний кадр в PNG (`ffmpeg -y -sseof -1 -update 1`), который можно сразу завести на `first_frame` следующего `tela.video`.
5. **Сохраняйте эталон Open H3 `#10`:** на черновиках держите Spark OFF, Distance Attention OFF, X2 Detail OFF, CodecOPSD OFF (`--ref-tokens full`), FP16 Ref VAE ON при наличии картинок, а на Regenerate 2K — IC `up4_nosharp` (по умолч., `B2`) / `hf8`, Spark ON, CFG `1`.

---

## 3. Полный справочник паков и нод (15 паков · 41 нода · 41 шаблон)

Символ `*` у входного порта означает `multiple=True` (принимает несколько проводов в массив).

| Пак (`pack_id`) | Нода (`type_id`) | Назначение | Входы (`IN`) | Выходы (`OUT`) | Ресурс |
|---|---|---|---|---|---|
| `core_inputs` | `input.prompt` | Текст промпта с тегами | `—` | `text: PROMPT` | `cpu` |
| `core_inputs` | `input.references` | Упорядоченные фото-рефы `<Picture 1..9>` | `—` | `images: IMAGES` | `cpu` |
| `core_inputs` | `input.videos` | Упорядоченные видео-рефы `<Video 1..16>` (поддержка `T` / `:prompt` для блокинга без VAE-переноса) | `—` | `videos: VIDEOS` | `cpu` |
| `core_inputs` | `input.audio` | Аудио-референс `<Audio 1>` | `—` | `audio: AUDIO` | `cpu` |
| `core_inputs` | `input.image` | Одиночное фото (Tail / Mask / Canvas / Control) | `—` | `image: IMAGE` | `cpu` |
| `core_inputs` | `input.load_video` | Загрузка видео (`.mp4/.mov/.mkv/.webm/.avi`) | `—` | `video: VIDEO` | `cpu` |
| `core_inputs` | `input.load_draft_bundle` | Загрузка `.regenerate` бандла + контроль SHA-256 | `—` | `bundle: DRAFT_BUNDLE`, `video: VIDEO` | `cpu` |
| `image_tools` | `image.crop` | Кроп изображения на сетке `32 px` | `image: IMAGE` | `image: IMAGE` | `cpu` |
| `controlnet` | `controlnet.union` | Упаковка ControlNet Union 2.0 INT8 | `media: IMAGE\|VIDEO` | `control: CONTROLNET` | `cpu` |
| `tela_systems` | `tela.engine_config` | Text Encoder, кванты DiT/Attn/VAE, StepCache, Spark, VRAM | `—` | `engine_cfg: ENGINE_CONFIG` | `cpu` |
| `tela_systems` | `tela.sampler_config` | Сэмплер, `prompt_neg`, `knots/shift`, окна, `audio_mode/range`, `pins`, `remake` | `—` | `sampler_cfg: SAMPLER_CONFIG` | `cpu` |
| `tela_systems` | `tela.adapters` | `CodecOPSD`, `PCRG`, `DnA`, `SelfLift`, `RefMod`, `Dial`, `DWD` | `refmod: REFMOD*`, `ref_mask: IMAGE` | `adapters: ADAPTER_STACK` | `cpu` |
| `tela_systems` | `tela.inpaint` | `Canvas`, `Mask` (invert/grow/feather), `Denoise`, `DiffDiffusion`, `FaceFix` | `canvas: IMAGE\|VIDEO`, `mask: IMAGE` | `inpaint: INPAINT_CONFIG` | `cpu` |
| `tela_systems` | `tela.expert` | Валидированные доп. флаги `tela.exe` | `—` | `expert: ENGINE_OPTIONS` | `cpu` |
| `tela_native` | `tela.video` | Главный однопроходный рендер видео Tela `0.5.20` | `prompt*`, `references`, `videos`, `audio`, `control`, `first_frame`, `last_frame`, `engine_cfg`, `sampler_cfg`, `adapters`, `inpaint`, `expert` | `video: VIDEO` | `gpu` |
| `tela_image` | `tela.image` | Генерация / редактирование фото (`H3 Image INT4`) | `prompt*`, `references`, `inpaint`, `engine_cfg`, `sampler_cfg`, `adapters`, `expert` | `image: IMAGE` | `gpu` |
| `tela_image` | `tela.refmod_build` | Сборка `.safetensors` через `tela refmod` | `references*`, `mask` | `refmod: REFMOD` | `gpu` |
| `h3_draft` | `h3.draft` | Этап 1 Open H3 (`#10`/`#09`/Turbo v4/`pdd_8step`/`base_25`, дефолт `lms_enhance="auto"`: ВКЛ всегда при наличии весов, включая перед `Tessera HQ6` / `IC 2K` / `Classic 2K` / `RelayVSR ×2`, `+7..24%` деталей в `Tessera HQ6`; ⚠ `+4..12 мин`, VHS-глитчи после LMS) | `prompt*`, `references` | `bundle: DRAFT_BUNDLE`, `video: VIDEO` | `gpu` |
| `h3_regenerate` | `h3.regenerate_ic` | Этап 2 2K IC (`up4_nosharp`/`hf8`/`up4`/`up3`/`up3_full`) | `bundle: DRAFT_BUNDLE*` | `video: VIDEO` | `gpu` |
| `h3_regenerate` | `h3.regenerate_classic` | Этап 2 2K Classic (5/4/3 шага, Tiles, Tail) | `bundle: DRAFT_BUNDLE*`, `tail_first`, `tail_last` | `video: VIDEO` | `gpu` |
| `h3_regenerate` | `h3.tessera_refine` | Этап 2 2K/4K Tessera 2D Tiles (по умолч. `tessera_lms_hq6`, **`tile_ref_filter="auto"`** через `Qwen3-VL-8B`, **`audio_mode="auto"`** из черновика, **`enhance_style`** для `tessera_minimal`, опц. `input_grain`, `prompt_mode=tile_safe`, Hero-окно, `H3-VAE-MT FP16`) | `bundle: DRAFT_BUNDLE*`, `hero_mask` | `video: VIDEO` | `gpu` |
| `sam3_refine` | `h3.sam3_refine` | Пост-обработка SAM3 плавающая маска (`refine_face`/`refine_object`/`replace`/`remove`; выбор `replace_mode={standard,grey_mannequin,flat_grey}`, `full_frame`, `work_size`, `upscale_composite={off,lanczos,relayvsr_x2,seedvr2_3b,seedvr2_7b_sharp}`, `reverse_shot_auto`, `detail_contrast`, `detail_contrast_sigma`, `cfg`, `prompt_neg`, **`audio_mode="auto"`** со срезом звука и `areverse` при `reverse_shot`; `lora_preset` по умолч. `taomate_lms` → эскалация `base_25`/`ref2v_turbo_v4` → `ref2v_turbo8` + `akatz_v15`/`kobe_v1`/`alisson_v11`/`alisson_prep_map`, `lora_strength`, своя `lora_file`/`lora_mode`; дефолты `RUN B`: `round` + `outward` + `dd=on (soft=0.2)` + `tok32=on` + `stitch=0/5/0`, `causal_overlap_frames=9` с пропуском `CTX=0` через жёсткие склейки и без `-shortest`, `mask_cleanup_method={shrink_grow,components}`, `crop_planner={ema,lp_tracked,combined}`, `crop_upscale_mp`, `crop_resize_method`, `reverse_shot`, обязательный `mask_preview_mp4`/`jpg` до запуска через `👁 Превью маски` и после через `Видео / Маска / ↗ MP4`) | `video: VIDEO`, `prompt: PROMPT`, `references: IMAGES` | `video: VIDEO` | `gpu` |
| `sam3_refine` | `h3.frame_range_mask` | Генератор `.npz` масок по диапазонам кадров (`0:24, 40, 100:end, 0::2`) | `—` | `mask: ANY` | `cpu` |
| `sam3_refine` | `h3.mask_token_preview` | Визуализатор сетки `32×32` DiT-токенов поверх видео из `.npz` (`MP4 + JPG`) | `video: VIDEO` | `video: VIDEO` | `cpu` |
| `temporal_desmear` | `desmear.chrono_trigger` | **★ По умолчанию (`v2.1`) — `(Черновик) + (LMS Chrono)`** (`pipeline_mode="lms_chrono"`, 1 проход `28.9 мин/15 с`, коммерч.) и **запасной HQ `chrono_lms_chrono_hq`** (`56.5 мин/15 с`, `#1` резкость и рампа); также `chrono_raw` (`Chrono Trigger v3` без LMS); шаблоны `temporal_upscale_chrono_standard`, `temporal_upscale_chrono_hq`, `temporal_upscale_chrono_1x` (и чекбокс `chrono_trigger` на `upscale.lms_restore`) | `bundle`, `video`, `prompt`, `references` | `video`, `bundle`, `compare_video`, `pre_lms_video` | `gpu` |
| `temporal_desmear` | `desmear.hyro_v3` | Темпоральный де-смир **альт.** (HyRo34 V3 `author_ultra_v2`, ~7.1–8.9 мин, **CC BY-NC 4.0**, всплески/цвет/знаки) | `bundle`, `video`, `prompt`, `references` | `video`, `bundle`, `compare_video` | `gpu` |
| `temporal_desmear` | `desmear.derope` | Темпоральный де-смир **Ступень 1** (MAINodes De-RoPE `author_pika`, ~6.3–8.1 мин, **фаворит поперечный бег/взмахи `L_raw`**, искры, коммерч., оговорка `ΔE 9.4–11.7` / знаки / 2D) | `bundle`, `video`, `prompt`, `references` | `video`, `bundle`, `compare_video` | `gpu` |
| `temporal_desmear` | `desmear.retime` | Темпоральный де-смир **Ступень 2** (Alex240z ReTime `1-1-1-1` + `vae_roundtrip`, ~10.5–29 мин, 2D-контуры и эталон без дрейфа, `h3_1_5mp` `×2`) | `bundle`, `video`, `prompt`, `references` | `video`, `bundle`, `compare_video`, `raw_video`, `flow_video` | `gpu` |
| `sam3_refine` | `h3.subject_uncrop` | Вклейка обработанного кропа обратно в видео по `.npz` (+ `mask_preview_mp4`) | `video: VIDEO`, `crop_video: VIDEO` | `video: VIDEO` | `cpu` |
| `char_swap` | `char.swap` | Единая обёртка замены персонажа (`tools/char_swap_runner.py`: по умолч. `openjutsu_grey_mannequin`, запасной `viggle_remake_fro`, варианты `alisson_preprocessor_map`, `akatz_v15`, `kobe_v1`, `alisson_v11`, `base_25_soft`) | `video: VIDEO`, `prompt: PROMPT`, `references: IMAGES` | `video: VIDEO` | `gpu` |
| `char_swap` | `wearact.tryon` | **Universal Garment Try-On v3.2** (`tools/garment_tryon_hybrid.py`: по умолч. `tryon_mode="hybrid"` — `L_bg`, гладкий манекен, нативный `--canvas`, криволин. воротник, 2-проходный Stage 5.5 + `openjutsu_full`) и быстрый `wearact_only` (`tools/wearact_tryon.py`, `V:\WearAct\weights`, T5 offload, `~58.8s`), отдаёт `video`, `compare_video` и `mask_preview_mp4` | `video: VIDEO`, `garment: IMAGE`, `prompt: PROMPT` | `video: VIDEO`, `compare_video: VIDEO` | `gpu` |
| `mannequin_master` | `mannequin.master` | Pass 1 (`DASungta/mannequin-master`): перевод видео в цветные матовые манекены на `#00B140` (`Ref2VA INT8 base_25`, BT.709 `fix_red`, `YOLO11x`/`RVM`) | `video: VIDEO`, `prompt: PROMPT` | `video: VIDEO` | `gpu` |
| `mannequin_master` | `mannequin.to_previz` | Pass 2+3: перенос манекен-гайда в новую сцену (`v4fl_marked` `1/4` Ref-VAE + `LMS Enhance 1×`, мукс аудио без `-shortest`) | `mannequin: VIDEO`, `references: IMAGES`, `prompt: PROMPT`, `audio_source: AUDIO\|VIDEO` | `video: VIDEO` | `gpu` |
| `x2_detail` | `h3.x2_detail` | Быстрый 2× декодер из латента (опционально) | `bundle: DRAFT_BUNDLE*` | `video: VIDEO` | `gpu` |
| `upscalers` | `upscale.relayvsr` | Пост-апскейл RelayVSR ×2 / ×4 (INT8/BF16 Flash VAE) | `video: VIDEO*` | `video: VIDEO` | `gpu` |
| `upscalers` | `upscale.seedvr2` | Пост-апскейл SeedVR2 3B INT8 ×2 | `video: VIDEO*` | `video: VIDEO` | `gpu` |
| `media_tools` | `media.preview` | UI-превью любого результата на холсте | `media: ANY*` | `media: ANY` | `cpu` |
| `media_tools` | `media.compare` | Шторка A/B (UI-режим или сведение FFmpeg) | `a: VIDEO*`, `b: VIDEO*` | `video: VIDEO` | `cpu` |
| `media_tools` | `media.frame_extract` | Извлечь PNG-кадр (`first`, `last`, `time`) | `video: VIDEO*` | `image: IMAGE` | `cpu` |
| `media_tools` | `media.export` | Экспорт MP4 в `outputs/` со штампом графа | `video: VIDEO*` | `video: VIDEO` | `cpu` |

*(На `tela.video` и `tela.image` обязателен порт `prompt` — остальные 11 и 6 входов опциональны.)*

---

## 4. Правила совместимости и ограничения Tela 0.5.20 (`h3.dll`)

Перед запуском эти правила проверяет компилятор `POST /api/flow/plan` — используйте их как ориентир при генерации графа агентом:

1. **ControlNet Union 2.0 (`controlnet.union`):**
   - Требует чекпоинт `INT8` или `BF16`, **1 окно** (`window_frames=0`) и **Native VAE** (запрещён с X2 Detail / HyperVAE).
   - **Несовместим** со `Step Cache` (`tea`/`taylor`/`reuse`), `DnA Ref Cache` (`ref_cache`), `CodecOPSD` (`--ref-tokens codec`), `PCRG` (`--ref-tokens pcrg`) и `Inpaint` (`Canvas`/`Mask`/`FaceFix`).
2. **Inpaint, Mask и FaceFix (`tela.inpaint`):**
   - `Mask` (`--mask`) требует подключённый `Canvas` (`--canvas`).
   - `FaceFix` (`--facefix`) требует **одновременно и `Canvas`, и `Mask`**, а также несовместим с FL2VA (`first_frame` / `last_frame`), `Keyframe Pins`, `Viggle Remake` и X2 Detail VAE.
3. **SelfLift 3D (`tela.adapters.selflift_enabled`):**
   - Несовместим с `X2/HyperVAE` и режимом статики `tela.image`.
   - При `selflift_split_step > 0` обязан быть **строго меньше** `steps` видео-рендера (формирует `:<s1>+<s2>:x<scale>`). При `selflift_split_step = 0` используется `:<model>:x<scale>:denoise=<f>`. Масштаб должен быть `> 1.0`.
4. **LoRA, CodecOPSD, PCRG и pi-H3 DWD:**
   - `:fold` требует `INT8` или `BF16`; на `INT4`/`NVFP4` используйте только `:branch`.
   - `CodecOPSD` подключается через `tela.adapters` (`ref_tokens="codec"`), а **не** в слот обычной LoRA; несовместим с многооконным рендером (`window_frames > 0`).
   - При `ref_tokens="pcrg"` и `ref_pcrg_sigma > 0` доля `ref_drop` должна быть в `(0, 1)`.
   - `pi-H3 DWD` требует `INT8`/`BF16` чекпоинт, `LoRA = none` и Native VAE.
5. **Квантизация, Spark, Аудио, Pins и Размеры:**
   - В `tela.engine_config` значение `attn_quant="f16"` автоматически мапится в `--quant attn-dense=f16` (т. к. `--quant attn=f16` движком отклоняется).
   - Допустимые диапазоны: `spark_tau` (`-1` авто или `> 0`), `spark_topk` (`0` авто или `(0, 1)`), `gpu_limit` (`0` авто или `10..100`).
   - `audio_range` указывается строго с единицами: например `0.4s-2.8s` или `400ms-2800ms` (формирует `--audio <wav>:<start>-<end>`).
   - `pins`: целые `>= 0` или `none` (например `0,none,24`).
   - `prompt_neg` не может начинаться с `@`.
   - Все размеры `WxH` должны быть кратны **`32 px`** (`256..4096`). Для `h3.regenerate_*` целевой размер не может быть меньше `draft_size`; при сбросе в UI кнопкой **«Авто»** для `16:9` и `21:9` восстанавливается эталонный размер `2560x1440` / `2688x1152`.
   - `media.compare` в UI-режиме (`layout="ui_only"`) нельзя передавать в `media.export` (переключите `mode="video"` или подайте реальный MP4).

---

## 5. Программное управление: HTTP API и автономный CLI

### Все эндпоинты `/api/flow/*`

| Метод и путь | Назначение |
|---|---|
| `GET /api/flow/engine` | Интроспекция `tela.exe` (версия, GPU, workers, presets, `mapped_flags`, `unmapped_flags`, `capabilities`). |
| `GET /api/flow/catalog` · `POST /api/flow/catalog/refresh` | Список всех 185 моделей с отпечатками, корнями и блоком `engine`. |
| `GET /api/flow/nodes` · `GET /api/flow/templates` | Спецификации всех активных нод (37) и шаблонов (35) со статусом `ready`. |
| `GET /api/flow/packs` · `POST /api/flow/packs/{id}/toggle` · `POST /api/flow/packs/reload` | Состояние паков, включение/отключение и горячая перезагрузка с диска. |
| `GET /api/flow/sessions` · `POST /api/flow/sessions` · `GET /api/flow/sessions/{day}/{folder}` | Список сессий по датам, создание (`template_id` или проверенный `graph`), чтение. |
| `PUT /api/flow/sessions/{day}/{folder}/workflow` | Сохранение графа `workflow.json` с валидацией структуры. |
| `POST /api/flow/sessions/{day}/{folder}/upload` · `GET .../inputs/{id}/media` · `POST .../crop` | Загрузка референсов/видео/аудио/масок и точный кроп на сетке `32 px`. |
| `POST /api/flow/plan` | **Обязательная** сухая компиляция (ошибки, фичи, `cache_key`, какие ноды возьмутся из кэша). |
| `POST /api/flow/run` · `GET /api/flow/runs` · `GET /api/flow/runs/{id}` · `POST .../cancel` · `GET .../events` | Запуск графа/ветки, мониторинг SSE, статус и отмена. |
| `GET /.../latents` · `POST .../latents/{aid}/pin` · `POST .../discard` · `POST .../finish` | Управление `.regenerate`-латентами и очистка незакреплённых черновиков. |
| `POST /api/flow/import-mp4` · `POST /api/flow/import-mp4-local` · `POST /api/flow/import-graph` | Импорт графа из вшитых метаданных MP4 или JSON. |
| `POST /api/flow/index/rebuild` | Пересборка SQLite-индекса из `V:\Tela_Output\Sessions`. |

### Рабочий Python-рецепт (интроспекция → загрузка → `plan` → `draft` → 2K → cleanup)

```python
import json, time, httpx

BASE = "http://127.0.0.1:7860/api/flow"
client = httpx.Client(base_url=BASE, timeout=30.0)

# 1. Проверить состояние движка и готовые шаблоны
eng = client.get("/engine").json()
assert eng["ok"], f"Tela не готова: {eng}"

# 2. Создать сессию из эталона Open H3 #10
sess = client.post("/sessions", json={"template_id": "open_h3_ic_hf8", "title": "Night Scene Test"}).json()["session"]
sid = sess["session_id"]  # например "2026-12-14/002_night_scene_test"
graph = sess["workflow"]

# 3. Загрузить референсы и заполнить промпт
ref_item = client.post(f"/sessions/{sid}/upload?role=ref", files={"file": open(r"V:\refs\hero.png", "rb")}).json()["file"]
graph["nodes"]["refs"]["params"]["files"] = [ref_item]
graph["nodes"]["prompt"]["params"]["text"] = "Static medium shot of <Picture 1> walking in rain, warm streetlamp glow."
graph["nodes"]["draft"]["params"]["seed"] = "24107"

# 4. Сначала dry-compile (plan) — без запуска GPU
plan = client.post("/plan", json={"session_id": sid, "graph": graph, "scope": "all", "fast_preview": True}).json()["plan"]
assert plan["ok"], f"Ошибки графа: {plan['errors']}"

# 5. Запустить ТОЛЬКО черновик (экономия времени при поиске дубля)
run = client.post("/run", json={"session_id": sid, "graph": graph, "targets": ["draft"]}).json()
while True:
    st = client.get(f"/runs/{run['run_id']}").json()["run"]
    if st["status"] in ("completed", "failed", "canceled"):
        break
    time.sleep(2.0)
assert st["status"] == "completed", st.get("error")
print("Draft telemetry:", st["nodes"]["draft"].get("telemetry"))

# 6. Если черновик удачный — запускаем полный 2K граф (draft возьмётся из кэша!)
run_2k = client.post("/run", json={"session_id": sid, "graph": graph, "targets": ["export"]}).json()
```

### Автономный CLI (`-m tela_flow`) и проверка флагов движка

```powershell
# Выполнить JSON-граф без браузера (в новой сессии или доиграть существующую)
C:\Python310\python.exe -X utf8 -m tela_flow run workflow.json --targets export --discard-unpinned

# Точечно пересчитать только указанную ноду и продолжить в той же сессии
C:\Python310\python.exe -X utf8 -m tela_flow run workflow.json --session 2026-12-14/002_scene --force ic_hf8

# Прочитать вшитый воркфлоу из любого готового MP4
C:\Python310\python.exe -X utf8 -m tela_flow inspect-mp4 V:\Tela_Output\clip.mp4

# Вшить граф/provenance в существующий MP4 без перекодирования
C:\Python310\python.exe -X utf8 -m tela_flow stamp-mp4 clip.mp4 workflow.json -o clip_stamped.mp4

# Посмотреть установленные паки и статус здоровья / пересобрать индекс
C:\Python310\python.exe -X utf8 -m tela_flow packs
C:\Python310\python.exe -X utf8 -m tela_flow rebuild-index
```

Для проверки любого сочетания CLI-флагов до реального рендера обязательно указывайте `--checkpoint`, чтобы сработала полная checkpoint-валидация `h3.dll`:
```powershell
.\bin\tela.exe render --dry-run --models V:\Tela_Models `
  --checkpoint V:\Tela_Models\diffusion_models\minimax_h3_ref2va_pruned_int8_convrot.safetensors `
  --size 1344x576 --frames 25 --steps 8 --prompt "test" -o V:\Tela_Cache\tmp\dry.mp4
```

---

## 6. Кэш веток, телеметрия `[tela:perf]` и латенты

- **Консистентность кэша:** `cache_key` учитывает не только параметры и код ноды, но и `(path|size|mtime_ns)` всех задействованных моделей, упорядоченные хеши референсов, SHA-256 `draft.mp4`, а для Regenerate — также `text_encoder`, `vae`, `video_decoder`, `audio_vae` и `silence`.
- **Анализ `[tela:perf]`:** после каждого запуска инспектор «Факт запуска и логи» и `run["nodes"][id]["telemetry"]` показывают:
  - `fusions`: `qkv_chunk`, `quant_norm`, `attn_gate`, `swiglu_quant`, `mlp_gate`, `cuda_graph`, `pdl`, `l2_pin`, `overlap_encode`;
  - `runtime`: `enc`, `dit`, `vae`, `total`, `text_evictions`, `heap_parks`, `streamed_blocks`, `ref_cache`;
  - `warnings`: все предупреждения `[tela:perf:warn]`. Если видите `text_evictions > 0` или `heap_parks > 0`, понизьте аппетит к VRAM (переключите референсы с `comfy_max` на `comfy_match` / `hd_2mp`, включите `CodecOPSD` или `StepCache`).
- **Частичная маска звука (`--audio-mask`):** в ноде `tela.sampler_config` (секция `advanced`) доступно поле `audio_mask` (`0.4s-1.0s,2.2s-3.0s[:invert]` или `off`), требующее `audio_mode=forced` и несовместимое с `audio_range` (`--audio <path>:START-END`). Транслируется через `tela_cli_builder.py` в `--audio-mask` пересобранного `bin\tela.exe` (`2026-12-21`).
- **Латенты `.regenerate`:** удачные дубли закрепляйте (`POST .../latents/{id}/pin`), по завершении сессии вызывайте `POST .../finish` с `{"discard_unpinned_latents": true}` — свободное место возвращается без потери MP4 и истории.
- **Исторические запуски:** просмотр старых запусков в левой панели (включая запуски от Studio и CLI) восстанавливает их точный граф, очищает `undoStack` при переключении (`loadRun`), не перезаписывается кликами по заголовкам нод и защищает активный `workflow.json` от случайного затирания.

---

## 7. Расширение под будущие версии Tela (Plug-in Packs и `tela.expert`)

1. **Быстрый доступ к новым опциям после обновления `bin/tela.exe`:**
   - Откройте модалку **«Системы Tela» → «Флаги и Новинки»** (или `GET /api/flow/engine` → `unmapped_flags`). Все новые флаги справки отображаются автоматически.
   - Пока для нового флага не добавлен визуальный виджет, передавайте его через ноду `tela.expert` (например `--new-mode fast`), предварительно проверив в `plan`.
2. **Подключение нового постоянного модуля (`pack.py`):**
   - Встроенные паки лежат в `tela_flow/packs/<name>/pack.py`, пользовательские подключаемые — в `V:\Tela_Models\flow_packs\<name>\pack.py`.
   - Положите файл `pack.py`, экспортирующий `PACK = PackManifest(...)`, и вызовите `POST /api/flow/packs/reload` (или кнопку **«↻ Перезагрузить с диска»**). Минимальный шаблон:

```python
from tela_flow.contracts import NodeSpec, PORT_VIDEO, PackManifest, PortSpec, WidgetSpec

def _compile(params, inputs, ctx):
    return {"effective": dict(params), "outputs_preview": {"video": {"pending": True}}, "errors": []}

def _execute(params, inputs, ctx):
    # Подключите bin/tela.exe, FFmpeg или сторонний локальный скрипт
    return {"effective": dict(params), "outputs": {"video": inputs["video"]}}

PACK = PackManifest(
    pack_id="my_custom_fx",
    name="Мой FX-модуль",
    version="1.0.0",
    description="Пользовательский пост-фильтр MP4.",
    nodes=(
        NodeSpec(
            type_id="fx.my_filter",
            version=1,
            pack_id="my_custom_fx",
            title="Мой FX Фильтр",
            category="Апскейл и Post-FX",
            inputs=(PortSpec("video", PORT_VIDEO, "Видео", required=True),),
            outputs=(PortSpec("video", PORT_VIDEO, "Результат"),),
            widgets=(WidgetSpec("strength", "slider", "Сила", default=0.5, min=0.0, max=1.0, step=0.05),),
            resource="cpu",
            compile=_compile,
            execute=_execute,
        ),
    ),
)
```

---

## 8. Чек-лист проверки после правок в Tela Flow

Если агент дорабатывал код `tela_flow/`, перед сдачей обязательно выполнить:

```powershell
$env:TEMP = 'V:\Tela_Cache\tmp'; $env:TMP = 'V:\Tela_Cache\tmp'; $env:TMPDIR = 'V:\Tela_Cache\tmp'

# 1. Профильный регрессионный прогон + checkpoint-aware CLI dry-run + Node-проверка canvas.js
C:\Python310\python.exe -m unittest studio_tests.test_tela_flow -v

# 2. Все 13 операционных наборов тестов Studio + Workflow + Thermal + MCP + Flow
C:\Python310\python.exe -m unittest studio_tests.test_tela_flow studio_tests.test_open_h3_regenerate studio_tests.test_thermal studio_tests.test_mcp_server studio_tests.test_task_queue studio_tests.test_structure_controls studio_tests.test_ref_image_size studio_tests.test_text_encoder_and_x2_vae studio_tests.test_accelerators studio_tests.test_hud_and_gallery studio_tests.test_motion_prompt studio_tests.test_chat_compat studio_tests.test_warm_server

# 3. Загрузка всех 15 паков, 41 ноды и 41 шаблона в Python 3.12 (воркер Regenerate)
.\work\regenerate\python\python.exe -c "import sys; sys.path.insert(0, r'M:\Neyrosety\Tela_MiniMax-H3'); from tela_flow.registry import FlowRegistry; from tela_flow.templates import list_templates; r=FlowRegistry(); print('PACKS=', len(r.list_packs()), 'NODES=', len(r.list_nodes()), 'TEMPLATES=', len(list_templates(r)), 'ERRS=', r._load_errors)"

# 4. Проверка JS-синтаксиса, отсутствия динамического innerHTML и целостности хранилища
foreach ($f in Get-ChildItem tela_flow/static/*.js) { node --check $f.FullName; if ($LASTEXITCODE -ne 0) { exit 1 } }
Select-String -Path tela_flow/static/*.js -Pattern 'innerHTML'
C:\Python310\python.exe .\tools\check_handoff.py --probe-storage
```

*Дополнительные материалы:* [Локальный справочник установки](TELA_LOCAL_GUIDE.md) · [Спецификация Open H3 Regenerate](OPEN_H3_REGENERATE.md) · [Термоконтроль GPU](STUDIO_THERMAL.md) · [Что нового в Tela 0.5.20](TELA_0520.md).
