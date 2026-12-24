# Примеры 1:1 кропов и постоянные демо-видео (`examples/`)

Компактные JPG-листы (`< 1 МБ`, побайтно скопированы без жёстких ссылок) из эталонной витрины **`V:\Tela_Output\Knowledge_Base_Demos\12_temporal_desmear\`** (исходная сессия: `2026-12-24/001_temporal_desmear_compare`):

| Файл на `M:` | Что показано | Полные видео и сетка в демо-архиве на `V:` |
|---|---|---|
| [`01_R_raw_peaks.jpg`](01_R_raw_peaks.jpg) (`493 КБ`) | Реализм, сырой черновик `R_raw`: `f51, f68, f76, f85, f93, f104` (круглый знак у `HyRo`/`ReTime` vs треугольник у `X0`/`De-RoPE`; искры `f85`) | [grid_R_raw.mp4](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/grid_R_raw.mp4) |
| [`02_R_lms_peaks.jpg`](02_R_lms_peaks.jpg) (`469 КБ`) | Реализм после `LMS 1×` `R_lms`: `f9, f51, f72, f85, f93, f104` (`HyRo +33.6% lap_motion`, чистый Бендер) | [grid_R_lms.mp4](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/grid_R_lms.mp4) |
| [`03_D_raw_peaks.jpg`](03_D_raw_peaks.jpg) (`996 КБ`) | 2D Дисней, сырой черновик `D_raw`: `f14, f33, f47, f61, f101, f110` (`ReTime` идеально восстанавливает карман `f47` и Годзиллу `f61`) | [grid_D_raw.mp4](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/grid_D_raw.mp4) |
| [`04_D_lms_peaks.jpg`](04_D_lms_peaks.jpg) (`994 КБ`) | 2D Дисней после `LMS 1×` `D_lms`: `f14, f33, f47, f61, f101, f109` (брак `X0 f47` и сдвиг ноги у `De-RoPE f61` vs идеал `ReTime`) | [grid_D_lms.mp4](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/grid_D_lms.mp4) |
| [`05_R_raw_retime_post_ablation.jpg`](05_R_raw_retime_post_ablation.jpg) (`395 КБ`) | Абляция постобработки `ReTime` на `R_raw`: `Baseline` vs `raw_perframe` vs `flow_bilateral` vs `vae_roundtrip` | [final_vae_roundtrip.mp4](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/runs/R_raw/retime/final_vae_roundtrip.mp4) |
| [`06_D_raw_retime_post_ablation.jpg`](06_D_raw_retime_post_ablation.jpg) (`786 КБ`) | Абляция постобработки `ReTime` на `D_raw`: `Baseline` vs `raw_perframe` vs `flow_bilateral` vs `vae_roundtrip` | [final_vae_roundtrip.mp4](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/runs/D_raw/retime/final_vae_roundtrip.mp4) |

**Интерактивные просмотрщики в постоянном демо-архиве (`V:\Tela_Output\Knowledge_Base_Demos\12_temporal_desmear\`):**
- Главная витрина: [Compare_Temporal_Desmear.html](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/Compare_Temporal_Desmear.html) *(в Studio: `/api/temporal-desmear/demos/Compare_Temporal_Desmear.html`)*
- Полный отчёт: [REPORT.html](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/REPORT.html) · [REPORT.md](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/REPORT.md)
- Синхронное сравнение: [Compare.html](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/Compare.html)
- Слепой тест (`V1–V5`): [Compare_Blind.html](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/Compare_Blind.html) · [key.json](file:///V:/Tela_Output/Knowledge_Base_Demos/12_temporal_desmear/key.json)
