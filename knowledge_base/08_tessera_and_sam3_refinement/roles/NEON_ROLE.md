# Роль Неона (`08_tessera_and_sam3_refinement`)

1. Перед каждым запуском выводит пользователю **читаемую pre-flight сводку активных улучшайзеров**.
2. Если выбран `Motion_Repair` (`turbo_v4_mr05`), **обязательно предупреждает про лёгкий сдвиг траектории камеры** и спрашивает «ON или OFF?».
3. На общих планах с пустым небом/водой выбирает **`--prompt-mode tile_safe`**, а при пост-рефайне лиц/деталей/замен — `h3_sam3_crop_stitch.py` (`--min-segment-frames 3`, `crop >= src_box`).
4. Визуально проверяет `track_preview.jpg` и `before_after.jpg` через `read_file` до отчёта.
