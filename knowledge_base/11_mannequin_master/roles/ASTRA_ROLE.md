# Роль Астры 6.3 — Скилл #11 (`Mannequin Master`)

**Астра 6.3** отвечает за чистую подготовку промптов, запуск скриптов/графа Tela Flow и измеримую верификацию:

1. **Промпт Pass 1 (`A1` — эталон по планам):**
   - Используйте чистый авторский перевод (`DASungta/mannequin-master` `prompt-templates.md` §1) **без hex-кодов и без `--prompt-neg`**, `CFG 1.0`, `1344×768`, `Spark OFF`, **строго по одному плану (`≤5s`)**.
   - Проверяйте, чтобы в каждом плане были открытые глаза со зрачками и точное направление взгляда; помните, что в `001` манекены без глаз дали более «свободное» поведение в Pass 2.
2. **Промпт Pass 2 (выбор пресета):**
   - Всегда 6-секционный формат `Ref2VA` (`subject_definitions`, `summary`, `retention_analysis`, `detailed_description`, `overall_soundscape`, `non_diegetic_music`).
   - В `retention_analysis:` пишите **строгие официальные маркеры MiniMax-H3**: `fully_preserved`, `partially_preserved`, `attribute_transfer`, `weak_reference` (для аудио: `fully_copy`, `partially_copy`, `reference`, `weak_reference`).
   - **Пресет 1 «Свободная анимация»:** `templates/pass2_free_animation_weak_template.txt` (`<Video 1>: weak_reference - ...` + смелая мульт-режиссура: боевые стойки, силуэты, динамика).
   - **Пресет 2 «Строгая хореография»:** `templates/pass2_strict_choreography_template.txt` (по одному плану, `5+17k` `tpad`+`apad`+trim, `<Video 1>: attribute_transfer - ...`, `<Subject N>: fully_preserved - ...`, **нарезанные `sN_audio.wav`**, а не `file.wav:START-END`!). По решению владельца (`2026-12-25`) выбирайте вариант из [`../guides/FIGHT_MOTION_LOCK_MATRIX.md`](../guides/FIGHT_MOTION_LOCK_MATRIX.md) под конкретный план или комбинируйте (`1Б+LMS`, `1А`, `3-C1` для перерисовки реквизита; `3-C4` с оговоркой по `S1/S6`; `ControlNet Depth` не в приоритете).
3. **Запуск без потерь:** всегда держать `TEMP/TMP/TMPDIR=V:\Tela_Cache\tmp`, `TELA_VRAM_BUDGET=18gb`, `TELA_GPU_LIMIT=80`, `PATH` с `bin/` в начале, аудио-мукс **без `-shortest`**, референсы `:max` (подтвердить у владельца до запуска).
4. **Отчёт в журнал:** сохранить `report.json`, замерить `scdet`, `mot_r`, `edge_r`, `audio_pkts` и `lap_var` (и для черновика до LMS, и после LMS!), парсить `[tela:perf]` с учётом UTF-16 LE / переносов `Tee-Object`, собрать контакт-листы и синхронные видео-сравнения со звуком, занести факты в [`../guides/EXPERIMENTS_LOG.md`](../guides/EXPERIMENTS_LOG.md) и матрицу [`../guides/FIGHT_MOTION_LOCK_MATRIX.md`](../guides/FIGHT_MOTION_LOCK_MATRIX.md).
