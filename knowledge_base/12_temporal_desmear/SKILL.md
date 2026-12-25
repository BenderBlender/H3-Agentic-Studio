---
name: temporal-desmear
description: Устранение темпорального смаза быстрых движений (прыжки, погони, удары, кувырки, проходы поперёк кадра, взмахи реквизитом, тряска рампы) в MiniMax-H3 без ComfyUI. По умолчанию (v2.1): (Черновик) + (LMS Chrono) (lms_chrono, 1 проход, 28.9 мин / 15 с, коммерч.); запасной HQ: Хроно Черновик + (LMS Chrono) (chrono_lms_chrono_hq, 2 прохода, 56.5 мин / 15 с). Спокойные черновики остаются на быстром LMS 1× (12.8 мин).
version: "2.1"
updated: "2026-12-25"
agents: [neon, astra, studio, flow]
status: active
---

# `12_temporal_desmear` — Темпоральный апскейл MiniMax-H3 (`LMS Chrono` по умолчанию · `v2.1`, без ComfyUI)

Автономный пакет для исправления характерного «шлейфа» (temporal smear) в роликах MiniMax-H3 на быстрых движениях (прыжки, погони, удары, кувырки, взмахи флагом/оружием, отдача рампы). Работает полностью **без ComfyUI** через единый раннер [`tools/temporal_desmear_runner.py`](../../tools/temporal_desmear_runner.py), [`tools/h3_lms_restore.py`](../../tools/h3_lms_restore.py) (`--chrono-trigger`), порты [`tools/temporal_desmear/`](../../tools/temporal_desmear/) и изолированный бинарник `bin_retime/tela_retime.exe` (`encode` + `in-DiT 4D spatial mask` + `H3-Re-Time-v1`). **Боевой `bin/tela.exe` не изменяется (`SHA256: 8DFF04371D6B59DC5D94ADA408DBA017B42EE9D10200F6E1F96CEA77FA0FCF30`).**

> **Официальный стандарт (`v2.1`, решение владельца `2026-12-25`):**
> - **★ По умолчанию для темпорального апскейла — `(Черновик) + (LMS Chrono)` (`lms_chrono`, 1 проход, коммерчески чистый):** **`28.9 мин / 15 с`** (на `11.5 мин` быстрее старых `40.4 мин`). Адаптивное растяжение `Chrono 1×–4×` (`362→1042f`) выполняется **внутри** прохода LMS (`h3_lms_restore.py --chrono-trigger`, `TaoMate 1.0 + LMS 0.85 + ReTime 0.40 + H3-VAE-MT FP16`), сохраняя резкость (`ten_all +14.23%`), `ghost 0.3347 (#1)` и тряску деревянной рампы (`ramp_res 4.799 #1`, `ramp_jerk 123.9%`).
> - **★ Запасной HQ-вариант («более высокое качество») — `Хроно Черновик + (LMS Chrono)` (`chrono_lms_chrono_hq`, 2 прохода):** **`56.5 мин / 15 с`** — **абсолютный #1 по всем метрикам резкости и рампы** (`lap_all +16.61%`, `ten_all +23.56%`, `lap_mot +17.68%`, `ten_mot +23.57%`, `ramp_osc 111.9%`, `ramp_jerk 118.2%`, читаемый номер `R A / 123–125` и `KÄRCHER`).
> - **Обычные спокойные черновики** (без быстрого экшена) остаются на быстром нерастянутом **`LMS 1×` (`off`, `12.8 мин / 15 с`)**.
> - *Почему убрали связку `Chrono v3 + обычный LMS 1×` (`40.4 мин`):* обычный `LMS 1×` заново упаковывает `362f` в нерастянутую сетку `1-4-4-4` (4 к./токен, Найквист 3 Гц), что роняет `lap_all` до **`-9.89%`** и гасит `2–4f` отдачу деревянной рампы.

**Точки входа и демо-архив:**
- **Постоянные демо-видео (`V:`):** [`Compare_Temporal_Desmear.html`](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/Compare_Temporal_Desmear.html) · [`cliff_lms_chrono_default.mp4`](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/chrono_trigger_v3/cliff_lms_chrono_default.mp4) · [`cliff_chrono_plus_lms_chrono_hq.mp4`](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/chrono_trigger_v3/cliff_chrono_plus_lms_chrono_hq.mp4) · [`grid4_chrono_lms_variants.mp4`](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/chrono_trigger_v3/grid4_chrono_lms_variants.mp4) · [`compare_v1_vs_v2.mp4`](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/chrono_trigger_v3/compare_v1_vs_v2.mp4) · [`inspect_4variants_crops.jpg`](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/chrono_trigger_v3/inspect_4variants_crops.jpg) · [`inspect_ramp_shake_strip.jpg`](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/chrono_trigger_v3/inspect_ramp_shake_strip.jpg) · [`REPORT.html`](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/REPORT.html) · [`README.md`](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/README.md).
- **Tela Flow (`15/41/41`):** пак `temporal_desmear` (`v2.1`) — нода `desmear.chrono_trigger` (`pipeline_mode="lms_chrono"` по умолчанию, `"chrono_lms_chrono_hq"` HQ, `"chrono_raw"`), чекбокс `chrono_trigger` на `upscale.lms_restore`, альтернативы (`desmear.hyro_v3`, `desmear.derope`, `desmear.retime`) и **3 готовых шаблона** (`temporal_upscale_chrono_standard`, `temporal_upscale_chrono_hq`, `temporal_upscale_chrono_1x`).
- **Tela Studio:** селектор **`Temporal Upscale · LMS Chrono (v2.1)`** во вкладке Video (`Basic` & `Pro`), карточка **`Skill #12 · v2.1`** (дефолт `lms_chrono`) и API `/api/temporal-desmear/systems`, `/api/generate/temporal-desmear`, `/api/temporal-desmear/demos/{subpath:path}`.
- **CLI / Open H3 Workflow:** `tools/temporal_desmear_runner.py` (`DEFAULT_SYSTEM = "lms_chrono"`) · `tools/h3_lms_restore.py --chrono-trigger` · `tools/h3_regenerate_workflow.py --draft-temporal-upscale lms_chrono|chrono_lms_chrono_hq|chrono_trigger` (спокойные черновики: `off` → быстрый `LMS 1×`).

---

## Стандарт по умолчанию (`v2.1`: `LMS Chrono` / `Chrono + LMS Chrono HQ`) и альтернативы

1. **★ По умолчанию для темпорального апскейла — `(Черновик) + (LMS Chrono)` (`lms_chrono`, 1 проход, коммерч.):**
   - `h3_lms_restore.py --chrono-trigger` (`bin_retime/tela_retime.exe` для DiT с `--quant vae-video-dec=int8:bf16` + `bin/tela.exe decode` с `H3-VAE-MT FP16`), `TaoMate:1.0 + LMS:0.85 + H3-Re-Time-v1:0.40`, `362f → 1042f`, восстановление полного кадра по центру hold (без перезаписи пикселей мимо LMS).
   - `15 с` авто (`362f`): **`28.9 мин`** (`1731.6 с`, `lap_all +5.21%`, `ten_all +14.23%`, `lap_mot +3.56%`, `ten_mot +11.74%`, `ghost 0.3347 #1`, `hood_dL +0.34`, `ramp_res 4.799 #1`, `ramp_jerk 123.9%`).
2. **★ Запасной HQ-вариант — `Хроно Черновик + (LMS Chrono)` (`chrono_lms_chrono_hq`, 2 прохода, коммерч.):**
   - Проход 1: `Chrono Trigger v3` (`27.6 мин`). Проход 2: `LMS Chrono` (`28.8 мин`). Итого **`56.5 мин`** (`3387.0 с`).
   - **#1 по всем метрикам резкости и рампы:** `lap_all +16.61%`, `ten_all +23.56%`, `lap_mot +17.68%`, `ten_mot +23.57%`, `4f/anc 0.983`, `ramp_osc 111.9%`, `ramp_jerk 118.2%`, бритвенно чёткие номер `R A / 123–125`, логотип `KÄRCHER`, искры и щепки рампы.
3. **Сырой `Chrono Trigger v3` (`chrono_trigger`, без LMS, коммерч., QA `9.3/10`):**
   - `15 с` авто (`362f`): **`27.6 мин`** (`1658.7 с`, `lap_all +5.58%`, `ten_mot +15.68%`, `dE 6.26`, `hood_dL -1.26`); `L_raw 124f`: **`8.09 мин`** (`ten_motion +38.9% #1`, `dE 2.64`). Не запускать поверх него обычный нерастянутый `LMS 1×`!
4. **Альтернативы (выбирать вручную по задаче):**
   - **`C: MAINodes De-RoPE`** (`derope_pika`, `6.3–8.1 мин / 5 с`, `17.75 мин / 15 с`, коммерч.) — быстрый вариант для искр и поперечных взмахов (`L_raw`), но заметный сдвиг цвета (`ΔE 9.4–12.6`), пересвет (`hood_dL +8.35` на авто) и риск подмены дорожных знаков.
   - **`A: HyRo34 V3`** (`hyro_v3_ultra`, `7.1–8.9 мин / 5 с`, **`CC BY-NC 4.0` — строго некоммерч.**) — короткие всплески и вывески; на непрерывных взмахах (`L_raw`) упирается в потолок `max_avg_dilation=2.40`.
   - **`B: Alex240z ReTime + 3D VAE`** (`retime_pika_roundtrip`, `10.5–29 мин / 5 с`, коммерч.) — эталон плоской **2D-мультипликации** (`f47` карман, `f61` Годзилла); `ref_image_size=h3_1_5mp` ускоряет `×2`.
5. **Место в пайплайне:** всегда запускать на **сыром `1×` черновике ДО `2K`-апскейла (`Tessera HQ6` / `RelayVSR ×2`)**.

### Сравнительная таблица 4 вариантов (`15 с` авто, `362f`, `1344×576`, `metrics_chrono_lms_4way.json`)

| Вариант | Время после черновика | `lap_all` (vs base) | `ten_all` (vs base) | `lap_mot` (vs base) | `ten_mot` (vs base) | `4f/anc` | `dE76` | `hood_dL f86` | `ghost` ↓ | `ramp_osc` (vs Chrono) | `ramp_jerk` (vs Chrono) | `ramp_res` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `Baseline` | — | `318.75` | `9505.92` | `340.15` | `10490.06` | `0.895` | `0.00` | `0.00` | `0.3363` | `0.819` (`107.3%`) | `16.95` (`98.1%`) | `4.724` |
| `Chrono Trigger v3` (сырой) | `27.6 мин` (`1658.7 с`) | `336.54` (`+5.58%`) | `10511.74` (`+10.58%`) | `369.87` (`+8.74%`) | `12134.85` (`+15.68%`) | `1.009` | `6.26` | `-1.26` | `0.3362` | `0.763` (`100%`) | `17.28` (`100%`) | `4.578` |
| *Устар.: `Chrono v3 + LMS 1×`* | `40.4 мин` (`2426.2 с`) | `287.23` (`-9.89%`) | `9950.78` (`+4.68%`) | `307.26` (`-9.67%`) | `10970.57` (`+4.58%`) | `0.911` | `8.43` | `-0.71` | `0.3489` | `0.816` (`106.9%`*) | `16.04` (`92.8%`) | `4.151` |
| **★ HQ: `Хроно + (LMS Chrono)`** | **`56.5 мин`** (`3387.0 с`) | **`371.70` (`+16.61% #1`)** | **`11745.76` (`+23.56% #1`)** | **`400.28` (`+17.68% #1`)** | **`12962.17` (`+23.57% #1`)** | `0.983` | `8.79` | `-1.34` | `0.3363` | **`0.854` (`111.9%`)** | `20.43` (`118.2%`) | `4.403` |
| **★ Дефолт: `(Черновик) + (LMS Chrono)`** | **`28.9 мин`** (`1731.6 с`) | `335.35` (`+5.21%`) | `10859.07` (`+14.23%`) | `352.26` (`+3.56%`) | `11721.59` (`+11.74%`) | `1.008` | `6.72` | **`+0.34`** | **`0.3347 (#1)`** | `0.592` (`77.6%`) | **`21.41` (`123.9%`)** | **`4.799 (#1)`** |

*\*У обычного `LMS 1×` `ramp_osc` завышен мягким дыханием DIS-потока на размытых кромках — визуально тряска рампы сглажена и щепки потеряны.*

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
| **🥇 1. 2D-анимация, коммерческие проекты, строгая верность сцене и позам** | **`B: Alex240z ReTime (author_pika) + vae_roundtrip`** | **`10.5 мин`** (`L_raw`, 2 рефа `1.68 Мп`)<br>**`12.5–13.1 мин`** (`D_*`, 3 рефа `2.24 Мп`)<br>`26.5–28.9 мин` (`R_*`, 6 рефов `13.99 Мп`) | Самые чистые 2D-контуры (`f47` карман, `f61` Годзилла), `0` подмен знаков, минимум мерцания (`0.16–0.17` на `R`), чистый №2 на флаге `L_raw` с точной фазой и цветом (`ΔE 5.17`), коммерчески чистый MIT-код + HF/MiniMax веса | **Квадратично чувствителен к Мп референсов** (`rows=35 466` vs `10 116` → `3.9×` разница по DiT). На `L_raw` `ostris fp16` слегка смягчает статичный фон (`lap_static 3176` vs `4261`). На тяжёлых `:max` рефах спросите владельца про `--ref-image-size h3_1_5mp` |
| **🥇 1–2. Реализм (короткие всплески) и максимум «качество / время / верность» (ТОЛЬКО некоммерческое!)** | **`A: HyRo34 V3 (author_ultra_v2)`** | **`7.1–8.9 мин`** холодн. (`L_raw`: `8.2 мин`)<br>(чистый `DiT`: **`1.0–1.7 мин`!**) | `+15.5%` ср. `lap_motion` на `R/D` (`R_lms +33.6%`), `psnr_static 50.6 dB / ΔE 3.47` (`R_raw`) и `28.87 dB / ΔE 3.81` (`L_raw`), идеально держит круглый дорожный знак (`f68/f93`), чистые `f47/f61`, быстрая работа на любых рефах | **ОБЯЗАТЕЛЬНОЕ ПРЕДУПРЕЖДЕНИЕ:** базовые веса `George0667` — **CC BY-NC 4.0 (строго некоммерческое использование!)**. На постоянном махании (`L_raw`) упирается в потолок `max_avg_dilation=2.40` (шлейф на флаге почти как у `Baseline`). `4.7 мин` уходит на холодную загрузку `DopeRef int8` |
| **🥇/🥉 1 (на поперечном беге/взмахах) · 3 (на сценах с текстом/вывесками)** | **`C: MAINodes De-RoPE (author_pika)`** | **`6.3–8.1 мин`** (`L_raw`: `6.3 мин`)<br>(чистый `DiT`: `2.8–4.3 мин`) | **Победитель `L_raw` (`124→362к`, `2.92×`, `+53.2% lap_motion`, чёткие клетки флага и древко + резкая балюстрада)**, `+64.0%` ср. `lap_motion` на `R/D` (`R_lms +116.4%`), самые резкие глаза/искры на `f85`, коммерчески допустимо по лицензии H3 | Сильный уход цвета (`ΔE 9.38–11.72`, `psnr_static 19.99–39.8 dB`), **подменяет круглый дорожный знак треугольником с пешеходами**, сдвиг ноги на `D_lms f61` и лёгкий сдвиг фазы флага (`L_raw f96`) |
| **✗ Не для продакшна** | `X0 Control` (`Pika`, `holds=1`) | `3.7–8.2 мин` (`L_raw`: `4.7 мин`) | Только научный контроль | Портит позы (`f47` лишний рот на груди в `D_lms`, `f61` смещён сапог), деформирует флаг (`L_raw f40/f121`), `warp_err +9.9%` |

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

- **Пособие выбора для агентов (5 тестов `25/25`, дерево решений + шпаргалка регулировок):** [`guides/AGENT_DECISION_PLAYBOOK.md`](guides/AGENT_DECISION_PLAYBOOK.md)
- Полный технический разбор, тайминги/ROI, C++-патчи, 7 граблей и таблица весов (байты, SHA256, лицензии): [`guides/TEMPORAL_DESMEAR_MATRIX.md`](guides/TEMPORAL_DESMEAR_MATRIX.md)
- Журнал прогонов (`25/25`, `R/D/L`, `v1 vs v2`, абляции `ReTime` и ссылки на все `.mp4` на `V:`): [`guides/EXPERIMENTS_LOG.md`](guides/EXPERIMENTS_LOG.md)
- Роли: [`roles/NEON_ROLE.md`](roles/NEON_ROLE.md) · [`roles/ASTRA_ROLE.md`](roles/ASTRA_ROLE.md)
- Карта кода и тестов (`20/20 OK`): [`reference_code/README.md`](reference_code/README.md)
- Лёгкие 1:1 превью и ссылки на эталонную сессию: [`examples/README.md`](examples/README.md)
- Человеческий PDF-гайд: [`README_RU.pdf`](README_RU.pdf)
