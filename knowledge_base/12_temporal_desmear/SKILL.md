---
name: temporal-desmear
description: Устранение темпорального смаза быстрых движений (прыжки, удары, кувырки) в MiniMax-H3 без ComfyUI — матрица выбора и автономные порты Alex240z ReTime (1-1-1-1 + vae_roundtrip/flow_bilateral), HyRo34 V3 (LBH 4x + DopeRef + FlashGen + маска 1x, CC BY-NC 4.0) и MAINodes De-RoPE (H3JerkOracle + Pika FL2VA).
version: "1.1"
updated: "2026-12-24"
agents: [neon, astra, studio, flow]
status: active
---

# `12_temporal_desmear` — Устранение смаза быстрых движений в MiniMax-H3 (без ComfyUI)

Автономный пакет для исправления характерного «шлейфа» (temporal smear) в роликах MiniMax-H3 на быстрых движениях (удары, прыжки, кувырки, резкие взмахи). Работает полностью **без ComfyUI** через единый раннер [`tools/temporal_desmear_runner.py`](../../tools/temporal_desmear_runner.py), порты [`tools/temporal_desmear/`](../../tools/temporal_desmear/) и изолированный бинарник `bin_retime/tela_retime.exe` (включая нативный `encode` 3D Video-VAE за ~2 с). **Боевой `bin/tela.exe` и глобальные дефолты Studio/Tela Flow/MCP не меняются.**

**Точки входа и демо-архив:**
- **Постоянные демо-видео (`V:`):** [`Compare_Temporal_Desmear.html`](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/Compare_Temporal_Desmear.html) · [`Compare_Blind.html`](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/Compare_Blind.html) · [`REPORT.html`](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/REPORT.html) · [`README.md`](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/README.md) (`V:\Tela_Output\Knowledge_Base_Demos\12_temporal_desmear\`).
- **Tela Flow (`15/40/38`):** пак `temporal_desmear` — ноды **`desmear.hyro_v3`**, **`desmear.derope`**, **`desmear.retime`** (`DRAFT_BUNDLE` на вход и выход для стыковки с `h3.tessera_refine` 2K) + 3 шаблона (`temporal_desmear_hyro_fast`, `temporal_desmear_derope_fast`, `temporal_desmear_retime_hq`).
- **Tela Studio:** карточка **`Skill #12 · Темпоральный де-смир`** (с регулировками) и API `/api/temporal-desmear/systems`, `/api/generate/temporal-desmear`, `/api/temporal-desmear/demos/{subpath:path}`.

---

## Правило эскалации («от быстрого к эталонному»)

1. **Ступень 1 — быстрый проход (`~6–9 мин` на `5 с` видео):**
   - **Первый выбор (некоммерч. проекты):** **`A: HyRo34 V3 (author_ultra_v2)`** — почти та же скорость, что у `De-RoPE` (`чистый DiT ~1.6–1.7 мин`), но заметно лучшее сохранение цвета, поз и вывесок (`psnr_static 50.6 dB`, `ΔE 3.47`). **Лицензия базы `George0667` — `CC BY-NC 4.0`.**
   - **Коммерческие проекты / макс. искры и брызги:** **`C: MAINodes De-RoPE (author_pika)`** — `~5.8–8.0 мин`, `+64%` ср. `lap_motion`, коммерчески допустимо по лицензии H3. Предупреждайте о сдвиге тона (`ΔE 10–12`) и возможном изменении фоновых надписей/поз.
2. **Ступень 2 — максимальное качество (`~12–29 мин` на `5 с` видео):**
   - Если Ступени 1 недостаточно (или нужен эталон контуров 2D-мультипликации / сложного боя) — эскалируем на **`B: Alex240z ReTime (author_pika) + vae_roundtrip`**, **обязательно предупредив о времени**: на `≤3 Мп` рефов `~12.5–13.1 мин`, на `6` рефах в `:max` (`14 Мп`) `~26.5–28.9 мин`. Параметр **`ref_image_size=h3_1_5mp`** ускоряет прогон с тяжёлыми рефами примерно в **`2×`**.
3. **Место в пайплайне и произвольные MP4:**
   - **Всегда запускать на `1×` черновике ДО `2K`-апскейла (`Tessera HQ6` / `RelayVSR ×2`)**, чтобы пространственные апскейлеры не усиливали смаз.
   - Произвольные `.mp4` без `.safetensors` и не-`17k+5` длины раннер `tools/temporal_desmear_runner.py` обрабатывает сам (`tpad`+`apad`, авто-`encode` через `bin_retime/tela_retime.exe encode` и обрезка обратно до точного `N`).

---

## Почему возникает смаз (`1-4-4-4`)

Причинный 3D Video-VAE MiniMax-H3 сжимает видео сеткой **`1-4-4-4`**: первый кадр кодируется отдельно, а каждые 4 следующих склеиваются в один латентный токен (`F = 17k + 5` пиксельных кадров → `T = 5k + 2` латентных токенов). Когда объект быстро проходит полкадра за 4 соседних кадра, внутри одного токена оказываются разные позы — на выходе появляются размазанные конечности, пропавшие детали (например, карман комбинезона на `D_raw f47`) и шлейфы.

Три проверенные системы решают задачу по-разному:
1. **`B: Alex240z ReTime` (`author_pika`)** — отказывается от склейки `4→1`: кодирует **каждый кадр отдельно (`1-1-1-1`)** через `t1_image_vae_step1597 FP16`, прогоняет `31` скользящее окно (`commit=4, before=2, after=2`) с `RoPE 5/3`, декодирует через `ostris_h3_image_vae_fp16` и стабилизирует фон через `flow_bilateral` или **`vae_roundtrip`**.
2. **`A: HyRo34 V3` (`author_ultra_v2`)** — нейросетью `LBH V3` растягивает только быстрые `17`-кадровые блоки (`1×/2×/3×/4×`, `124→294к`), **замораживает спокойные `1×`-блоки нативной 4D-маской прямо внутри DiT**, прогоняет `2` дистиллированных шага на гибриде `CCP6/DopeRef` + `FlashGen r13` и возвращает исходный хронометраж.
3. **`C: MAINodes De-RoPE` (`author_pika`)** — оракул `H3JerkOracle(value_d3)` находит рывки, дублирует быстрые кадры (`124→277..345к`) с фазовым растяжением звука `audio_smear`, прогоняет `4` шага `FL2VA + Pika FL2VA` (`lcm`, `shift 12/3`) и извлекает исходные кадры (`ExactRecover`).

---

## Матрица выбора (победители сверху)

| Приоритет / Задача | Что выбирать | Время на `124к` (`5.17 с`) | Главные плюсы | Ограничения и оговорки |
|---|---|---|---|---|
| **🥇 1. 2D-анимация, коммерческие проекты, строгая верность сцене и позам** | **`B: Alex240z ReTime (author_pika) + vae_roundtrip`** | **`12.5–13.1 мин`** (`D_*`, 3 рефа `2.24 Мп`)<br>`26.5–28.9 мин` (`R_*`, 6 рефов `13.99 Мп`) | Самые чистые 2D-контуры (`f47` карман, `f61` Годзилла), `0` подмен знаков, минимум мерцания (`0.16–0.17` на `R`), резкость возвращается выше `Baseline` (`rt: -5.3%` ср., `R_lms +0.8%`), `ΔE 4.53`, коммерчески чистый MIT-код + HF/MiniMax веса | **Квадратично чувствителен к Мп референсов** (`rows=35 466` vs `13 362` → `3.1×` медленнее на чанк при `14 Мп`). На тяжёлых `:max` рефах спросите владельца про лимит `--ref-image-size h3_1_5mp` |
| **🥇 1–2. Реализм и максимум «качество / время / верность» (ТОЛЬКО некоммерческое!)** | **`A: HyRo34 V3 (author_ultra_v2)`** | **`7.1–8.9 мин`** холодн.<br>(чистый `DiT`: **`1.6–1.7 мин`!**) | `+15.5%` ср. `lap_motion` (`R_lms +33.6%`), `+15.1% ten_motion`, `psnr_static 50.6 dB / ΔE 3.47` (`R_raw`), идеально держит круглый дорожный знак (`f68/f93`), чистые `f47/f61`, быстрая работа на любых рефах | **ОБЯЗАТЕЛЬНОЕ ПРЕДУПРЕЖДЕНИЕ:** базовые веса `George0667` — **CC BY-NC 4.0 (строго некоммерческое использование!)**. `4.7 мин` уходит на холодную загрузку `DopeRef int8` |
| **🥉 3. Максимум сырого микроконтраста и искр (допустим дрейф)** | **`C: MAINodes De-RoPE (author_pika)`** | **`6.3–8.1 мин`**<br>(чистый `DiT`: `3.2–4.3 мин`) | `+64.0%` ср. `lap_motion` (`R_lms +116.4%`), самые резкие глаза/искры на `f85` | Сильный уход цвета (`ΔE 10.2–11.7`, `psnr_static 27.9–39.8 dB`), **подменяет круглый дорожный знак треугольником с пешеходами**, сдвиг ноги на `D_lms f61` |
| **✗ Не для продакшна** | `X0 Control` (`Pika`, `holds=1`) | `3.7–8.2 мин` | Только научный контроль | Портит позы (`f47` лишний рот на груди в `D_lms`, `f61` смещён сапог), `warp_err +9.9%` |

---

## Обязательные условия и изоляция

1. **Боевые бинарники и дефолты не трогать:** все порты работают как автономные opt-in утилиты (`tools/temporal_desmear/*.py` + `bin_retime/tela_retime.exe`). Боевой `bin/tela.exe` (SHA256 `8DFF04371D6B59DC5D94ADA408DBA017B42EE9D10200F6E1F96CEA77FA0FCF30`) вызывается только для `X0`, `De-RoPE` и декодирования `vae_roundtrip`.
2. **Два разных Python-окружения (не путать!):**
   - **Генерация (`hyro_port.py`, `retime_port.py`, `derope_port.py`, `unittest`):** `M:\Neyrosety\Tela_MiniMax-H3\work\regenerate\python\python.exe` (Python 3.12 + `torch 2.11+cu130` + `safetensors`, **нет** `cv2`/`PIL`).
   - **Стабилизация, метрики и отчёты (`stabilize_retime.py`, `metrics.py`, `build_report.py`):** `C:\Python310\python.exe` (Python 3.10 + `cv2` + `scipy` + `PIL`, **нет** `safetensors`).
3. **Запрещено запускать два `tela*.exe` одновременно** на RTX 4090 (24 ГБ). Всегда задавайте `TELA_VRAM_BUDGET=18gb`, `TELA_GPU_LIMIT=80`, `TEMP/TMP/TMPDIR=V:\Tela_Cache\tmp`, `TELA_MODELS=V:\Tela_Models`, `COMFYUI_MODELS=off`, `PYTHONWARNINGS=ignore`.
4. **Длина ролика:** `HyRo34 V3` и `De-RoPE` требуют латент и входной ролик по сетке `17k + 5` (например, `124` кадра). `ReTime` кодирует кадры по одному; 3D roundtrip (`vae_roundtrip`) автоматически включается для `17k + 5`.
5. **Интерактивный чек-лист перед запуском:** спросите владельца: *(а)* коммерческий ли проект (`CC BY-NC 4.0` запрещает `HyRo34 V3` для коммерции), *(б)* какие размеры референсов передавать (для `ReTime` на `>5 Мп` рефах честно предупредите про `2×–3×` рост времени), *(в)* нужен ли предварительно `Draft LMS Enhance 1×` (`ours_taomate_ref`; на 2D переключать `--prompt-preset cartoon_2d`).

---

## Пошаговый рабочий процесс

### Шаг 1. Подготовка входа
Возьмите готовый черновик Stage 1 (`draft.mp4` + `draft.safetensors` — или `R_lms_draft.mp4` + `R_lms.safetensors` после `Draft LMS Enhance 1×`), исходный `prompt.txt` и **исходные референсы** в точном порядке. Создайте папку вывода на `V:\Tela_Output\Sessions\YYYY-MM-DD\NNN_slug\`.

### Шаг 2. Запуск выбранного порта (готовые скрипты — в [`templates/`](templates/))
- **`ReTime (author_pika)`** → `templates/run_retime_vae_roundtrip.ps1` (`--post-mode vae_roundtrip`, сохраняет сразу `final_raw_perframe.mp4`, `final_flow_bilateral.mp4`, `final_vae_roundtrip.mp4`).
- **`HyRo34 V3 (author_ultra_v2)`** → `templates/run_hyro_ultra_v2.ps1` (`--preset author_ultra_v2 --mode auto_adaptive_4x --pass2 distilled_2step`, **только некоммерческое**).
- **`MAINodes De-RoPE (author_pika)`** → `templates/run_derope_pika.ps1` (`--profile author_pika`, сохраняет `final.mp4` и `final_seededfoley.mp4`).

> **Критично при ручном запуске `ReTime`:** никогда не передавайте `--denoise < 1.0` вместе с кастомными `--knots` в `tela*.exe`! В C++ `engine/inpaint.cpp::denoise_sigmas()` **перезапишет** `--knots`. `retime_port.py` сам выполняет ComfyUI `SplitSigmasDenoise(round)` в Python и передаёт `--denoise 1.0`.

### Шаг 3. Объективная и визуальная QA-проверка
1. Проверьте `ffprobe`: точное число кадров (совпадает с входом), `24/1 fps`, нужное разрешение и наличие аудиодорожки Pass-1.
2. Посчитайте метрики и 1:1 пиковые кропы движения:
   ```powershell
   C:\Python310\python.exe -B M:\Neyrosety\Tela_MiniMax-H3\tools\temporal_desmear\metrics.py `
     --baseline <draft.mp4> --video method=<out\final.mp4> --out <out\metrics> --peaks 6
   ```
3. **Обязательно просмотрите `peaks.jpg` глазами** — `warp_err` и `ghost` падают на более мягком/размытом видео, поэтому их нельзя читать в отрыве от `lap_motion`, `ten_motion`, `psnr_static`, `ΔE` и 1:1 кропов.

---

## Дополнительные материалы

- Полный технический разбор, тайминги/ROI, C++-патчи, 7 граблей и таблица весов (байты, SHA256, лицензии): [`guides/TEMPORAL_DESMEAR_MATRIX.md`](guides/TEMPORAL_DESMEAR_MATRIX.md)
- Журнал прогонов (`20/20`, `v1 vs v2`, абляции `ReTime` и ссылки на все `.mp4` на `V:`): [`guides/EXPERIMENTS_LOG.md`](guides/EXPERIMENTS_LOG.md)
- Роли: [`roles/NEON_ROLE.md`](roles/NEON_ROLE.md) · [`roles/ASTRA_ROLE.md`](roles/ASTRA_ROLE.md)
- Карта кода и тестов (`20/20 OK`): [`reference_code/README.md`](reference_code/README.md)
- Лёгкие 1:1 превью и ссылки на эталонную сессию: [`examples/README.md`](examples/README.md)
- Человеческий PDF-гайд: [`README_RU.pdf`](README_RU.pdf)
