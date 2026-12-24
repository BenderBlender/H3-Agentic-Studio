# Готовые шаблоны запуска (`templates/`)

Все шаблоны уже выставляют `TEMP/TMP/TMPDIR=V:\Tela_Cache\tmp`, `TELA_MODELS=V:\Tela_Models`, `COMFYUI_MODELS=off`, `TELA_VRAM_BUDGET=18gb`, `TELA_GPU_LIMIT=80`, `PYTHONWARNINGS=ignore` и проверяют отсутствие параллельных `tela*.exe`.

- [`run_retime_vae_roundtrip.ps1`](run_retime_vae_roundtrip.ps1) — **рекомендуемый коммерческий вариант и №1 для 2D-анимации** (`Alex240z ReTime author_pika`, `ostris fp16`, `vae_roundtrip`).
- [`run_hyro_ultra_v2.ps1`](run_hyro_ultra_v2.ps1) — **реализм и лучший баланс «качество / время»** (`HyRo34 V3 author_ultra_v2`, **`CC BY-NC 4.0` — только некоммерческое!**).
- [`run_derope_pika.ps1`](run_derope_pika.ps1) — `MAINodes De-RoPE author_pika` (максимум микроконтраста/искр, риск сдвига знаков/цвета/поз).
