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
| `L_raw` | `[4, 1, 3, 4, 1, 2, 2, 1]` | `75/87` | `124f → 362f` (`2.92x`, `t: 37→107`, `85/124 held`, peak `x4`) |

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

---

## Сессия `2026-12-25 / 001_lateral_wave_desmear` — Проход вдоль кадра с флагом (`L_raw`, `124f`, `1344×576`)

Специальный стресс-тест по запросу владельца: **строго статичная камера**, София пробегает **поперёк кадра** слева направо и обратно влево параллельно балюстраде, непрерывно махая красно-белым клетчатым флагом (`2` рефа = `1.68 Мп`, `seed=24124`, `tela_retime.exe encode` проверен: `12.36 с / corr=0.96052` на `R_raw` и `12.03 с / corr=0.96560` на `L_raw`). Три рабочих метода запущены напрямую через единый раннер `tools/temporal_desmear_runner.py`.

**Демо-архив на `V:`:** [grid_L_raw.mp4](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/grid_L_raw.mp4) · [Compare_Temporal_Desmear.html](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/Compare_Temporal_Desmear.html) · [Baseline](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/00_drafts/L_raw_draft.mp4) · [De-RoPE](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/runs/L_raw/derope/final.mp4) · [ReTime + 3D VAE](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/runs/L_raw/retime/final.mp4) · [HyRo34 V3](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/runs/L_raw/hyro/final.mp4) · [X0](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/runs/L_raw/x0/final.mp4) · кропы 1:1 [`../examples/07_L_raw_peaks.jpg`](../examples/07_L_raw_peaks.jpg).

### 1. Метрики и время (`L_raw`, `peaks=[16, 31, 40, 59, 96, 121]`)

| Метод | `lap_motion` ↑ | `lap_fast` ↑ | `ten_motion` ↑ | `lap_static` | `warp_err` | `ghost` ↓ | `flicker` ↓ | `psnr_static` ↑ | `ΔE` ↓ | Время, с (мин) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **C: MAINodes De-RoPE** | **`3844.7`** | **`3841.4`** | **`12051.7`** | **`4988.5`** | `7.10` | `0.390` | `1.90` | `19.99` | `9.38` | `375.1` (`6.3 м`) |
| **B: ReTime (`vae_roundtrip`)** | `2181.7` | `2203.4` | `8248.7` | `3176.3` | **`6.55`** | `0.361` | `1.99` | `25.67` | `5.17` | `631.1` (`10.5 м`) |
| **A: HyRo34 V3** *(`CC BY-NC 4.0`)* | `2699.9` | `2674.6` | `9553.7` | `4171.3` | `8.38` | `0.384` | `1.97` | **`28.87`** | **`3.81`** | `491.2` (`8.2 м`) |
| `Baseline` | `2509.6` | `2444.0` | `8747.7` | `4260.8` | `8.72` | `0.361` | **`1.44`** | `99.00` | `0.00` | — |
| `X0 Control` *(`holds=1`)* | `2788.0` | `2742.7` | `9398.8` | `4449.9` | `7.50` | **`0.349`** | `1.68` | `19.84` | `9.48` | `280.5` (`4.7 м`) |

*Абляция постобработки `ReTime` на `L_raw`: `raw_perframe` (`lap_mot=2270.3`, `flicker=2.87`) → `flow_bilateral` (`lap_mot=2161.7`, `lap_static=2839.8`, `flicker=2.15`) → **`vae_roundtrip`** (`lap_mot=2181.7`, `lap_static=3176.3`, `flicker=1.99`).*

### 2. Главный практический вывод из `L_raw`

- **На постоянном быстром поперечном движении и взмахах реквизитом (флаг, меч, плащ) побеждает `C: MAINodes De-RoPE` (`6.3 мин`):** `H3JerkOracle` растянул ролик `124 → 362f` (`2.92×`, пик `4×`), поэтому клетки флага, складки, древко и обувь на `f16/f31/f40/f59/f96/f121` стали **радикально чётче** всех остальных методов — и даже статичная балюстрада с виллами осталась резкой. Цена: сдвиг тона (`ΔE 9.38`, `psnr_static 19.99`) и небольшое смещение фазы флага (`f96`).
- **`B: Alex240z ReTime + vae_roundtrip` (`10.5 мин` на `1.68 Мп` рефов) — уверенный №2:** сильно чище `Baseline` и `HyRo34` на клетках флага и древке, сохраняет точную фазу и цвет (`ΔE 5.17`), но `ostris_h3_image_vae_fp16` слегка смягчает мелкую фактуру статичного фона (`lap_static 3176` vs `4261`).
- **`A: HyRo34 V3` (`8.2 мин`) на непрерывном махании уступил:** при лимите `max_avg_dilation=2.40` он почти не убрал шлейф на флаге (`f16/f40/f59/f96` близки к `Baseline`), хотя лучше всех сохранил цвет и статику (`ΔE 3.81`, `psnr_static 28.87`).
- **Дополнение к правилу эскалации:** для коротких всплесков / строгой верности вывесок — сначала `HyRo34 V3` (NC); для **непрерывного поперечного бега / быстрых взмахов реквизитом** (особенно без мелкого текста в кадре) — сразу предлагать **`MAINodes De-RoPE`** на Ступени 1 (и **`ReTime + vae_roundtrip`** на Ступени 2 при необходимости строгого цвета/фазы).

---

## 7. Разработка и приёмка `Chrono Trigger` (`v1 → v2 → v3`) + `LMS 1×` сверху (`2026-12-25`, **APPROVED `9.3 / 10`**)

Сессия: `V:\Tela_Output\Sessions\2026-12-25\003_cliff_car_jump_chrono_vs_derope\` · постоянный архив: `V:\Tela_Output\Knowledge_Base_Demos\12_temporal_desmear\chrono_trigger_v3\`.

### Эволюция по итерациям независимого критика (`chrono_qa_critic`)
- **Chrono v1** (без `Local Lab Lock`): `lap_motion +24.3%`, но мигающие белые пятна на дороге (`pulse_road = +6.69`) и пересвет капота (`hood_dL = +7.52`).
- **Chrono v2** (выключен `in-DiT spatial mask`, добавлен `Local Lab Lock`): пятна и пересвет полностью исчезли, но частичный `splice_mask` без `in-DiT` маски вызвал сильные темпоральные рывки и двойные контуры (`lap_motion +8.5%`, `ghost 0.209`).
- **Итерации v3 (3 цикла A/B на `73f` + финальный аудит `362f` и `L_raw 124f`):**
  - Итерация 1 (`retime=0.0, lms=0.0, inject=0.40, int8_bf16`): **`5.4 / 10`** (`REVISE`).
  - Итерация 2 (`2A_lms045` vs `2B_rt035` при `inject=0.28, mt_fp16`; победила `2B_rt035`: `+19.08%` vs `+7.18%` `top10`): **`7.3 / 10`** (`REVISE`).
  - Итерация 3 (`retime=0.40, inject=0.36, close_px=65, mt_fp16` + гистерезисная маска целиком + `INTER_CUBIC` DIS seam align + `whip-pan` гистерезис): **`8.7 / 10`** (5/5 гейтов PASS).
  - **Финал v3 (`362f` + `L_raw 124f`):** **`9.3 / 10 — APPROVED`** (5/5 гейтов PASS на всех 9 склейках 1:1 полос).

### 15 с автомобиль / прыжок через обрыв (`362f`, `1344×576`, `24 fps`) — `metrics_v3_final`
| Метод | Время | `lap_motion` | `ten_motion` | `ghost` | `psnr_static` | `flicker_static` | `dE_full` | `hood_dL` | `pulse_road` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `Baseline (v4fl_marked)` | — | `1458.3` | `4478.6` | `0.2072` | `99.0` | `2.208` | `0.00` | `0.00` | `0.00` |
| **`Chrono Trigger v3`** *(по умолч., `lms=0`)* | **`27.77 мин`** (`1666.3 с`) | **`1717.4` (`+17.8%`)** | **`5450.7` (`+21.7%`)** | **`0.1872` (#1)** | **`59.02 dB`** | **`3.727` (#1)** | **`4.75` (#1)** | **`-0.23`** | **`-0.23`** |
| `MAINodes De-RoPE` | `17.75 мин` | `1503.7` (`+3.1%`) | `5000.3` (`+11.7%`) | `0.1894` | `53.18 dB` | `6.103` | `12.64` | `+8.35` | — |
| `Chrono v1` *(архив, пятна)* | `19.1 мин` | `1812.3` | `5762.3` | `0.2039` | `56.68 dB` | `4.622` | `5.98` | `+7.52` | `+6.69` |
| `Chrono v2` *(архив, глитчи)* | — | `1582.5` | `4870.1` | `0.2094` | `59.06 dB` | `3.946` | `5.35` | — | — |

### Проход **`LMS Enhance 1×` (`ours_taomate_ref`) поверх готового `Chrono Trigger v3`** (`362f`, `1344×576`, `window=124/22`, `seed=24107`)
- **Время:** **`767.53 с` = `12.79 мин`** (`enc 171.5 с`, `DiT 393.4 с`, `H3-VAE-MT FP16 decode 95.5 с`, `peak_vram 19.59 GiB`, `[tela:perf]` все 5 фьюженов `ON`). Итого `Chrono Trigger v3 + LMS 1×`: **`40.56 мин`**.
- **Сводка по 94 выборкам (`metrics_lms.json`, шаг 4f + `f48/86/174/337`):** `lap_all` `287.23` (`-14.65%` vs `Chrono v3`, сглаживание микрозерна/денойз), `ten_all` `9950.78` (`+4.68%` vs `Baseline`), `dE76` `8.355` vs `Baseline` (`6.574` vs `Chrono v3`), `hood_dL_f86` **`-0.957`** (пересвета нет, пятен нет). Визуальный просмотр [08_cliff_jump_chrono_v3_lms.jpg](../examples/08_cliff_jump_chrono_v3_lms.jpg): чистая киношная картинка без шлейфов и пятен; для **максимальной сырой резкости** оставляйте `post_lms=off`.

### Поперечный флаг (`L_raw`, `124f`, `1344×576`)
- **`Chrono Trigger v3`** (`8.09 мин` = `485.4 с`): `lap_motion 3329.8 (+32.7%)`, `ten_motion 12147.7 (+38.9% #1)`, `ghost 0.3548 (#1)`, `psnr_static 35.08 dB`, `dE_full 2.64`.

### Постоянные демо-ссылки (`V:\Tela_Output\Knowledge_Base_Demos\12_temporal_desmear\chrono_trigger_v3\`)
- [cliff_lms_chrono_default.mp4](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/chrono_trigger_v3/cliff_lms_chrono_default.mp4) · [cliff_chrono_plus_lms_chrono_hq.mp4](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/chrono_trigger_v3/cliff_chrono_plus_lms_chrono_hq.mp4) · [grid4_chrono_lms_variants.mp4](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/chrono_trigger_v3/grid4_chrono_lms_variants.mp4) · [compare_v1_vs_v2.mp4](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/chrono_trigger_v3/compare_v1_vs_v2.mp4) · [cliff_chrono_v3.mp4](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/chrono_trigger_v3/cliff_chrono_v3.mp4) · [cliff_chrono_v3_lms.mp4](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/chrono_trigger_v3/cliff_chrono_v3_lms.mp4) · [compare_chrono_vs_chrono_lms.mp4](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/chrono_trigger_v3/compare_chrono_vs_chrono_lms.mp4) · [grid3_baseline_chrono_lms.mp4](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/chrono_trigger_v3/grid3_baseline_chrono_lms.mp4) · [grid4_cliff_all.mp4](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/chrono_trigger_v3/grid4_cliff_all.mp4) · [L_raw_chrono_v3.mp4](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/chrono_trigger_v3/L_raw_chrono_v3.mp4) · [grid3_L_raw_v3.mp4](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/chrono_trigger_v3/grid3_L_raw_v3.mp4)

---

## 8. Абляция `Chrono Trigger` ВНУТРИ `LMS 1×` (`v2.1`, `2026-12-25` — новый дефолт `lms_chrono` и HQ `chrono_lms_chrono_hq`)

- **Гипотеза владельца:** после наложения обычного `LMS 1×` поверх `Chrono Trigger v3` падала чёткость (`lap_all -9.89%`) и переставала трястись деревянная рампа после прыжка робота (`f237..f253`, правый нижний угол `x=940..1344, y=280..576`). Причина: обычный `LMS 1×` переупаковывает `362f` обратно в нерастянутую сетку `1-4-4-4` (`4` кадра/токен, Найквист `3 Гц`), усредняя быстрые фазы и `2–4f` отдачу.
- **Решение:** встроенный режим `--chrono-trigger` в `tools/h3_lms_restore.py` (`bin_retime\tela_retime.exe` + `Ref2VA INT8` + `TaoMate:1.0` + `LMS:0.85` + `H3-Re-Time-v1:0.40`, `362f → 1042f`, `10` окон `124/22`, `bin\tela.exe decode` с `H3-VAE-MT FP16`, потоковые `ffmpeg`-пайпы `<10 MB` RAM).
- **4-сторонняя таблица (`metrics_chrono_lms_4way.json`, `362f`, `1344×576`, `seed=24107`):**

| Вариант | Время после черновика | `lap_all` (vs base) | `ten_all` (vs base) | `lap_mot` (vs base) | `ten_mot` (vs base) | `4f/anc` | `dE76` | `hood_dL` | `ghost` ↓ | `ramp_osc` | `ramp_jerk` | `ramp_res` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `Baseline` | — | `318.75` | `9505.92` | `340.15` | `10490.06` | `0.895` | `0.00` | `0.00` | `0.3363` | `0.819` (`107.3%`) | `16.95` (`98.1%`) | `4.724` |
| `Chrono Trigger v3` (сырой) | `27.6 мин` (`1658.7 с`) | `336.54` (`+5.58%`) | `10511.74` (`+10.58%`) | `369.87` (`+8.74%`) | `12134.85` (`+15.68%`) | `1.009` | `6.26` | `-1.26` | `0.3362` | `0.763` (`100%`) | `17.28` (`100%`) | `4.578` |
| *Устар.: `Chrono v3 + LMS 1×`* | `40.4 мин` (`2426.2 с`) | `287.23` (`-9.89%`) | `9950.78` (`+4.68%`) | `307.26` (`-9.67%`) | `10970.57` (`+4.58%`) | `0.911` | `8.43` | `-0.71` | `0.3489` | `0.816` (`106.9%`*) | `16.04` (`92.8%`) | `4.151` |
| **Вар. 1 — HQ: `Хроно + LMS[Chrono]`** | **`56.5 мин`** (`3387.0 с`) | **`371.70` (`+16.61% #1`)** | **`11745.76` (`+23.56% #1`)** | **`400.28` (`+17.68% #1`)** | **`12962.17` (`+23.57% #1`)** | `0.983` | `8.79` | `-1.34` | `0.3363` | **`0.854` (`111.9%`)** | `20.43` (`118.2%`) | `4.403` |
| **Вар. 2 — Дефолт: `Черновик + LMS[Chrono]`** | **`28.9 мин`** (`1731.6 с`) | `335.35` (`+5.21%`) | `10859.07` (`+14.23%`) | `352.26` (`+3.56%`) | `11721.59` (`+11.74%`) | `1.008` | `6.72` | **`+0.34`** | **`0.3347 (#1)`** | `0.592` (`77.6%`) | **`21.41` (`123.9%`)** | **`4.799 (#1)`** |

- **Решение владельца (`2026-12-25`):** закрепить **Вар. 2 `(Черновик) + (LMS Chrono)`** (`lms_chrono`) как **дефолт для темпорального апскейла**, **Вар. 1 `Хроно Черновик + (LMS Chrono)`** (`chrono_lms_chrono_hq`) как **запасной HQ-вариант**, а обычные спокойные черновики оставить на быстром **`LMS 1×` (`12.8 мин`)**.
- **Визуальные листы:** [09_cliff_jump_lms_chrono_ablation.jpg](../examples/09_cliff_jump_lms_chrono_ablation.jpg) · [10_cliff_jump_ramp_shake_strip.jpg](../examples/10_cliff_jump_ramp_shake_strip.jpg) · [inspect_4variants_4frames.jpg](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/chrono_trigger_v3/inspect_4variants_4frames.jpg) · [metrics_chrono_lms_4way.json](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/chrono_trigger_v3/metrics_chrono_lms_4way.json).
- *Проверка `Var 1`: `362f → 1042f`, `avg=2.878×`, `peak_mib=17720`, `seam_l1_mean 0.2030 → 0.0529`. `Var 2`: `362f → 1042f`, `avg=2.876×`, `peak_mib=17720`, `seam_l1_mean 0.2102 → 0.0537`.*
