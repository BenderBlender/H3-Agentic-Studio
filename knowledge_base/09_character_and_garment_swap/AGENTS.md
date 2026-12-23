# Авто-инструкция агенту: `09_character_and_garment_swap`

Перед запуском любой задачи на **замену персонажа** или **примерку одежды** в видео:

1. Прочитайте [`SKILL.md`](SKILL.md) и сводную матрицу [`guides/SWAP_COMPARISON_MATRIX.md`](guides/SWAP_COMPARISON_MATRIX.md) — **не запускайте** безмасковые LoRA (`Viggle FRO`, `Akatz v1.5`, `Kobe v1`, `Alissonerdx v1.1`, `Preprocessor Map`) единым 15-секундным проходом на многосклеечном клипе `>124f` (они гарантированно сдвигают тайминг склеек).
2. **Эталон для замены персонажа в сложном/многосклеечном видео (`<=362f`):** `OpenJutsu H3GreyMannequins` + `base_25` (без LoRA, `CFG 1.0`, `grow=24 round`, `feather=14 outward`, `dd_soft=0.55`, `denoise=1.0`, `RAW`-выход + возврат нетронутых кадров из исходника).
3. **Эталон для примерки одежды (`Universal Garment Try-On v3.2`, `tools/garment_tryon_hybrid.py`, пресет `wearact_openjutsu_hybrid`):** сохраняйте 4 обязательных инварианта: (1) очистка референса на нейтральный серый `L_bg` (`[88..124]`) + soft-knee `[188..255]→[188..218]` при `video_p99_luma < 215`; (2) чистое сглаженное гауссово размытие в `<Video 1>` **без `CLAHE`/`DoG`**, при этом **`--canvas` остаётся нативным `work_src`**; (3) временное сглаживание `k=5` + криволинейная евклидова рампа воротника (`distanceTransform`); (4) 2-проходный подоконный Stage 5.5 (`20f`, `CFG 1.8 → 2.1`, проверки `mannequin_mad<14`, `low_sat_vs_ref`, `unchanged_src_garment`, `wrong_garment_hue`; объединение соседних планов только если один `<22f` и сумма `≤96f`). Для быстрого превью (`58.8 s`) доступен `WearAct-480p` (`wearact_tryon`).
4. **Обязательное превью маски:** при любой масочной замене всегда генерируйте и отдавайте пользователю ссылку на `*_mask_preview.mp4`.
5. **Запрет тихих изменений и хранение:**
   - Все веса LoRA — в `V:\Tela_Models\loras\char_swap\`, веса `WearAct` — в `V:\WearAct\weights\`.
   - `TEMP`, `TMP`, `TMPDIR` — только `V:\Tela_Cache\tmp\`.
   - Тяжёлые `.mp4`, маски `.npz` и рендеры — только `V:\Tela_Output\Sessions\...`; в `knowledge_base\` — только текст и сжатые `.jpg` (`<2 МБ`), **без жёстких ссылок**.
   - Не меняйте заблокированные дефолты `tools/` и `bin/` без явного одобрения владельца.
