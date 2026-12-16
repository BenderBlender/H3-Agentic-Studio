# `03_blender_3d_artist` — Быстрая инструкция для агента

1. Сначала прочитай [`SKILL.md`](SKILL.md) и [`guides/MEASUREMENT_AND_CRITIQUE.md`](guides/MEASUREMENT_AND_CRITIQUE.md).
2. Если задача оркестрируется Неоном и Астрой 6.3, сверься с [`roles/NEON_ROLE.md`](roles/NEON_ROLE.md) и [`roles/ASTRA_ROLE.md`](roles/ASTRA_ROLE.md).
3. Для сверки пропорций по референсу используй [`reference_code/compare_grid_overlay.py`](reference_code/compare_grid_overlay.py) и [`reference_code/render_verify_blend.py`](reference_code/render_verify_blend.py).
4. **Жёсткие правила среды:**
   - Все `.blend`, рендеры, PNG/MP4 прогонов пиши строго на `V:\Tela_Output\Sessions\<YYYY-MM-DD>\<NNN_slug>\`.
   - `TEMP`, `TMP`, `TMPDIR` направляй на `V:\Tela_Cache\tmp\`.
   - В `knowledge_base/03_blender_3d_artist/` не сохраняй тяжёлые `.blend` или видео.
