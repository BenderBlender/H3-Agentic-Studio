# Эталонные скрипты (`reference_code/`)

Продакшен-версии встроены прямо в `tools/`:
- **`tools/char_swap_runner.py`** — единый реестр (`9/9 ready`) и CLI для всех 7 систем замены персонажа, `Universal Garment Try-On v3.2` (`wearact_openjutsu_hybrid`) и быстрого `WearAct-480p` (`wearact_tryon`) (используется Tela Flow `char_swap` и Studio `/api/swap/systems`).
- **`tools/garment_tryon_hybrid.py`** — продакшен-конвейер **Universal Garment Try-On v3.2** (6 стадий + 2-проходный подоконный Stage 5.5, гладкий серый манекен без `CLAHE`/`DoG`, нативный `--canvas`, `L_bg` реф, криволинейная посадка воротника, авто-VHS, обязательный `*_mask_preview.mp4`).
- **`tools/wearact_tryon.py`** — продакшен-CLI для быстрого `WearAct-480p` (`58.8 s`) с выгрузкой `T5` (RTX 4090 24 GB) и сохранением AAC без `-shortest`.
- **`tools/h3_sam3_crop_stitch.py`** — расширен `--replace-mode {standard,grey_mannequin,flat_grey}`, `--full-frame`, `--work-size`, `--upscale-composite`, `--reverse-shot-auto`, `--detail-contrast -0.2`, `--cfg`/`--prompt-neg`, фиксом склейки `CTX=9f` и удалением `-shortest`.

Архивные прототипы бенчмарка в этой папке:
- **`run_wearact_4090.py`** — исходный прототип с выгрузкой `T5`.
- **`build_normal_map_guide.py`** — исходный генератор красного normal-map гида (`Depth-Anything-V2-Large` → `hybrid_tint`).
