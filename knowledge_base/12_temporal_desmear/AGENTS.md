# `12_temporal_desmear` — Инструкция для агента

Вы работаете с автономным модулем устранения темпорального смаза MiniMax-H3 (`tools/temporal_desmear_runner.py`, `tools/temporal_desmear/`, `bin_retime/tela_retime.exe` с командой `encode`, пак Tela Flow `temporal_desmear` и карточка/API Studio `/api/temporal-desmear/*`). Перед выполнением задачи прочитайте:
1. [`SKILL.md`](SKILL.md) — матрица выбора, лицензии и пошаговый пайплайн.
2. Свою роль: [`roles/NEON_ROLE.md`](roles/NEON_ROLE.md) (оркестрация) или [`roles/ASTRA_ROLE.md`](roles/ASTRA_ROLE.md) (код/тесты/QA).
3. [`guides/TEMPORAL_DESMEAR_MATRIX.md`](guides/TEMPORAL_DESMEAR_MATRIX.md) — 7 критичных ловушек (knots/denoise, ref-MP, Python 3.12 vs 3.10, `ostris fp16`, metadata roundtrip) и инвентарь весов.
4. [`guides/EXPERIMENTS_LOG.md`](guides/EXPERIMENTS_LOG.md) — измеренные эталонные цифры `20/20` и ссылки на все видео на `V:`.

## Жёсткие правила среды и безопасности

- **Окружение:** всегда выставляйте `TEMP`, `TMP`, `TMPDIR` = `V:\Tela_Cache\tmp`, `TELA_MODELS=V:\Tela_Models`, `COMFYUI_MODELS=off`, `TELA_VRAM_BUDGET=18gb`, `TELA_GPU_LIMIT=80`, `PYTHONWARNINGS=ignore`.
- **Диски и ссылки:** видео, латенты, кэш и веса — **только на `V:\`**. В `M:\...\knowledge_base\12_temporal_desmear\` — только UTF-8 тексты (без BOM) и `< 2 МБ` превью `.jpg`/`.png`. Жёсткие ссылки и симлинки запрещены (`Copy-Item` / побайтное копирование).
- **Изоляция движка:** **никогда** не заменяйте и не патчьте боевые `bin\tela.exe` и `bin\tela.dll` (SHA256 `tela.exe`: `8DFF04371D6B59DC5D94ADA408DBA017B42EE9D10200F6E1F96CEA77FA0FCF30`). Не меняйте глобальные дефолты Studio, MCP или Tela Flow без прямого запроса владельца.
- **Один GPU-процесс:** перед любым запуском проверьте `Get-Process tela*` и `nvidia-smi` — параллельные `tela*.exe` на RTX 4090 запрещены.
- **Лицензия `HyRo34 V3`:** базовые веса `George0667` (`minimax_h3_temporal_upscaler_4x_desmear_v3_bf16.safetensors`) имеют лицензию **CC BY-NC 4.0** — **строго некоммерческое использование**. Всегда предупреждайте об этом владельца перед запуском.
- **Два Python:**
  - `work\regenerate\python\python.exe` — для `hyro_port.py`, `retime_port.py`, `derope_port.py` и `unittest` (`safetensors` + CUDA).
  - `C:\Python310\python.exe` — для `stabilize_retime.py`, `metrics.py`, `build_report.py` (`cv2` + `scipy` + `PIL`).
- **Ловушки PowerShell 5.1:**
  - Никогда не используйте `Set-Content -Encoding UTF8` для JSON (добавляет UTF-8 BOM, ломающий `json.loads` без `utf-8-sig`).
  - При `$ErrorActionPreference = "Stop"` любой `stderr` Python (`FutureWarning`) с `*>&1 | Tee-Object` аварийно останавливает скрипт — ставьте `PYTHONWARNINGS=ignore` и обёртку `Invoke-Logged` с проверкой только `$LASTEXITCODE`.
- **Ловушка `ReTime`:** `inpaint::denoise_sigmas()` в C++ перезаписывает `--knots`, если `--denoise < 1.0`. Всегда предрасчитывайте `SplitSigmasDenoise(round)` в Python и передавайте `--denoise 1.0`.
- **Правило эскалации (от быстрого к эталонному):** сначала предлагайте **Ступень 1** (`~6–9 мин / 5 с`: `HyRo34 V3` для некоммерч. `CC BY-NC 4.0` или `De-RoPE` для коммерч./искр с оговоркой про `ΔE 10–12` и фон); только если нужно максимальное качество/чистота контуров — эскалируйте на **Ступень 2** (`ReTime + vae_roundtrip`, предупредив о `12.5–29 мин` и опции `ref_image_size=h3_1_5mp` для ускорения `~2×`). Запускать всегда на `1×` ДО `2K Tessera HQ6`.
- **Постоянные демо-видео:** `V:\Tela_Output\Knowledge_Base_Demos\12_temporal_desmear\Compare_Temporal_Desmear.html` (в Studio: `/api/temporal-desmear/demos/Compare_Temporal_Desmear.html`).
- **Честная оценка времени `ReTime`:** предупреждайте владельца про квадратичную зависимость от суммарного разрешения `:max`-референсов (`~2.2 Мп` → `12–13 мин`, `~14 Мп` → `26–29 мин` на `124` кадра).
