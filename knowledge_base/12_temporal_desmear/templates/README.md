# Готовые шаблоны запуска (`templates/`)

Все шаблоны уже выставляют `TEMP/TMP/TMPDIR=V:\Tela_Cache\tmp`, `TELA_MODELS=V:\Tela_Models`, `COMFYUI_MODELS=off`, `TELA_VRAM_BUDGET=18gb`, `TELA_GPU_LIMIT=80`, `PYTHONWARNINGS=ignore` и проверяют отсутствие параллельных `tela*.exe`.

- [`run_chrono_trigger_standard.ps1`](run_chrono_trigger_standard.ps1) — **★ ПО УМОЛЧАНИЮ (`v2.1`, коммерч.)**: `-Mode default` → **`(Черновик) + (LMS Chrono)`** (`lms_chrono`, 1 проход, `28.9 мин / 15 с`); `-Mode hq` → **`Хроно Черновик + (LMS Chrono)`** (`chrono_lms_chrono_hq`, 2 прохода, `56.5 мин / 15 с`, `#1` резкость и рампа); `-Mode raw` → сырой `Chrono Trigger v3` (`27.6 мин`, QA `9.3/10`).
- [`run_retime_vae_roundtrip.ps1`](run_retime_vae_roundtrip.ps1) — альтернатива для плоской 2D-анимации (`Alex240z ReTime author_pika`, `ostris fp16`, `vae_roundtrip`).
- [`run_hyro_ultra_v2.ps1`](run_hyro_ultra_v2.ps1) — **реализм и лучший баланс «качество / время»** (`HyRo34 V3 author_ultra_v2`, **`CC BY-NC 4.0` — только некоммерческое!**).
- [`run_derope_pika.ps1`](run_derope_pika.ps1) — `MAINodes De-RoPE author_pika` (максимум микроконтраста/искр, риск сдвига знаков/цвета/поз).
