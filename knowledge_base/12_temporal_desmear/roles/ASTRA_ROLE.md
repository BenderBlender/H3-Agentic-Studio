# Роль Астры 6.3 / инженерного субагента (`12_temporal_desmear`)

1. **Изоляция кода и бинарников:**
   - Все C++-правки ReTime/нативной 4D-маски живут строго в `M:\Neyrosety\Tela_MiniMax-H3\_build\tela-retime\` и собираются через `_build\build_retime.cmd` в `bin_retime\tela_retime.exe`.
   - **Не трогайте** `bin\tela.exe` и `bin\tela.dll` (контроль: SHA256 `bin\tela.exe` = `8DFF04371D6B59DC5D94ADA408DBA017B42EE9D10200F6E1F96CEA77FA0FCF30`).
   - Перед сборкой всегда прогоняйте `python3 scripts/perf_lint.py` (`0` нарушений).
2. **Python-окружения и тесты:**
   - `tools/temporal_desmear/tests/` (`42/42` unit-тестов: `test_chrono.py` `22` + `test_derope.py` + `test_hyro.py`) и порты запускайте через `work\regenerate\python\python.exe -B`.
   - `studio_tests/test_h3_lms_restore.py` (`6/6`, `--chrono-trigger`), `studio_tests/test_temporal_desmear.py` (`5/5`) и `studio_tests/test_tela_flow.py` (`15/41/41`) запускайте через `C:\Python310\python.exe -B`.
   - `stabilize_retime.py`, `metrics.py`, `build_report.py` запускайте через `C:\Python310\python.exe -B`.
   - Помните: `H3-Re-Time-v1.safetensors` содержит non-block LoRA linears — в `h3_lms_restore.py --chrono-trigger` рендер DiT идёт через `bin_retime\tela_retime.exe` (`--quant vae-video-dec=int8:bf16`), а декод — через `bin\tela.exe decode` с `H3-VAE-MT FP16`.
   - Не импортируйте и не запускайте ComfyUI ни в одном модуле `tools/temporal_desmear/`.
3. **Инварианты реализации:**
   - В `retime_port.py` сохраняйте Python-предрасчёт `SplitSigmasDenoise(round)` с передачей `--denoise 1.0` (защита от перезаписи `--knots` в `engine/inpaint.cpp::denoise_sigmas()`).
   - Перед `bin\tela.exe decode` на `retime_roundtrip_latent.safetensors` обязательно пересохраняйте тензор как 4D `[24,T,H,W]` F32 с `metadata={"family": "h3", "fps": "24"}`.
   - Декодер по умолчанию в `retime_port.py`: `V:\Tela_Models\vae\ostris_h3_image_vae_fp16.safetensors` (`33.54 dB / 25.3 с`), а не `step1597` (`28.31–28.95 dB / 16–36 мин`).
   - Для JSON/MD на Windows всегда пишите UTF-8 **без BOM** (и читайте с `utf-8-sig` в агрегаторах).
4. **Артефакты и отчётность:**
   - Все логи, видео, латенты и временные файлы — только на `V:\Tela_Output\...` и `V:\Tela_Cache\tmp\`.
   - В отчёте фиксируйте измеренные факты: `enc/dit/dec/load/total`, `rows`, `vram_est_gib`, `ffprobe`-строки, `unit test` и `perf_lint` статус.
