# Эталонный код — `11_mannequin_master`

Рабочий код интегрирован напрямую в репозиторий (без дублирования внутри `knowledge_base/`):

- **[`tools/mannequin_master.py`](../../../tools/mannequin_master.py)** — Windows-адаптер (9 подкоманд, BT.709-точный `fix_red`, аудио-мукс без `-shortest`, `TELA_VRAM_BUDGET=18gb`, `TELA_GPU_LIMIT=80`).
- **[`tools/mannequin_master_vendor/`](../../../tools/mannequin_master_vendor/)** — 33 исходных файла (MIT) из [`DASungta/mannequin-master`](https://github.com/DASungta/mannequin-master): `scripts/` (`precolor.py`, `swap_matrix.py`, `hard_cut.py`, `mm_gvhmr.py` и др.), `templates/`, `references/`, `mocap/`.
- **[`tela_flow/packs/mannequin_master/pack.py`](../../../tela_flow/packs/mannequin_master/pack.py)** — ноды `mannequin.master` и `mannequin.to_previz`.
- **[`tela_flow/templates.py`](../../../tela_flow/templates.py)** — шаблоны `mannequin_master_generate` и `mannequin_master_to_previz_lms`.
- **[`studio/app.py`](../../../studio/app.py)** — эндпоинты `/api/mannequin/status`, `/render`, `/fix-red`, `/to-previz`, `/demos/{path}`.
- **Веса (не хранить в Git / на `M:`):** `V:\Tela_Models\mannequin_master\`.
- **Воспроизводимые скрипты теста `005_fight_motion_lock_ab` (на `V:`):** `V:\Tela_Output\Sessions\2026-12-24\005_fight_motion_lock_ab\` (`extract_depth_shots.py`, `generate_2d_prompts.py`, `run_v1a_fl2va.ps1`, `run_v1b_ref2va.ps1`, `run_v2_cnet_depth.ps1`, `run_v3_a1.ps1`, `run_v3_c1_c4.ps1`, `analyze_all_fight_lock.py`, `qa/metrics_all.json`, `qa/timings_exact.json`).
