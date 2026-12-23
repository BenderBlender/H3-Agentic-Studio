# Технический справочник: пресеты, CLI, Studio, Flow и правила

## 1. Пресеты во всех трёх контурах

| Задача | CLI | Studio | Tela Flow |
|---|---|---|---|
| Черновик с `Motion_Repair 0.5` *(⚠ траектория камеры!)* | `h3_regenerate_workflow.py --draft-profile turbo_v4_mr05` (или `--draft-motion-repair 0.5` на любом Turbo) | Dropdown `Draft preset` → `Turbo v4 · 100% + Motion_Repair 0.5` (предупреждение `motion_repair_trajectory`) | `h3.draft` → `profile="turbo_v4_mr05"` + слайдер `motion_repair` / шаблон **`previz_v4_mr05_tessera_b4p`** |
| Stage 2 `B4p` по умолчанию (`σ=0.90→0`, Spark OFF) | `h3_tessera_refine.py --recipe tessera_lms` | MCP / CLI | `h3.tessera_refine` (`recipe="tessera_lms"`) |
| Stage 2 спокойный fallback `B4o` (`σ=0.75→0`) | `--recipe tessera_lms --knots 0.75,0.50,0.25,0.0` | — | `h3.tessera_refine` → `knots="0.75,0.50,0.25,0.0"` |
| Stage 2 `HQ 5-step` (`B4m`, Spark OFF) | `--recipe tessera_lms_hq5` | — | `h3.tessera_refine` (`recipe="tessera_lms_hq5"`) |
| Защита от дубликатов на тайлах (`001_robbie_dream`, Sofia `#10`) | `--tile-ref-filter auto` *(по умолч.; опц. `on`/`off`)* + `--prompt-mode tile_safe` | — | `h3.tessera_refine` → `tile_ref_filter="auto"` *(по умолч.)* / шаблон **`tessera_b4p_tile_safe`** |
| Входной яркостной микро-шум (микрорельеф металла/камня) | `--input-grain 6` *(0=выкл, `std≈1.9/255`)* | — | `h3.tessera_refine` → `input_grain=6` |
| `SAM3` плавающая маска (рефайн / замена / удаление) | `tools/h3_sam3_crop_stitch.py run ...` | — | Пак **`sam3_refine`** → нода **`h3.sam3_refine`** / шаблон **`sam3_floating_refine`** |

## 2. Ключевые флаги `h3_sam3_crop_stitch.py`

- **Трекинг:** `track --input <mp4> --text "woman face" --out-masks <npz> --preview <jpg> --score-threshold 0.30 --anchor-frame 0`
- **Запуск / сшивка:** `run --input <mp4> (--masks <npz> | --union-masks <a> --union-masks <b> | --text "...") --mode {refine_face|refine_object|replace|remove} --prompt-file <txt> --output <mp4> --min-segment-frames 3 --max-gap 12 --spark off`
- **Масштаб:** `crop_size` кратно 32 px. Если `crop_w < src_box_w` или `crop_h < src_box_h`, инструмент выводит `[!] DOWNSCALE ...` — для крупных объектов (роботы, авто) поднимайте `--crop-size` минимум до размера исходного бокса.
- **Обязательное видео с наложенной маской:** при любой работе с масками (включая кастомные батч-обёртки вне `h3_sam3_crop_stitch.py run`) всегда рендерите `*_mask_preview.mp4` + `*_mask_preview.jpg` через `render_working_mask_preview(...)` именно с параметрами данной генерации (`grow`/`grow_shape`, `feather`/`feather_mode`, `stitch_grow`/`stitch_feather`, `reverse_shot`/`reverse_segments`, сетка `32×32` токенов), записывайте пути в `.report.json` и выводите видео пользователю для проверки проблемных мест. В Tela Flow видео рабочей маски доступно не только по кнопке `👁 Превью маски`, но и после запуска/перезагрузки (переключатель `Видео / Маска / ↗ MP4` на ноде `h3.sam3_refine` + плееры в инспекторе/provenance).
- **Бесшовный стык соседних сегментов (9f причинное продолжение):** в `h3_sam3_crop_stitch.py run` и `h3.sam3_refine` включено по умолчанию **`--causal-overlap-frames 9`** (автоподбор `{9,5,1,0}` в пределах окна `124f` для смежных сегментов `prev.end + 1 == cur.start`; пропускается при `--reverse-shot`). При разборе номеров кадров из внешнего плеера всегда сверяйте его `Frame Rate` (`f115→f116` при `24 fps` отображается как `77→78` при `16 fps`).
- **Новые команды/ноды `MaskVidExperiments`:** `frame-mask` (`h3.frame_range_mask`, синтаксис `0:24, 40, 100:end`), `token-preview` (`h3.mask_token_preview`, сетка `32×32`), `uncrop` (`h3.subject_uncrop`, вклейка кропа + обязательный `mask_preview_mp4`), а также флаги `--mask-cleanup-method {shrink_grow,components}`, `--mask-cleanup-min-area`, `--crop-planner {ema,lp_tracked,combined}`, `--crop-upscale-mp` и `--crop-resize-method {auto,lanczos,bicubic}`. *(Для аудио-маски `MVEx Audio Mask To Latent` в `bin\tela.exe 0.5.20` пока нет флага `--audio-mask`.)*
- **Маски и Python:** используется встроенный Python ComfyUI (`M:\ComfyUI-Easy-Install_9_work_1\ComfyUI-Easy-Install\python_embeded\python.exe`), `M:\Models\sam3\sam3.pt`, `comfyui-easy-sam3` (без запуска сервера ComfyUI).

## 3. Авто-фильтр `<Picture N>` (`--tile-ref-filter auto`), `tile_safe` и предупреждения

По умолчанию (`--tile-ref-filter auto`, локальный `Qwen3-VL-8B` на кадрах черновика) `h3_tessera_refine.py` и `h3.tessera_refine` передают в каждый тайл только реально видимые `<Picture N>` (перенумеровывая их и вырезая предложения об отсутствующих `<Subject>`). Если фильтр выключен (`off` или нет локального VLM) при `prompt_mode="scene"`, `knots[0] >= 0.85`, наличии `<Picture N>` и `tile_count > 1`, автоматически выводится `HIGH DUPLICATION RISK (001_robbie_dream lesson)`. На тесте Sofia `#10` 2K (`σ=0.90`) текстового `tile_safe` одного оказалось недостаточно (вторая голова Бендера осталась в лобовом стекле), а **`tile_ref_filter="auto"`** полностью убрал её и ускорил рендер на `5.0 мин` (для чистоты фона также убирайте лишних пилотов из коллажей техники вроде `reference_01.jpg`).

## 4. Гигиена `ref_02_sofia_portrait.png`

Узкий вертикальный плакат `736×2048` с текстом `SEI / E KIT` и жемчужными клипсами противоречит описанию «real adult Italian woman, gold hoop earrings». Всегда используйте чистый портрет/крупный кроп без постороннего текста.
