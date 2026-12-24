# Журнал проверенных экспериментов (`12_temporal_desmear`)

> Все `.mp4`, латенты и HTML-просмотрщики хранятся строго на **`V:`**. **Постоянный архив демонстрационных видео (без жёстких ссылок):** `V:\Tela_Output\Knowledge_Base_Demos\12_temporal_desmear\` ([Compare_Temporal_Desmear.html](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/Compare_Temporal_Desmear.html) · [Compare_Blind.html](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/Compare_Blind.html) · [REPORT.html](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/REPORT.html) · *(в Studio: `/api/temporal-desmear/demos/Compare_Temporal_Desmear.html`)*). Исходная рабочая сессия: `V:\Tela_Output\Sessions\2026-12-24\001_temporal_desmear_compare\`. На `M:` лежат только лёгкие 1:1 JPG-листы в [`../examples/`](../examples/).

## Сессия `2026-12-24 / 001_temporal_desmear_compare` (матрица `20/20`, `Bad count: 0`)

- **Параметры:** RTX 4090 (24 ГБ), `TELA_VRAM_BUDGET=18gb`, `TELA_GPU_LIMIT=80`, `124` кадра (`5.17 с @ 24 fps`), `seed=24124`, рефы **`:max` (`comfy_max`)**, без Pass-3 апскейла, звук Pass-1, **без ComfyUI**.
- **Эталонный бинарник:** боевой `bin/tela.exe` не тронут (SHA256 `8DFF04371D6B59DC5D94ADA408DBA017B42EE9D10200F6E1F96CEA77FA0FCF30`); для `ReTime` и нативной 4D-маски `HyRo34 V3` использован изолированный `bin_retime/tela_retime.exe` (`perf_lint` — `0` нарушений).
- **Быстрый просмотр на `V:`:** [REPORT.html](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/REPORT.html) · [Compare.html](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/Compare.html) · [Compare_Blind.html](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/Compare_Blind.html) · [key.json](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/key.json) · [grid_R_raw.mp4](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/grid_R_raw.mp4) · [grid_R_lms.mp4](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/grid_R_lms.mp4) · [grid_D_raw.mp4](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/grid_D_raw.mp4) · [grid_D_lms.mp4](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/grid_D_lms.mp4).

### 1. Прямые ссылки на все 20 видео (победители сверху)

| # | Метод | `R_raw` (`1344×576`, `14 Мп`) | `R_lms` (`1344×576`, `14 Мп`) | `D_raw` (`1344×768`, `2.2 Мп`) | `D_lms` (`1344×768`, `2.2 Мп`) |
|---|---|---|---|---|---|
| **1** | **B: ReTime (`vae_roundtrip`)** | [MP4](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/runs/R_raw/retime/final_vae_roundtrip.mp4) | [MP4](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/runs/R_lms/retime/final_vae_roundtrip.mp4) | [MP4](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/runs/D_raw/retime/final_vae_roundtrip.mp4) | [MP4](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/runs/D_lms/retime/final_vae_roundtrip.mp4) |
| — | *B: ReTime (`flow_bilateral`)* | [MP4 (`26.5 м`)](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/runs/R_raw/retime/final.mp4) | [MP4 (`28.9 м`)](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/runs/R_lms/retime/final.mp4) | [MP4 (`12.5 м`)](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/runs/D_raw/retime/final.mp4) | [MP4 (`13.1 м`)](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/runs/D_lms/retime/final.mp4) |
| **1–2** | **A: HyRo34 V3** *(`CC BY-NC 4.0`)* | [MP4 (`8.9 м`)](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/runs/R_raw/hyro/final.mp4) | [MP4 (`7.1 м`)](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/runs/R_lms/hyro/final.mp4) | [MP4 (`8.9 м`)](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/runs/D_raw/hyro/final.mp4) | [MP4 (`7.4 м`)](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/runs/D_lms/hyro/final.mp4) |
| **3** | **C: MAINodes De-RoPE** | [MP4 (`7.2 м`)](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/runs/R_raw/derope/final.mp4) | [MP4 (`6.3 м`)](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/runs/R_lms/derope/final.mp4) | [MP4 (`7.9 м`)](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/runs/D_raw/derope/final.mp4) | [MP4 (`8.1 м`)](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/runs/D_lms/derope/final.mp4) |
| **4** | Baseline *(оригинал)* | [MP4 (`14.7 м`)](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/00_drafts/R_raw_draft.mp4) | [MP4 (`+7.1 м`)](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/00_drafts/R_lms_draft.mp4) | [MP4 (`12.8 м`)](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/00_drafts/D_raw_draft.mp4) | [MP4 (`+9.2 м`)](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/00_drafts/D_lms_draft.mp4) |
| **5** | X0 Control *(`holds=1`)* | [MP4 (`4.0 м`)](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/runs/R_raw/x0/final.mp4) | [MP4 (`4.1 м`)](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/runs/R_lms/x0/final.mp4) | [MP4 (`8.2 м`)](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/runs/D_raw/x0/final.mp4) | [MP4 (`3.7 м`)](file:///V:/Tela_Output/Sessions/2026-12-24/001_temporal_desmear_compare/runs/D_lms/x0/final.mp4) |

*(Также сохранены покадровые сырые выходы `runs/<set>/retime/final_raw_perframe.mp4` и архив неавторских v1-прогонов в `archive_v1_non_author/`.)*

### 2. Полные объективные метрики (`tables.md`)

> `warp_err` и `ghost` естественно снижаются на более мягком видео — всегда читайте их вместе с `lap_motion`, `ten_motion`, `psnr_static`, `ΔE` и 1:1 кропами `../examples/`.

#### `R_raw` (`peaks=[51, 68, 76, 85, 93, 104]`)
| Метод | `lap_motion` | `lap_fast` | `ten_motion` | `lap_static` | `warp_err` | `ghost` | `flicker` | `psnr_static` | `ΔE` | Время, с |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Baseline | `896.7` | `889.7` | `3984.5` | `174.2` | `5.64` | `0.214` | `0.15` | `99.00` | `0.00` | — |
| X0 Control | `1207.6` | `1054.7` | `5496.4` | `212.4` | `5.87` | `0.226` | `0.60` | `40.24` | `9.70` | `240.6` |
| A: HyRo34 V3 | `999.4` | `965.4` | `4501.7` | `201.5` | `5.37` | `0.219` | `0.30` | **`50.64`** | **`3.47`** | `532.6` |
| B: ReTime (`fb`) | `742.5` | `714.9` | `4102.3` | `126.5` | **`3.66`** | **`0.188`** | **`0.28`** | `45.98` | `3.97` | `1588.5` |
| C: De-RoPE | **`1606.1`** | **`1404.4`** | **`6221.3`** | `273.7` | `4.96` | `0.233` | `0.51` | `39.82` | `10.21` | `434.1` |

#### `R_lms` (`peaks=[9, 51, 72, 85, 93, 104]`)
| Метод | `lap_motion` | `lap_fast` | `ten_motion` | `lap_static` | `warp_err` | `ghost` | `flicker` | `psnr_static` | `ΔE` | Время, с |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Baseline | `960.8` | `869.9` | `4778.7` | `295.4` | `5.64` | `0.207` | `0.14` | `99.00` | `0.00` | — |
| X0 Control | `1455.5` | `1203.6` | `6432.0` | `341.6` | `6.08` | `0.220` | `0.40` | `38.41` | `10.45` | `245.0` |
| A: HyRo34 V3 | `1283.6` | `1146.3` | `5739.9` | `348.0` | `5.36` | `0.213` | `0.35` | `42.72` | `5.29` | `428.5` |
| B: ReTime (`fb`) | `869.6` | `808.5` | `4885.9` | `199.2` | **`3.56`** | **`0.182`** | **`0.29`** | **`43.15`** | **`4.19`** | `1731.9` |
| C: De-RoPE | **`2079.7`** | **`1771.2`** | **`7548.8`** | `458.8` | `5.35` | `0.229` | `0.31` | `37.57` | `11.00` | `380.1` |

#### `D_raw` (`peaks=[14, 33, 47, 61, 101, 110]`)
| Метод | `lap_motion` | `lap_fast` | `ten_motion` | `lap_static` | `warp_err` | `ghost` | `flicker` | `psnr_static` | `ΔE` | Время, с |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Baseline | `4383.2` | `4194.1` | `12972.8` | `1069.0` | `7.47` | `0.251` | `1.17` | `99.00` | `0.00` | — |
| X0 Control | `4765.0` | `4640.8` | `14408.4` | `1493.7` | `8.07` | `0.272` | `2.34` | `29.13` | `10.56` | `494.2` |
| A: HyRo34 V3 | `4596.3` | `4359.0` | `14555.5` | `1141.0` | `6.09` | `0.254` | `2.50` | `35.20` | `5.78` | `536.3` |
| B: ReTime (`fb`) | `3712.7` | `3597.2` | `12607.8` | `859.3` | **`3.67`** | **`0.223`** | **`1.63`** | **`35.95`** | **`4.98`** | `751.8` |
| C: De-RoPE | **`5441.6`** | **`5322.7`** | **`15265.5`** | `1528.4` | `6.19` | `0.252` | `4.92` | `27.86` | `10.79` | `475.2` |

#### `D_lms` (`peaks=[14, 33, 47, 61, 101, 109]`)
| Метод | `lap_motion` | `lap_fast` | `ten_motion` | `lap_static` | `warp_err` | `ghost` | `flicker` | `psnr_static` | `ΔE` | Время, с |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Baseline | `3451.0` | `3292.9` | `12069.4` | `1913.8` | `6.62` | `0.234` | `1.53` | `99.00` | `0.00` | — |
| X0 Control | **`5016.2`** | **`4906.1`** | **`15476.1`** | `2967.5` | `7.93` | `0.265` | `4.55` | `29.51` | `11.43` | `224.7` |
| A: HyRo34 V3 | `3864.1` | `3654.9` | `13908.9` | `2048.2` | `6.08` | `0.242` | `3.66` | `35.86` | `6.31` | `441.6` |
| B: ReTime (`fb`) | `3275.9` | `3168.0` | `12322.3` | `1645.4` | **`3.55`** | **`0.206`** | **`2.56`** | **`37.25`** | **`4.97`** | `783.5` |
| C: De-RoPE | `4706.4` | `4606.1` | `15147.0` | `2296.6` | `5.83` | `0.238` | `3.99` | `29.54` | `11.72` | `488.0` |

### 3. Абляция постобработки `ReTime` (`raw_perframe` vs `flow_bilateral` vs `vae_roundtrip`)

| Набор | Режим | `lap_motion` | `ten_motion` | `warp_err` | `ghost` | `flicker_static` | `psnr_static` | `ΔE` |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `R_raw` | `raw_perframe` | `795.4` | — | `4.63` | — | `0.32` | `46.44` | — |
| `R_raw` | `flow_bilateral` | `742.5` | `4102.3` | `3.66` | `0.188` | `0.28` | `45.98` | `3.97` |
| `R_raw` | **`vae_roundtrip`** | **`813.5`** | — | `4.58` | — | **`0.16`** | `43.12` | — |
| `R_lms` | `raw_perframe` | `932.4` | — | `4.46` | — | `0.33` | `43.11` | — |
| `R_lms` | `flow_bilateral` | `869.6` | `4885.9` | `3.56` | `0.182` | `0.29` | `43.15` | `4.19` |
| `R_lms` | **`vae_roundtrip`** | **`968.6`** | — | `4.45` | — | **`0.17`** | `40.22` | — |
| `D_raw` | `raw_perframe` | `3860.1` | — | `4.63` | — | `1.94` | `35.98` | — |
| `D_raw` | `flow_bilateral` | `3712.7` | `12607.8` | `3.67` | `0.223` | `1.63` | `35.95` | `4.98` |
| `D_raw` | **`vae_roundtrip`** | `3833.2` | — | `5.32` | — | **`1.47`** | `35.10` | — |
| `D_lms` | `raw_perframe` | `3405.1` | — | `4.40` | — | `2.87` | `37.20` | — |
| `D_lms` | `flow_bilateral` | `3275.9` | `12322.3` | `3.55` | `0.206` | `2.56` | `37.25` | `4.97` |
| `D_lms` | **`vae_roundtrip`** | **`3441.7`** | — | `5.10` | — | **`2.49`** | `36.44` | — |

### 4. Абляция `v1 (неавторский)` vs `v2 (истинный авторский)` на `R_raw`

| Метод (`R_raw`) | `v1` (неавторский стек) | `v2` (авторский стек) | `lap_motion` | `psnr_static` | Время |
|---|---|---|---|---|---|
| `X0 Control` | `FL2VA + Turbo8 0.8 (6/6)` | `FL2VA + Pika 1.0 lcm (12/3)` | `1022.8 → 1207.6` | `43.33 → 40.24` | `209 → 241 с` (`1.15×`) |
| `HyRo34 V3` | `FL2VA + Turbo8, без маски` | `DopeRef + FlashGen + маска 1x` | `883.1 → 999.4` | `47.70 → 50.64` | `249 → 533 с` (`2.14×`) |
| `ReTime` | `без Pika (12 ш., raw)` | `Pika (4 ш.) + ostris fp16 + flow_bilat` | `795.4 → 742.5` (`rt: 813.5`) | `45.70 → 45.98` | **`4508 → 1588 с` (`2.84× быстр.`)** |
| `De-RoPE` | `FL2VA + Turbo8 0.8 (6/6)` | `FL2VA + Pika 1.0 lcm (12/3)` | **`1074.9 → 1606.1`** | `42.54 → 39.82` | `331 → 434 с` (`1.31×`) |

### 5. Карты адаптивного растяжения (`HyRo34 V3` и `H3JerkOracle`)

| Набор | `HyRo34 V3`: `block_dilations` | Активн. токенов (заморозка `1x`) | `De-RoPE`: `H3JerkOracle (value_d3)` |
|---|---|---|---|
| `R_raw` | `[3, 1, 1, 1, 4, 4, 3, 1]` | `70/87` | `124f → 277f` (`2.23x`, `t: 37→82`, `63/124 held`, peak `x4`) |
| `R_lms` | `[2, 2, 2, 1, 4, 4, 2, 1]` | `80/87` | `124f → 277f` (`2.23x`, `t: 37→82`, `63/124 held`, peak `x4`) |
| `D_raw` | `[2, 2, 4, 1, 2, 4, 2, 1]` | `80/87` | `124f → 328f` (`2.65x`, `t: 37→97`, `77/124 held`, peak `x4`) |
| `D_lms` | `[2, 1, 4, 2, 2, 4, 2, 1]` | `80/87` | `124f → 345f` (`2.78x`, `t: 37→102`, `81/124 held`, peak `x4`) |

### 6. Визуальный разбор 1:1 кропов

- **Реализм (`../examples/01_R_raw_peaks.jpg`, `02_R_lms_peaks.jpg`):**
  - `f68`, `f93` (дорожный знак): `Baseline`, `HyRo34 V3` и `ReTime` идеально сохраняют исходный **круглый красно-белый знак**. `X0` подменяет его на перевёрнутый красный/синий треугольник, а `De-RoPE` — на белый треугольник с пешеходами.
  - `f85` (удар по Бендеру, искры) и `f104` (лицо): `De-RoPE` сдвигает тайминг удара и даёт самые резкие глаза/искры; `HyRo34 V3` и `ReTime` держат точный тайминг и заметно чётче `Baseline` прорисовывают лицо Бендера на `f104`.
  - `R_lms + HyRo34 V3` — лучший рост резкости на реализме (`+33.6% lap_motion`, `warp_err -5.0%`).
- **2D Дисней (`../examples/03_D_raw_peaks.jpg`, `04_D_lms_peaks.jpg`):**
  - `f47` (прыжок Баббы): на `Baseline` (`raw` и `lms`) **размазаны и почти пропали карманы комбинезона**. `X0` ломает кадр (лишний кричащий рот на груди в `D_lms`!). **`ReTime`** безупречно восстанавливает плоский диснеевский карман и полосы; **`HyRo34 V3`** тоже очень чист.
  - `f61` (кувырок на фоне Годзиллы): **`ReTime`** и **`HyRo34 V3`** дают чистейшие зубы/когти и сапоги (у `HyRo34 V3` сохраняется синее свечение спины). `X0` и `De-RoPE (D_lms)` смещают правую ногу с артефактом поверх головы Годзиллы.
  - `f33, f101, f109/f110`: **`ReTime`** — самая ровная тушь 1940-х и минимум шума. Даже с `author_photo` в `D_lms` стиль 2D сохранился, но для продакшна явно задавайте `--prompt-preset cartoon_2d`.
- **Постобработка `ReTime` (`05_R_raw_retime_post_ablation.jpg`, `06_D_raw_retime_post_ablation.jpg`):** `vae_roundtrip` возвращает резкость выше `raw_perframe` и `Baseline` (`R_lms 968.6`), одновременно гася мерцание статики почти до исходного уровня (`0.16–0.17` на `R`).
