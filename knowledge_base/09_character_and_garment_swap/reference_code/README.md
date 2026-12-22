# Эталонные скрипты (`reference_code/`)

Продакшен-версии встроены прямо в `tools/`:
- **`tools/char_swap_runner.py`** — единый реестр (`8/8 ready`) и CLI для всех 7 систем замены персонажа и `WearAct-480p` (используется Tela Flow `char_swap` и Studio `/api/swap/systems`).
- **`tools/wearact_tryon.py`** — продакшен-CLI для `WearAct-480p` с выгрузкой `T5` (RTX 4090 24 GB) и сохранением AAC без `-shortest`.
- **`tools/h3_sam3_crop_stitch.py`** — расширен `--replace-mode grey_mannequin`, `--full-frame`, `--detail-contrast -0.2`, `--cfg`/`--prompt-neg`, фиксом склейки `CTX=9f` и удалением `-shortest`.

Архивные прототипы бенчмарка в этой папке:
- **`run_wearact_4090.py`** — исходный прототип с выгрузкой `T5`.
- **`build_normal_map_guide.py`** — исходный генератор красного normal-map гида (`Depth-Anything-V2-Large` → `hybrid_tint`).
