# Карта эталонного кода (`reference_code/`)

Все рабочие модули уже находятся в репозитории (не дублируются сюда, чтобы не плодить расходящиеся копии):

## 1. Python-порты (без ComfyUI): `M:\Neyrosety\Tela_MiniMax-H3\tools\temporal_desmear\`

| Файл | Python | Назначение |
|---|---|---|
| `tools/temporal_desmear_runner.py` | 3.10 / 3.12 | Единый pure-stdlib раннер (`DEFAULT_SYSTEM="chrono_trigger"`): авто-`tpad`/`apad` + trim, авто-`encode`, цепочка `--post-lms ours_taomate_ref`, сборка `DRAFT_BUNDLE` для `Tessera HQ6`, `--save-compare` |
| `tools/temporal_desmear/chrono_port.py` & `chrono_oracle.py` | 3.12 / 3.10 | **★ `Chrono Trigger v3` (по умолчанию, QA `9.3/10`):** 8-DOF Homography, гистерезисная маска объекта (`1×–3×`, `close_px=65`), `whip-pan` гистерезис, `Pika 1.0 + ReTime 0.40` + `in-DiT 4D spatial mask` (`inject=0.36`), 4-полосный `temporal-bilateral Local Lab Lock`, `INTER_CUBIC` DIS-сведение швов, `H3-VAE-MT FP16` |
| `tela_flow/packs/temporal_desmear/pack.py` | 3.10 / 3.12 | Пак Tela Flow (`v2.0`, **`15/41/40`**): `desmear.chrono_trigger` + `desmear.hyro_v3`, `desmear.derope`, `desmear.retime` + готовые шаблоны `temporal_upscale_chrono_standard` и `temporal_upscale_chrono_1x` |
| `common.py` | 3.12 | Параметризованный запуск `tela*.exe`, `ref_args(:max)`, `load_latent`, `mux`, `extract_audio` (с авто-тишиной для немых MP4), `env()` |
| `retime_port.py` | 3.12 | Порт **Alex240z `ComfyUI-H3-ReTime`** (`author_pika` 4 ш., `SplitSigmasDenoise(round)` с `--denoise 1.0`, `ostris fp16`, нормализация `retime_roundtrip_latent.safetensors` в 4D + `metadata`, выходы `raw_perframe` / `flow_bilateral` / `vae_roundtrip`) |
| `stabilize_retime.py` | 3.10 | Автономный порт `H3TemporalStabilizer` (`flow_bilateral` по оптическому потоку) |
| `hyro_port.py` | 3.12 | Порт **HyRo34 V3** (`author_ultra_v2`: `auto_adaptive_4x`, `build_dilated_token_mask` 4D `1x`-freeze, кусочный `audio_smear`, `DopeRef + FlashGen r13 0.95:branch`, `distilled_2step`) |
| `vendor/hyro/model.py` | 3.12 | Чистая PyTorch-реализация `LBH 4x` latent upscaler (`native_4x=True`, `t_embed_max=3.0`) |
| `derope_port.py` | 3.12 | Порт **MAINodes `Motion Lab / De-RoPE`** (`H3JerkOracle value_d3`, `TimeSmear`, `AudioSmear`, `ExactRecover`, `--profile author_pika`, `--no-holds` для `X0`) |
| `metrics.py` | 3.10 | Метрики `lap_motion`, `lap_fast`, `ten_motion`, `lap_static`, `warp_err`, `ghost`, `flicker_static`, `psnr_static`, `dE_full` + генерация `peaks.jpg` |
| `build_report.py` | 3.10 | Сборка `Compare.html`, `Compare_Blind.html`, `key.json`, `tables.md` и `grid_*.mp4` (`utf-8-sig`) |
| `tests/test_chrono.py`, `tests/test_derope.py`, `tests/test_hyro.py` | 3.12 / 3.10 | `42/42` модульных тестов (`unittest discover`, `22` теста в `test_chrono.py`) |

Проверка тестов:
```powershell
M:\Neyrosety\Tela_MiniMax-H3\work\regenerate\python\python.exe -B -m unittest discover -s M:\Neyrosety\Tela_MiniMax-H3\tools\temporal_desmear\tests -q
```

## 2. Изолированный нативный бинарник C++20/CUDA

- Исходники: `M:\Neyrosety\Tela_MiniMax-H3\_build\tela-retime\native\`
  - `apps/tela/encode.cpp` — нативная команда `tela_retime.exe encode <in.mp4> -o <out.safetensors>` (3D Video-VAE FP16, `os::open_file_write` / `os::atomic_replace`, без DiT)
  - `src/models/h3/pipeline/retime.cpp` — скользящие окна `1-1-1-1`, `RoPE 5/3`, сохранение латента и 3D roundtrip encode (`TELA_RETIME_ROUNDTRIP_VAE`, `TELA_RETIME_SAVE_ROUNDTRIP_LATENT`)
  - `src/models/h3/pipeline/inpaint.cpp` — загрузка опционального 4D-тензора `"mask"` в `read_latent_canvas` для заморозки `1x`-блоков в `HyRo34 V3`
  - `pack.cpp`, `codecs.cpp`, `options.cpp` — CLI-флаг `--retime` и покадровый энкод/декод
- Сборка: `M:\Neyrosety\Tela_MiniMax-H3\_build\build_retime.cmd` → `M:\Neyrosety\Tela_MiniMax-H3\bin_retime\tela_retime.exe`
- Статическая проверка: `scripts/perf_lint.py` → `0` нарушений.
- **Спецификации (read-only на `V:`):** `V:\Tela_Models\temporal_desmear\src\{Minimax-H3-Temporal-Latent-Upscaler@6776c5b,ComfyUI-H3-ReTime@ce5fe07,ComfyUI-MAINodes@bc8fb6d}`.
