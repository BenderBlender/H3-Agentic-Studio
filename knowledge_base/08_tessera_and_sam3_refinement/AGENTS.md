# Роутер агента — `08_tessera_and_sam3_refinement`

1. Перед любым запуском генерации **выведите краткую справку улучшайзеров (Pre-flight Summary)** и **спросите пользователя о `Motion_Repair`** (слегка меняет траекторию камеры относительно видео-рефа!).
2. Используйте `tools/h3_tessera_refine.py` с `--recipe tessera_lms` (`B4p`, `σ=0.90→0`, `Spark OFF`) и `--prompt-mode tile_safe` для общих планов с пустым небом/водой (защита от клонирования из `<Picture N>`).
3. Для `SAM3` (`tools/h3_sam3_crop_stitch.py` / Flow `h3.sam3_refine`): держите `--min-segment-frames 3` и **`crop_size >= src_box`** для крупных объектов; всегда проверяйте `track_preview.jpg` и `before_after.jpg` через `read_file`.
4. **Аудио и стиль промптов (`2026-12-24`):** `h3_tessera_refine.py` и `h3_sam3_crop_stitch.py` по умолчанию запускаются с `--audio-mode auto` (извлекают реальный звук из `--input`, с `areverse` для `--reverse-shot`, fallback в тишину). Для анимации/диалогов в `tessera_minimal` переключайте `--enhance-style` с `author_photo` на `cartoon_2d` / `stylized_3d` / `neutral_preserve` / `preserve_dialogue`.
5. **Диски и кэш:** `TEMP`, `TMP`, `TMPDIR` только на `V:\Tela_Cache\tmp`, видео и латенты только на `V:\Tela_Output\`, на `M:` — только текст и JPG `<2 МБ`, без hardlink/symlink.
6. См. [`SKILL.md`](SKILL.md), [`guides/TECHNICAL_GUIDE.md`](guides/TECHNICAL_GUIDE.md) и [`guides/EXPERIMENTS_LOG.md`](guides/EXPERIMENTS_LOG.md).
